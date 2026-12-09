"""Downloadable question paper, answer key and solutions, typeset with PyMuPDF."""
from __future__ import annotations

import html
import io
import re

import pymupdf

SYMBOLS = {"times": "×", "div": "÷", "cdot": "·", "pm": "±", "mp": "∓", "approx": "≈", "neq": "≠", "ne": "≠",
           "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "to": "→", "rightarrow": "→", "Rightarrow": "⇒",
           "infty": "∞", "degree": "°", "circ": "°", "sum": "∑", "prod": "∏", "int": "∫", "partial": "∂",
           "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "Delta": "Δ", "epsilon": "ε", "theta": "θ",
           "lambda": "λ", "mu": "μ", "nu": "ν", "pi": "π", "rho": "ρ", "sigma": "σ", "Sigma": "Σ", "tau": "τ",
           "phi": "φ", "omega": "ω", "Omega": "Ω", "propto": "∝", "ldots": "…", "cdots": "⋯"}
GROUP = r"\{((?:[^{}]|\{(?:[^{}]|\{[^{}]*\})*\})*)\}"
MATH = re.compile(r"\$\$(.+?)\$\$|\\\[(.+?)\\\]|\\\((.+?)\\\)", re.S)
DOLLAR = re.compile(r"(?<![\\\w])\$([^$\n]+)\$")


def _is_math(body: str, after: str) -> bool:
    """The same money-versus-math rules as public/render.js."""
    spaced = body != body.strip()
    if re.search(r"\\[a-zA-Z]+", body):
        return True
    if not body.strip() or re.search(r"\b[a-zA-Z]{3,}\s+[a-zA-Z]{2,}\b", body):
        return False
    if spaced:
        return body[0].isspace() and body[-1].isspace() and bool(re.search(r"[=^]", body))
    return not after.isdigit()


def _tex(source: str) -> str:
    """LaTeX to readable linear math. Superscripts and subscripts stay raised and lowered."""
    text = source.strip()
    text = re.sub(r"\\(?:text|mathrm|mathbf|mathit|operatorname|boxed)\s*" + GROUP, r"\1", text)

    def wrap(part):
        return part if re.fullmatch(r"-?[\w.]+|\\[a-zA-Z]+|\(.*\)", part.strip()) else f"({part})"

    for _ in range(4):
        def fraction(m):
            value = f"{wrap(m[1])}/{wrap(m[2])}"
            before, after = m.string[:m.start()].rstrip()[-1:], m.string[m.end():].lstrip()[:1]
            # "(1/2)mv" must not read as 1/(2mv).
            return f"({value})" if before.isalnum() or after.isalnum() or after == "(" else value

        text = re.sub(r"\\[dt]?frac\s*" + GROUP + r"\s*" + GROUP, fraction, text)
        text = re.sub(r"\\sqrt\s*" + GROUP, r"√(\1)", text)
    text = re.sub(r"\\\\", "; ", text)
    text = re.sub(r"\\(?:begin|end)\{[\w*]+\}|\\(?:left|right|displaystyle)(?![a-zA-Z])|&", "", text)
    text = re.sub(r"\\([%$#_{}])", lambda m: {"{": "\x01", "}": "\x02", "_": "\x03"}.get(m[1], m[1]), text)
    text = re.sub(r"\\([a-zA-Z]+)", lambda m: SYMBOLS.get(m[1], " " if m[1] in ("quad", "qquad") else m[1]), text)
    text = re.sub(r"\\[,;:! ]", " ", text)
    return _scripts(html.escape(text, quote=False), everything=True)


def _scripts(text: str, everything: bool = False) -> str:
    sub = r"(?<=[\w)\]])_" if everything else r"(?<=[A-Za-z)])_(?=\{|\d)"
    for pattern, tag in ((r"(?<=[\w)\]])\^", "sup"), (sub, "sub")):
        text = re.sub(pattern + r"(?:\{([^{}]*)\}|([+\-−]?(?:\d+|[A-Za-z]+\b)|[°*′]))", lambda m: f"<{tag}>{m[1] or m[2]}</{tag}>", text)
    return text.replace("{", "").replace("}", "") .replace("\x01", "{").replace("\x02", "}").replace("\x03", "_") if everything else text


