"""Check an answer against the retrieved passages: citations, supporting excerpts, and numbers."""
from __future__ import annotations

import re
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation

from vector_store import STOPWORDS, terms

CITATION = re.compile(r"[\[【]\s*S\d+(?:\s*[,;]\s*S\d+)*\s*[\]】]")
NUMBER = re.compile(r"(?<![A-Za-z_\d.])(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?")


def clean_citations(answer: str, count: int) -> tuple[str, list[str]]:
    """Normalise citation markers to [S1][S2] and drop any that point to no passage."""
    cited: list[str] = []

    def replace(match):
        valid = [f"S{n}" for n in re.findall(r"\d+", match.group()) if 1 <= int(n) <= count]
        cited.extend(valid)
        return "".join(f"[{v}]" for v in valid)

    answer = CITATION.sub(replace, answer)
    return answer, list(dict.fromkeys(cited))


def _words(text: str) -> set[str]:
    return {t for t in terms(text) if t not in STOPWORDS}


def excerpt(passage: str, needle: str, size: int = 320) -> str:
    """The part of a passage that best matches the question and the sentences citing it."""
    lines = [" ".join(line.split()) for line in re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z])", passage)]
    lines = [line for line in lines if line]
    if not lines:
        return ""
    wanted = _words(needle)
    scores = [len(wanted & _words(line)) for line in lines]
    start = end = max(range(len(lines)), key=lambda i: scores[i])
    length = len(lines[start])
    while True:
        options = [i for i in (start - 1, end + 1) if 0 <= i < len(lines) and length + len(lines[i]) < size]
        if not options:
            break
        pick = max(options, key=lambda i: (scores[i], i > end))
        start, end = min(start, pick), max(end, pick)
        length += len(lines[pick]) + 1
    # Table rows stay on their own lines so values remain readable next to their labels.
    text = ""
    for line in lines[start:end + 1]:
        text += ("\n" if "|" in line or text.rsplit("\n", 1)[-1].count("|") else " ") + line
    text = text.strip()
    clipped = text[:size]
    return ("…" if start else "") + clipped + ("…" if end < len(lines) - 1 or len(text) > size else "")


def citing_sentences(answer: str, label: str) -> str:
    return " ".join(line for line in re.split(r"\n+|(?<=[.!?])\s+", answer) if f"[{label}]" in line)


def _numbers(text: str) -> list[tuple[str, Decimal]]:
    result = []
    for match in NUMBER.finditer(text.replace("−", "-")):
        try:
            result.append((match.group(), Decimal(match.group().replace(",", ""))))
        except InvalidOperation:
            continue
    return result


def unverified_numbers(answer: str, evidence: list[str], calculations: list[dict]) -> list[str]:
    """Numbers in an answer that appear neither in the sources nor in a Python calculation.

    Signs are ignored ("fell by 4.25%" restates -4.25%). This is a warning, not proof of correctness.
    """
    # Lenient for sources, so "2025" in an answer matches "FY2025" in a table header.
    known = {Decimal(n.replace(",", "")) for text in evidence
             for n in re.findall(r"(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?", text)}
    results = {value for c in calculations for _, value in _numbers(c["result"])}
    body = CITATION.sub(" ", answer)
    body = re.sub(r"(?m)^\s*(?:#{1,6}\s*)?(?:\*\*)?(?:Step\s+)?\d{1,2}[.):](?=\s|\*)", " ", body)  # list and step labels
    body = re.sub(r"(?i)\b(?:page|pages|p\.|table|figure|step|section|chapter)\s*\d+(?:\.\d+)?", " ", body)
    unknown = []
    for written, value in _numbers(body):
        if value == value.to_integral_value() and value <= 12 and "." not in written:
            continue
        if value == 100 or value in known or value in results:
            continue
        step = Decimal(1).scaleb(value.as_tuple().exponent)
        # A calculated ratio may be shown rounded, or as a percentage.
        candidates = [r * scale for r in results for scale in (1, 100)]
        if any(c.copy_abs().quantize(step, rounding=mode) == value
               for c in candidates if c.adjusted() < 20 for mode in (ROUND_HALF_UP, ROUND_HALF_EVEN)):
            continue
        unknown.append(written)
    return list(dict.fromkeys(unknown))[:12]
