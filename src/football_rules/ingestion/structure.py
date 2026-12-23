"""Structure-aware chunks: whole rule items plus a breadcrumb of where they belong.

A chunk is still one contiguous range of one page's cleaned text, so character
provenance and page citations work exactly as with the recursive splitter. The
breadcrumb (Law > section > list lead-in) is stored separately in `heading`.
"""

import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterable
from typing import Any

from football_rules.ingestion.chunking import (
    ChunkConfig,
    source_positions,
    source_ranges,
)
from football_rules.ingestion.cleaning import COMMON_HEADINGS, NUMBERED_HEADING

LAW_TITLES = {
    "en": (
        "The Field of Play",
        "The Ball",
        "The Players",
        "The Players’ Equipment",
        "The Referee",
        "The Other Match Officials",
        "The Duration of the Match",
        "The Start and Restart of Play",
        "The Ball In and Out of Play",
        "Determining the Outcome of a Match",
        "Offside",
        "Fouls and Misconduct",
        "Free Kicks",
        "The Penalty Kick",
        "The Throw-in",
        "The Goal Kick",
        "The Corner Kick",
    ),
    "ru": (
        "Поле для игры",
        "Мяч",
        "Игроки",
        "Экипировка игроков",
        "Судья",
        "Другие официальные лица матча",
        "Продолжительность матча",
        "Начало и возобновление игры",
        "Мяч в игре и не в игре",
        "Определение результата матча",
        "«Вне игры»",
        "Нарушения правил и недисциплинированное поведение",
        "Штрафные удары",
        "Пенальти",
        "Вбрасывание мяча",
        "Удар от ворот",
        "Угловой удар",
    ),
}
LAW_PAGE = re.compile(r"^(?:(?:Law|Правило)\s+(\d{1,2})|(\d{1,2})\s+Правило)$")
# Separator pages that start every other chapter of the book.
CHAPTERS = (
    (
        "var",
        re.compile(
            r"^(?:Video assistant referee \(VAR\) protocol|Протокол видео)",
            re.IGNORECASE,
        ),
    ),
    (
        "quality",
        re.compile(r"^(?:FIFA Quality Programme|Программа качества)", re.IGNORECASE),
    ),
    (
        "changes",
        re.compile(
            r"^(?:Law changes|Изменения в Правилах|Поправки (?:к|в) Правил)",
            re.IGNORECASE,
        ),
    ),
    ("glossary", re.compile(r"^(?:Glossary|Глоссарий|Словарь)$", re.IGNORECASE)),
    (
        "guidelines",
        re.compile(
            r"^(?:Practical guidelines|Практическое руководство)", re.IGNORECASE
        ),
    ),
)
SENTENCE_END = re.compile(r"(?<=[.!?;])\s+(?=[^\W\d_a-zа-я]|\*|«)")
WORD = re.compile(r"[^\W\d_]+")
SINGLE_LETTER_WORDS = set("вскоуиая") | {"a", "i"}


def vocabulary(pages: Iterable[dict[str, Any]]) -> Counter[str]:
    return Counter(
        word.casefold() for page in pages for word in WORD.findall(page["cleaned_text"])
    )


def repair_text(text: str, words: Counter[str]) -> str:
    """Rejoin words broken by PDF extraction: 'за мена' -> 'замена', 'видео- помощника'."""
    text = re.sub(r"(?<=[^\W\d_])- (?=[^\W\d_])", _join_hyphen(words), text)

    def join(match: re.Match[str]) -> str:
        left, right = match.group(1), match.group(2)
        a, b, whole = left.casefold(), right.casefold(), (left + right).casefold()
        if words[whole] < 2 or (len(a) == 1 and left in SINGLE_LETTER_WORDS):
            return match.group(0)
        return left + right if min(words[a], words[b]) <= 3 else match.group(0)

    # Two passes: matches consume both words, so odd pairs need a second look.
    for offset in ("", r"(?<=[^\W\d_] )"):
        text = re.sub(offset + r"\b([^\W\d_]+) ([^\W\d_]+)\b", join, text)
    return re.sub(r" +([,;.])(?=\s|$)", r"\1", text)


def _join_hyphen(words: Counter[str]):
    def replace(match: re.Match[str]) -> str:
        text, at = match.string, match.start()
        left = re.search(r"[^\W\d_]+$", text[:at])
        right = re.match(r"[^\W\d_]+", text[match.end() :])
        whole = (left.group() + right.group()).casefold() if left and right else ""
        return "" if words[whole] else "-"

    return replace