def rich(text: str) -> str:
    """Markdown and LaTeX in a question to simple HTML with no raw delimiters."""
    kept: list[str] = []

    def keep(value: str) -> str:
        kept.append(value)
        return f"\ue000{len(kept) - 1}\ue001"

    text = re.sub(r"`([^`]*)`", lambda m: keep(_scripts(html.escape(m[1].replace("**", "^"), quote=False))), str(text))
    text = MATH.sub(lambda m: keep(_tex(next(g for g in m.groups() if g is not None))), text)
    position = 0
    while match := DOLLAR.search(text, position):
        if _is_math(match[1], text[match.end():match.end() + 1]):
            replacement = keep(_tex(match[1]))
            text = text[:match.start()] + replacement + text[match.end():]
            position = match.start() + len(replacement)
        else:
            position = match.start() + 1
    text = re.sub(r"\\(?:[dt]?frac|sqrt)\s*" + GROUP + r"(?:\s*" + GROUP + r")?", lambda m: keep(_tex(m[0])), text)
    text = text.replace("\\$", "$").replace("$$", "")
    text = _scripts(html.escape(text, quote=False))
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\\([a-zA-Z]+)", lambda m: SYMBOLS.get(m[1], m[0]), text)
    text = text.replace("\n", "<br/>")
    return re.sub(r"\ue000(\d+)\ue001", lambda m: kept[int(m[1])], text)


CSS = """body { font-family: serif; font-size: 11pt; line-height: 1.35; }
h1 { text-align: center; font-size: 17pt; margin: 0; } h2 { text-align: center; font-size: 13pt; margin: 4pt 0; }
h3 { font-size: 12pt; margin: 16pt 0 6pt; border-bottom: 1px solid black; padding-bottom: 2pt; }
p { margin: 3pt 0; } .question { margin-top: 12pt; } .center { text-align: center; } td { padding: 2pt 4pt; vertical-align: top; }
.option { margin-left: 24pt; } .marks { font-weight: bold; } .note { font-size: 9pt; color: #444; }
.answer { margin-left: 24pt; }"""


def _html(paper: dict, kind: str) -> str:
    heading = {"paper": "", "key": "Answer Key", "solutions": "Detailed Solutions"}[kind]
    parts = []
    if paper.get("institution"):
        parts.append(f"<h1>{html.escape(paper['institution'])}</h1>")
    parts.append(f"<h2>{html.escape(paper['title'])}{' — ' + heading if heading else ''}</h2>")
    facts = [f"Total marks: {paper['total_marks']:g}", f"Difficulty: {paper['difficulty'].title()}"]
    if paper.get("duration"):
        facts.append(f"Time: {paper['duration']} minutes")
    parts.append(f"<p class='center'>{'&#160;&#160;|&#160;&#160;'.join(facts)}</p>")
    if kind == "paper":
        parts.append("<p>Name: ______________________&#160;&#160;&#160;&#160;Roll No: ______________</p>")
        if paper.get("instructions"):
            parts.append("<p><b>General instructions</b></p>")
            parts.extend(f"<p class='option'>{i}. {html.escape(t)}</p>" for i, t in enumerate(paper["instructions"], 1))
    section = None
    for q in paper["questions"]:
        if q["section"] != section:
            section = q["section"]
            parts.append(f"<h3>{html.escape(section)}</h3>")
        label = f"<b>Q{q['number']}.</b>"
        marks = f"<span class='marks'>[{q['marks']:g} mark{'s' if q['marks'] != 1 else ''}]</span>"
        if kind == "key":
            if q["type"] == "mcq":
                answer = f"({'abcd'[q['correct']]}) {rich(q['options'][q['correct']])}"
            else:
                answer = rich(f"{q['answer']} {q['unit']}".strip())
            parts.append(f"<p>{label} {answer} {marks}</p>")
            continue
        parts.append(f"<p class='question'>{label} {rich(q['question'])} {marks}</p>")
        for i, option in enumerate(q["options"]):
            parts.append(f"<p class='option'>({'abcd'[i]}) {rich(option)}</p>")
        if kind == "paper":
            if q["type"] != "mcq":
                parts.append("<p><br/><br/></p>")
            continue
        if q["type"] == "mcq":
            answer = f"({'abcd'[q['correct']]}) {rich(q['options'][q['correct']])}"
        else:
            answer = rich(f"{q['answer']} {q['unit']}".strip())
        parts.append(f"<p class='answer'><b>Answer:</b> {answer}</p>")
        if q["explanation"]:
            parts.append(f"<p class='answer'><b>Explanation:</b> {rich(q['explanation'])}</p>")
        if q.get("source"):
            parts.append(f"<p class='answer note'>Source: {html.escape(q['source']['name'])}, page {q['source']['page']}</p>")
    return "".join(parts)


def render_pdf(paper: dict, kind: str) -> bytes:
    story = pymupdf.Story(_html(paper, kind), user_css=CSS)
    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)
    page = pymupdf.paper_rect("a4")
    area = page + (54, 54, -54, -60)
    more = True
    while more:
        device = writer.begin_page(page)
        more, _ = story.place(area)
        story.draw(device)
        writer.end_page()
    writer.close()
    with pymupdf.open("pdf", buffer.getvalue()) as document:
        for number, sheet in enumerate(document, 1):
            sheet.insert_text((page.width / 2 - 28, page.height - 30), f"Page {number} of {len(document)}", fontsize=9)
        return document.tobytes(garbage=3, deflate=True)
