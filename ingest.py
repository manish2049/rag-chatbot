"""Turn uploaded PDFs and images into page-numbered chunks that keep tables and numbers intact."""
from __future__ import annotations

import base64
import io
import logging
import os
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from threading import RLock, Semaphore

import httpx
import pymupdf as fitz
from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError

log = logging.getLogger("notewise.ingest")
if hasattr(fitz, "no_recommend_layout"):
    fitz.no_recommend_layout()

MAX_PAGES = 80
CHUNK_SIZE = 1400
OVERLAP = 180
# 200 DPI reads printed notes well and OCRs about twice as fast as 300 on a small CPU.
OCR_DPI = int(os.getenv("NOTEWISE_OCR_DPI", "200"))
# PyMuPDF is not thread safe: every call into it, from any request or worker, holds this lock.
PDF_LOCK = RLock()
# Scanned pages are rendered and read this many at a time, which bounds memory on a small server.
OCR_BATCH = 8
# Pages read by the language model at once, shared by every upload on the server.
OCR_POOL = ThreadPoolExecutor(max_workers=int(os.getenv("NOTEWISE_OCR_CONCURRENCY", "4")),
                              thread_name_prefix="ocr")
# Tesseract is CPU bound, so on a small server it runs one page at a time.
TESSERACT = Semaphore(int(os.getenv("NOTEWISE_TESSERACT_JOBS", "1")))
Image.MAX_IMAGE_PIXELS = 30_000_000

# Only repair characters that never carry meaning. NFKC would turn "x²" into "x2".
CLEAN = str.maketrans({
    "ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl",
    " ": " ", " ": " ", " ": " ", " ": " ", "­": "", "​": "", "\x00": "",
})


# --- layout ---------------------------------------------------------------

