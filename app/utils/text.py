"""Fit text into a size limit."""


def split_pages(text: str, max_chars: int) -> list[str]:
    """Split text into pages, at line ends if possible. Joining the pages gives the text back."""
    pages: list[str] = []

    while len(text) > max_chars:
        cut = text.rfind("\n", 0, max_chars) + 1 or max_chars
        pages.append(text[:cut])
        text = text[cut:]

    return [*pages, text]


def shorten(text: str, max_chars: int) -> str:
    """Cut a single line that is too long and mark the cut."""
    return text if len(text) <= max_chars else f"{text[: max_chars - 1].rstrip()}…"