def annotate(pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach {chapter, law} to every page of one document, in page order."""
    chapter, law, result = "front", None, []
    for page in pages:
        first = page["blocks"][0]["text"].strip() if page["blocks"] else ""
        match = LAW_PAGE.match(first)
        if match:
            chapter, law = "laws", int(match.group(1) or match.group(2))
        elif len(page["blocks"]) <= 2 and len(page["cleaned_text"]) < 120:
            for name, pattern in CHAPTERS:
                if pattern.match(first):
                    chapter, law = name, None
        result.append({"chapter": chapter, "law": law})
    return result


def _pieces(text: str, start: int, end: int, size: int) -> list[tuple[int, int]]:
    """Split one oversized block at sentence ends, else at line breaks or spaces."""
    if end - start <= size:
        return [(start, end)]
    body = text[start:end]
    cuts = [m.end() for m in SENTENCE_END.finditer(body)]
    cuts += [m.end() for m in re.finditer(r"\n", body)]
    result, left = [], 0
    while len(body) - left > size:
        fitting = [c for c in cuts if left < c <= left + size]
        cut = max(fitting) if fitting else body.rfind(" ", left + 1, left + size) + 1
        if cut <= left:
            cut = left + size
        result.append((start + left, start + cut))
        left = cut
    result.append((start + left, end))
    return result


def structured_chunks(
    pages: list[dict[str, Any]], size: int, minimum: int = 0
) -> list[dict[str, Any]]:
    """Chunk one document. `minimum`: glue sections shorter than this to the next one."""
    words = vocabulary(pages)
    chunks: list[dict[str, Any]] = []
    section = sub = lead = parent = ""
    previous = None

    for page, place in zip(pages, annotate(pages), strict=True):
        language, law = page["language"], place["law"]
        title = LAW_TITLES[language][law - 1] if law else ""
        if (place["chapter"], law) != previous:
            section = sub = lead = parent = ""
            previous = (place["chapter"], law)

        prefix = (
            f"{'Law' if language == 'en' else 'Правило'} {law} – {title}" if law else ""
        )
        positions, text = source_positions(page), page["cleaned_text"]
        units, cursor = [], 0

        for block in page["blocks"]:
            start, end = cursor, cursor + len(block["text"])
            cursor = end + 2
            content = block["text"].strip()
            if LAW_PAGE.match(content) or (title and content == title):
                continue  # running title, already in the breadcrumb

            kind = block["kind"]
            numbered = kind == "heading" and bool(NUMBERED_HEADING.match(content))
            if numbered:
                section, sub, lead, parent = content, "", "", ""
            elif kind == "heading" or content in COMMON_HEADINGS:
                sub, lead, parent = content, "", ""
            elif kind != "list_item":
                lead = parent = ""

            trail = [prefix, section, sub]
            if kind == "list_item":
                trail += [lead, parent if block["list_level"] else ""]
            for a, b in _pieces(text, start, end, size):
                units.append(
                    {
                        "start": a,
                        "end": b,
                        "trail": list(trail),
                        "head": kind == "heading",
                        "numbered": numbered,
                        "opens": content.endswith(":"),
                    }
                )
            if kind == "text" and content.endswith(":"):
                lead = _last_sentence(content)
            if kind == "list_item" and not block["list_level"]:
                parent = content.lstrip("• ") if content.endswith(":") else ""

        groups: list[list[dict[str, Any]]] = []
        for unit in units:
            current = groups[-1] if groups else None
            if current is None:
                groups.append([unit])
                continue
            length = unit["end"] - current[0]["start"]
            only_heads = all(u["head"] for u in current)
            short = current[-1]["end"] - current[0]["start"] < minimum
            if length <= size and (only_heads or not unit["head"] or short):
                current.append(unit)
                continue
            # A heading or a list lead-in must not be left behind its content.
            carried = []
            while len(current) > 1 and (current[-1]["head"] or current[-1]["opens"]):
                carried.insert(0, current.pop())
            groups.append([*carried, unit])

        for group in groups:
            start, end = group[0]["start"], group[-1]["end"]
            body = text[start:end].strip()
            if not body:
                continue
            trail = [part for part in group[0]["trail"] if part]
            if group[0]["head"]:
                trail = [part for part in trail if part not in body]
            chunks.append(
                {
                    "document_id": page["document_id"],
                    "language": language,
                    "pdf_page": page["pdf_page"],
                    "printed_page": page["printed_page"],
                    "chapter": place["chapter"],
                    "law": law,
                    "section": group[-1]["trail"][1],
                    "heading": repair_text(" > ".join(trail), words),
                    "text": repair_text(body, words),
                    "cleaned_start": start,
                    "cleaned_end": end,
                    "source_spans": source_ranges(positions[start:end], page["text"]),
                }
            )
    return chunks


def chunk_documents(
    pages: list[dict[str, Any]], config: ChunkConfig
) -> list[dict[str, Any]]:
    """Structured chunk records; `text` starts with the breadcrumb used everywhere."""
    documents: dict[str, list[dict[str, Any]]] = {}
    for page in pages:
        documents.setdefault(page["document_id"], []).append(page)

    records = []
    for document_pages in documents.values():
        by_number = {page["pdf_page"]: page for page in document_pages}
        for chunk in structured_chunks(document_pages, config.chunk_size):
            page = by_number[chunk["pdf_page"]]
            if chunk["heading"]:
                chunk["text"] = f"{chunk['heading']}\n{chunk['text']}"
            record = {
                **{
                    key: page[key]
                    for key in (
                        "edition",
                        "publisher",
                        "source_url",
                        "source_sha256",
                        "cleaning_version",
                        "cleaning_flags",
                    )
                },
                **chunk,
                "chunking": config.parameters(),
            }
            identity = json.dumps(record, sort_keys=True, ensure_ascii=False)
            records.append(
                {"chunk_id": hashlib.sha256(identity.encode()).hexdigest(), **record}
            )
    return records


def _last_sentence(text: str, limit: int = 220) -> str:
    return SENTENCE_END.split(text)[-1][-limit:]