def _pdf_spans(page) -> list[dict]:
    spans = []
    flags = fitz.TEXTFLAGS_DICT & ~fitz.TEXT_PRESERVE_IMAGES
    for block in page.get_text("dict", flags=flags)["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                text = span["text"].translate(CLEAN)
                if text.strip():
                    x0, y0, x1, y1 = span["bbox"]
                    spans.append({"text": text, "x0": x0, "x1": x1, "y0": y0, "y1": y1,
                                  "base": span["origin"][1], "size": span["size"]})
    return spans


def _attach_scripts(spans: list[dict]) -> list[dict]:
    """Join raised or lowered small text to its base, so 10 with a raised 23 reads 10^23, not 1023."""
    result: list[dict] = []
    for span in sorted(spans, key=lambda s: s["x0"]):
        text = span["text"].strip()
        parent = None
        if len(text) <= 8:
            for other in reversed(result):
                size = other["size"]
                shift = other["base"] - span["base"]
                if (span["size"] <= size * 0.8 and -0.5 * size <= span["x0"] - other["x1"] <= 0.25 * size
                        and 0.1 * size <= abs(shift) <= 0.8 * size):
                    parent = (other, shift)
                    break
        if parent is None:
            result.append(dict(span))
            continue
        other, shift = parent
        if text.lower() in {"st", "nd", "rd", "th", "tm", "®", "©"}:
            joined = text
        else:
            mark = "^" if shift > 0 else "_"
            joined = mark + (text if re.fullmatch(r"[+\-−]?\w+|[°*′]", text) else "{" + text + "}")
        other["text"] = other["text"].rstrip() + joined + (" " if span["text"].endswith(" ") else "")
        other["x1"] = max(other["x1"], span["x1"])
    return result


def _rows(spans: list[dict]) -> list[dict]:
    """Group spans that share a visual line. Wide gaps become cell separators."""
    rows: list[list[dict]] = []
    for span in sorted(spans, key=lambda s: (s["base"], s["x0"])):
        if rows and abs(span["base"] - rows[-1][0]["base"]) <= 0.45 * min(span["size"], rows[-1][0]["size"]):
            rows[-1].append(span)
        else:
            rows.append([span])
    result = []
    for row in rows:
        row.sort(key=lambda s: s["x0"])
        size = median(s["size"] for s in row)
        text, previous = "", None
        for span in row:
            if previous is not None:
                gap = span["x0"] - previous["x1"]
                if gap > 1.6 * size:
                    text = text.rstrip() + " | "
                elif gap > 0.15 * size and not text.endswith(" ") and not span["text"].startswith(" "):
                    text += " "
            text += span["text"]
            previous = span
        result.append({"text": re.sub(r"[ \t]+", " ", text).strip(), "top": min(s["y0"] for s in row),
                       "base": row[0]["base"], "size": size})
    return result


def _reading_order(spans: list[dict], width: float) -> list[list[dict]]:
    """Return span groups in reading order, reading two-column prose one column at a time."""
    middle = width / 2
    crossing = [s for s in spans if s["x0"] < middle - 5 and s["x1"] > middle + 5]
    left = [s for s in spans if s["x1"] <= middle + 5]
    right = [s for s in spans if s["x0"] >= middle - 5]

    def prose(side):
        return len([s for s in side if len(s["text"]) > 30 and s["x1"] - s["x0"] > width * 0.28]) >= 6

    if len(crossing) > len(spans) * 0.15 or not (prose(left) and prose(right)):
        return [spans]
    groups, top = [], float("-inf")
    for divider in sorted(crossing, key=lambda s: s["base"]) + [None]:
        bottom = divider["base"] if divider else float("inf")
        for side in (left, right):
            part = [s for s in side if top < s["base"] <= bottom and s not in crossing]
            if part:
                groups.append(part)
        if divider:
            groups.append([divider])
        top = bottom
    return groups


def _text_blocks(spans: list[dict], width: float) -> list[dict]:
    blocks = []
    for group in _reading_order(spans, width):
        rows = _rows(group)
        lines: list[dict] = []

        def flush():
            if lines:
                tabular = len(lines) >= 2 and all(" | " in row["text"] for row in lines)
                blocks.append({"kind": "table" if tabular else "text", "top": lines[0]["top"],
                               "text": "\n".join(row["text"] for row in lines)})
                lines.clear()

        for row in rows:
            if lines:
                far = row["base"] - lines[-1]["base"] > 2.0 * max(row["size"], lines[-1]["size"])
                if far or (" | " in row["text"]) != (" | " in lines[-1]["text"]):
                    flush()
            lines.append(row)
        flush()
    return blocks


def _cell(text: str) -> str:
    return re.sub(r"\s+", " ", text).replace("|", "\\|").strip()


def _ruled_tables(page, spans: list[dict]) -> tuple[list[dict], list[dict]]:
    """Extract tables drawn with lines, and return the text that is not part of them."""
    try:
        if not page.get_drawings():
            return [], spans
        found = page.find_tables().tables
    except Exception:  # Table detection is best effort; the text is still extracted below.
        log.warning("table detection failed", exc_info=True)
        return [], spans
    tables, remaining = [], spans
    for table in found:
        rows, used = [], set()
        for row in table.rows:
            cells = []
            for box in row.cells:
                inside = []
                if box:
                    for span in remaining:
                        x, y = (span["x0"] + span["x1"]) / 2, (span["y0"] + span["y1"]) / 2
                        if id(span) not in used and box[0] <= x <= box[2] and box[1] <= y <= box[3]:
                            inside.append(span)
                            used.add(id(span))
                cells.append(_cell(" ".join(r["text"] for r in _rows(inside))))
            if any(cells):
                rows.append(cells)
        # A single column or row is usually a decorative box, not a table.
        if len(rows) < 2 or max(len(r) for r in rows) < 2:
            continue
        lines = ["| " + " | ".join(r) + " |" for r in rows]
        tables.append({"kind": "table", "top": table.bbox[1], "bottom": table.bbox[3], "text": "\n".join(lines)})
        remaining = [s for s in remaining if id(s) not in used]
    return tables, remaining


def _page_blocks(page) -> list[dict]:
    spans = _attach_scripts(_pdf_spans(page))
    tables, spans = _ruled_tables(page, spans)
    width = page.rect.width
    blocks, top = [], float("-inf")
    # Slot each table between the text above and below it, so captions stay with their table.
    for table in sorted(tables, key=lambda t: t["top"]):
        above = [s for s in spans if top < s["base"] <= table["top"]]
        blocks.extend(_text_blocks(above, width))
        blocks.append(table)
        spans = [s for s in spans if s not in above]
    blocks.extend(_text_blocks(spans, width))
    return blocks


# --- OCR ------------------------------------------------------------------

def ocr_blocks(image: Image.Image) -> list[dict]:
    if not shutil.which("tesseract"):
        return []
    image = ImageOps.exif_transpose(image).convert("L")
    image.thumbnail((3500, 3500))
    if max(image.size) < 1500:  # Small photos and screenshots read much better enlarged.
        image = image.resize((image.width * 2, image.height * 2), Image.LANCZOS)
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "page.png"
        image.save(path)
        try:
            result = subprocess.run(["tesseract", str(path), "stdout", "tsv"], capture_output=True,
                                    text=True, timeout=60, check=False)
        except subprocess.TimeoutExpired:
            return []
    if result.returncode != 0:
        return []
    words, heights = [], {}
    for line in result.stdout.splitlines()[1:]:
        field = line.split("\t")
        if len(field) < 12 or field[0] != "5" or not field[11].strip():
            continue
        left, top, wide, high = map(int, field[6:10])
        key = tuple(field[1:5])
        heights.setdefault(key, []).append(high)
        words.append((key, left, top, wide, high, field[11].translate(CLEAN)))
    spans = []
    for key, left, top, wide, high, text in words:
        size = max(median(heights[key]), 8)
        spans.append({"text": text, "x0": left, "x1": left + wide, "y0": top, "y1": top + high,
                      "base": top + high / 2, "size": size})
    return _text_blocks(spans, image.width)



# --- OCR with the language model --------------------------------------------

OCR_PROMPT = """Transcribe every piece of text on this page exactly as written, in reading order.
- Keep numbers, units, signs, symbols and spelling exactly as they appear. Never correct, summarize or explain.
- Write mathematics in LaTeX between $ signs, for example $x^{2}$ or $\\frac{a}{b}$.
- Write each table row on its own line as | cell | cell |, with no separator rows.
- Separate paragraphs with a blank line.
Reply with the transcription only. If the page has no readable text, reply with exactly NO_TEXT."""

_client: httpx.Client | None = None
_remote_paused_until = 0.0


def _http() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(timeout=httpx.Timeout(90, connect=10))
    return _client


def remote_ocr_enabled() -> bool:
    return (bool(os.getenv("OPENAI_API_KEY")) and os.getenv("NOTEWISE_OCR", "model") != "tesseract"
            and time.monotonic() >= _remote_paused_until)


def ocr_available() -> bool:
    return remote_ocr_enabled() or bool(shutil.which("tesseract"))


def _pause_remote(seconds: float) -> None:
    global _remote_paused_until
    _remote_paused_until = max(_remote_paused_until, time.monotonic() + seconds)


def _remote_text(png: bytes) -> str | None:
    """The page's text from the language model, or None when it could not be read that way."""
    from llm import FALLBACK_STATUSES, models

    url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/") + "/chat/completions"
    primary = os.getenv("NOTEWISE_OCR_MODEL") or os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    image = "data:image/png;base64," + base64.b64encode(png).decode()
    headers = {"Authorization": f"Bearer {os.getenv('OPENAI_API_KEY')}"}
    response = None
    for model in models(primary):  # an overloaded model hands over to the next one
        payload = {"model": model, "messages": [{"role": "user", "content": [
            {"type": "text", "text": OCR_PROMPT}, {"type": "image_url", "image_url": {"url": image}}]}]}
        if "gemini" in model:
            payload["reasoning_effort"] = "low"
        else:
            payload["temperature"] = 0
        for attempt in range(4):
            try:
                response = _http().post(url, headers=headers, json=payload)
            except httpx.HTTPError as exc:
                log.warning("model OCR unreachable: %s", exc)
                _pause_remote(120)
                return None
            if response.status_code == 400 and "reasoning_effort" in payload:
                payload.pop("reasoning_effort")
                continue
            if response.status_code not in (429, 500, 502, 503, 504):
                break
            retry_after = response.headers.get("retry-after", "")
            delay = float(retry_after) if retry_after.isdigit() else 2.0 * 2 ** attempt
            if delay > 20 or attempt == 3:
                break
            time.sleep(delay)
        if response.status_code not in FALLBACK_STATUSES:
            break
        log.warning("model OCR with %s failed: %s", model, response.status_code)
    if response is None or response.is_error:
        code = response.status_code if response is not None else 0
        log.warning("model OCR failed: %s %s", code, response.text[:300] if response is not None else "")
        # Wrong key or model: stop asking for a while. Busy: let it recover, Tesseract covers meanwhile.
        _pause_remote(600 if code in (401, 403, 404) else 60)
        return None
    try:
        text = response.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError):
        return None
    if not isinstance(text, str):
        return None
    text = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", text.strip()).translate(CLEAN)
    return "" if text.strip() == "NO_TEXT" else text


