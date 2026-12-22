"""Split Markdown documents into `##` sections and edit single sections.

Documents are plain `dict[str, str]` values here: section key to raw Markdown, in document order.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from app.core.constants import HEADING_MAX_LENGTH
from app.core.errors import InvalidInputError

INTRO_KEY = "(intro)"
"""Key of the text above the first `##` heading."""

_HEADING = re.compile(r"^## +(?P<title>.+?)(?: +#+)?\s*$")
_ANY_HEADING = re.compile(r"^#{1,6} +\S")
_INNER_HEADING = re.compile(r"^#{3,6} +(?P<title>.+?)(?: +#+)?\s*$")
_LIST_ITEM = re.compile(r"^(?:[-*+]|\d+[.)]) +\S")
_FENCE = re.compile(r"^ {0,3}(?P<marker>`{3,}|~{3,})(?P<rest>.*)$")


def split_sections(markdown: str) -> dict[str, str]:
    """Split a document at its `##` headings, ignoring headings inside code fences.

    Repeated headings get a ` #2`, ` #3` suffix so that every key is unique.

    Args:
        markdown: The whole document.

    Returns:
        The sections in document order. Blank text yields no sections.

    Raises:
        InvalidInputError: If the text has NUL characters or a heading is too long.
    """
    if "\x00" in markdown:
        raise InvalidInputError("Content must not contain NUL characters.")

    blocks: list[tuple[str, list[str]]] = [(INTRO_KEY, [])]
    fence: str | None = None

    for line in markdown.replace("\r\n", "\n").split("\n"):
        heading = _HEADING.match(line) if fence is None else None

        if heading:
            blocks.append((" ".join(heading["title"].split()), []))

        blocks[-1][1].append(line)
        fence = _next_fence(line, fence)

    sections: dict[str, str] = {}

    for title, lines in blocks:
        if len(title) > HEADING_MAX_LENGTH:
            raise InvalidInputError(
                f"Heading is longer than {HEADING_MAX_LENGTH} characters: {title[:80]!r}..."
            )

        text = "\n".join(lines).strip("\n")

        if text.strip():
            sections[_unique_key(title, sections)] = text

    return sections


def join_sections(texts: Iterable[str]) -> str:
    """Render section texts as one Markdown document."""
    return "\n\n".join(texts) + "\n"


def put_section(sections: Mapping[str, str], key: str, content: str) -> dict[str, str]:
    """Return the document with one section replaced in place, or added at the end if it is new.

    `content` may include its own `##` heading. Without one, the section keeps its heading.
    A different heading renames the section.

    Args:
        sections: The current document.
        key: The section to replace or add.
        content: The new Markdown of this one section.

    Returns:
        A new document; the input is not changed.

    Raises:
        InvalidInputError: If `content` is not exactly one section, or a rename hits another one.
    """
    old_heading = sections[key].split("\n", 1)[0] if key in sections else f"## {key}"

    if key != INTRO_KEY and not _HEADING.match(content.strip("\n").split("\n", 1)[0]):
        content = f"{old_heading}\n\n{content.strip()}"

    parsed = split_sections(content)

    if len(parsed) != 1 or (key == INTRO_KEY) != (INTRO_KEY in parsed):
        raise InvalidInputError(
            "Content must be exactly one section. Use `###` for inner headings, "
            "or write each `##` section separately."
        )

    title, text = next(iter(parsed.items()))
    # A repeated heading is stored under a numbered key, so compare headings instead of keys.
    new_key = key if title in (key, *split_sections(old_heading)) else title

    if new_key != key and new_key in sections:
        raise InvalidInputError(f"Cannot rename {key!r}: section {new_key!r} already exists.")

    if key not in sections:
        return {**sections, new_key: text}

    return {
        new_key if item == key else item: text if item == key else old
        for item, old in sections.items()
    }


@dataclass(frozen=True, slots=True)
class Chunk:
    """A piece of a section, small enough to embed. `heading` is the nearest inner heading."""

    heading: str | None
    text: str


def split_chunks(section: str, max_chars: int) -> list[Chunk]:
    """Split a section at inner headings, then at paragraphs, list items and lines.

    Args:
        section: Raw Markdown of one section, including its `##` heading.
        max_chars: Upper limit for the text of a chunk.

    Returns:
        Chunks in document order. Heading lines are not part of the text.
    """
    chunks: list[Chunk] = []
    heading: str | None = None
    current = ""

    for block in _blocks(section):
        title = _INNER_HEADING.match(block)

        if title or _HEADING.match(block):
            if current:
                chunks.append(Chunk(heading, current))

            heading, current = (title["title"] if title else None), ""
            continue

        for piece in _pieces(block, max_chars):
            if current and len(current) + len(piece) + 1 > max_chars:
                chunks.append(Chunk(heading, current))
                current = ""

            current = f"{current}\n{piece}" if current else piece

    if current:
        chunks.append(Chunk(heading, current))

    return chunks


def _blocks(section: str) -> list[str]:
    """Split into headings, paragraphs and list items. A code fence stays in one block."""
    blocks: list[list[str]] = [[]]
    fence: str | None = None

    for line in section.split("\n"):
        is_heading = fence is None and line.startswith("#") and _ANY_HEADING.match(line) is not None
        starts_item = fence is None and _LIST_ITEM.match(line) is not None

        if is_heading or starts_item or (fence is None and not line.strip()):
            blocks.append([])

        blocks[-1].append(line)
        fence = _next_fence(line, fence)

        if is_heading:
            blocks.append([])

    return [text for lines in blocks if (text := "\n".join(lines).strip("\n")).strip()]


def _pieces(block: str, max_chars: int) -> list[str]:
    """Cut a block that is too long, at line ends or spaces if possible."""
    pieces: list[str] = []

    while len(block) > max_chars:
        cut = max(block.rfind("\n", 1, max_chars), block.rfind(" ", max_chars // 2, max_chars))
        cut = cut if cut > 0 else max_chars
        pieces.append(block[:cut].rstrip())
        block = block[cut:].lstrip()

    return [piece for piece in [*pieces, block] if piece]


def _next_fence(line: str, fence: str | None) -> str | None:
    """Return the open code fence marker after reading `line`, or `None` outside a fence."""
    match = _FENCE.match(line)

    if match is None:
        return fence

    marker, rest = match["marker"], match["rest"]

    if fence is None:
        is_inline_code = marker[0] == "`" and "`" in rest
        return None if is_inline_code else marker

    closes = marker[0] == fence[0] and len(marker) >= len(fence) and not rest.strip()

    return None if closes else fence


def _unique_key(title: str, taken: Mapping[str, str]) -> str:
    key, number = title, 1

    while key in taken:
        number += 1
        key = f"{title} #{number}"

    return key