def _text_blocks_from(text: str) -> list[dict]:
    """Paragraphs of transcribed text; runs of | cell | rows become tables."""
    blocks = []
    for paragraph in re.split(r"\n\s*\n", text):
        lines = [line.rstrip() for line in paragraph.strip().splitlines()
                 if line.strip() and not re.fullmatch(r"\s*\|?[\s:|-]*-[\s:|-]*\|?\s*", line)]
        if not lines:
            continue
        if len(lines) >= 2 and all(line.lstrip().startswith("|") and line.count("|") >= 3 for line in lines):
            blocks.append({"kind": "table", "text": "\n".join(lines)})
        else:
            blocks.append({"kind": "text", "text": "\n".join(lines)})
    return blocks


def read_scan(png: bytes) -> list[dict]:
    """Blocks of one scanned page or photo: the language model first, Tesseract when it is unavailable."""
    if remote_ocr_enabled():
        text = _remote_text(png)
        if text is not None:
            return _text_blocks_from(text)
    if not shutil.which("tesseract"):
        return []
    with TESSERACT, Image.open(io.BytesIO(png)) as image:
        return ocr_blocks(image)


# --- chunking -------------------------------------------------------------

def _split_long(text: str, limit: int) -> list[str]:
    """Split prose at lines, sentences, then spaces, never inside a number or word."""
    parts = []
    while len(text) > limit:
        window = text[:limit]
        cut = max((m.end() for m in re.finditer(r"[.!?;]\s+|\n", window) if m.end() > limit // 2), default=0)
        cut = cut or window.rfind(" ") + 1 or limit
        parts.append(text[:cut].strip())
        text = text[cut:].strip()
    if text:
        parts.append(text)
    return parts


def _table_parts(text: str, caption: str) -> list[str]:
    """Split a large table by rows, repeating its caption and header on every part."""
    rows = text.split("\n")
    header, body = rows[0], rows[1:]
    prefix = (caption + "\n" if caption else "") + header
    parts, current = [], []
    for row in body:
        if current and len(prefix) + sum(len(r) + 1 for r in current) + len(row) > CHUNK_SIZE:
            parts.append(prefix + "\n" + "\n".join(current))
            current = []
        current.append(row)
    parts.append(prefix + ("\n" + "\n".join(current) if current else ""))
    return parts


def _tail(text: str) -> str:
    """The last whole sentences of a chunk, repeated so ideas spanning a boundary stay findable."""
    if len(text) <= OVERLAP:
        return ""
    tail = text[-OVERLAP:]
    match = re.search(r"[.!?]\s+|\n", tail)
    return tail[match.end():].strip() if match else ""


def chunk_blocks(blocks: list[dict], page: int) -> list[dict]:
    chunks: list[str] = []
    current = ""
    previous = ""
    for block in blocks:
        text = block["text"].strip()
        if not text:
            continue
        if block["kind"] == "table":
            caption = previous.split("\n")[-1][:200] if previous else ""
            if len(current) + len(text) + 2 <= CHUNK_SIZE:
                current = f"{current}\n\n{text}".strip()
            else:
                if current:
                    chunks.append(current)
                parts = _table_parts(text, caption)
                chunks.extend(parts[:-1])
                current = parts[-1]
            previous = ""
            continue
        for part in _split_long(text, CHUNK_SIZE - OVERLAP):
            if len(current) + len(part) + 2 > CHUNK_SIZE and current:
                chunks.append(current)
                carry = "" if "|" in current[-OVERLAP:] else _tail(current)
                current = f"{carry}\n{part}".strip()
            else:
                current = f"{current}\n\n{part}".strip()
        previous = text
    if current:
        chunks.append(current)
    return [{"page": page, "text": chunk} for chunk in chunks]


# --- entry point ----------------------------------------------------------

def _needs_ocr(page, blocks: list[dict]) -> bool:
    length = sum(len(b["text"]) for b in blocks)
    if length < 40:
        return True
    if length >= 200:
        return False
    covered = sum(abs(fitz.Rect(i["bbox"]) & page.rect) for i in page.get_image_info())
    return covered > abs(page.rect) * 0.5


def _open(data: bytes, filename: str):
    """Open a PDF and reject ones that cannot be processed. Call with PDF_LOCK held."""
    try:
        pdf = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise HTTPException(400, f"{filename}: could not read this PDF.") from exc
    if pdf.needs_pass:
        pdf.close()
        raise HTTPException(400, f"{filename}: password-protected PDFs are not supported.")
    if len(pdf) > MAX_PAGES:
        pdf.close()
        raise HTTPException(400, f"{filename}: PDFs must have {MAX_PAGES} pages or fewer.")
    if len(pdf) == 0:
        pdf.close()
        raise HTTPException(400, f"{filename}: could not read this PDF.")
    return pdf


def check(data: bytes, filename: str) -> None:
    """Quick checks done while uploading, so a broken file is reported at once."""
    if data.startswith(b"%PDF"):
        with PDF_LOCK:
            _open(data, filename).close()
        return
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format not in {"PNG", "JPEG", "WEBP"}:
                raise HTTPException(400, f"{filename}: use a PDF, PNG, JPG, or WEBP file.")
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise HTTPException(400, f"{filename}: could not read this image.") from exc


def _scan_png(image: Image.Image) -> bytes:
    image = ImageOps.exif_transpose(image).convert("L")
    image.thumbnail((3500, 3500))
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def _read_pages(pdf, numbers: list[int], filename: str) -> dict[int, list[dict]]:
    """Text of the given pages, with scanned ones read in parallel outside the PyMuPDF lock."""
    blocks, scans = {}, {}
    with PDF_LOCK:
        for number in numbers:
            try:
                page = pdf[number - 1]
                blocks[number] = _page_blocks(page)
                if _needs_ocr(page, blocks[number]) and ocr_available():
                    pix = page.get_pixmap(dpi=OCR_DPI if max(page.rect.width, page.rect.height) < 1000 else 150,
                                          colorspace=fitz.csGRAY, alpha=False)
                    scans[number] = pix.tobytes("png")
            except Exception:
                log.warning("%s: page %d failed", filename, number, exc_info=True)
                blocks[number] = []
    futures = {number: OCR_POOL.submit(read_scan, png) for number, png in scans.items()}
    for number, future in futures.items():
        try:
            scanned = future.result()
        except Exception:
            log.warning("%s: OCR of page %d failed", filename, number, exc_info=True)
            continue
        if sum(len(b["text"]) for b in scanned) > sum(len(b["text"]) for b in blocks[number]):
            blocks[number] = scanned
    return blocks


def extract(data: bytes, filename: str, warnings: list[str] | None = None) -> tuple[list[dict], int]:
    warnings = [] if warnings is None else warnings
    chunks: list[dict] = []
    if data.startswith(b"%PDF"):
        with PDF_LOCK:
            pdf = _open(data, filename)
            total = len(pdf)
        try:
            unread = []
            for start in range(1, total + 1, OCR_BATCH):
                pages = _read_pages(pdf, list(range(start, min(start + OCR_BATCH, total + 1))), filename)
                for number, blocks in pages.items():
                    page_chunks = chunk_blocks(blocks, number)
                    if not page_chunks:
                        unread.append(number)
                    chunks.extend(page_chunks)
            if unread and chunks:
                shown = ", ".join(map(str, unread[:10])) + ("…" if len(unread) > 10 else "")
                warnings.append(f"{filename}: no text could be read on page {shown}.")
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(400, f"{filename}: could not read this PDF.") from exc
        finally:
            with PDF_LOCK:
                pdf.close()
    else:
        check(data, filename)
        try:
            with Image.open(io.BytesIO(data)) as image:
                png = _scan_png(image)
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
            raise HTTPException(400, f"{filename}: could not read this image.") from exc
        chunks = chunk_blocks(read_scan(png), 1)
        total = 1
    if not chunks:
        extra = (" Try a clearer image or a PDF with selectable text." if ocr_available()
                 else " Make sure Tesseract is installed for scanned pages and images.")
        raise HTTPException(400, f"{filename}: no readable text found." + extra)
    return chunks, total
