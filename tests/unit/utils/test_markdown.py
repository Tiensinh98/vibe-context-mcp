import pytest

from app.core.constants import HEADING_MAX_LENGTH
from app.core.errors import InvalidInputError
from app.utils.markdown import (
    INTRO_KEY,
    Chunk,
    join_sections,
    put_section,
    split_chunks,
    split_sections,
)


def test_split_and_join_keep_the_document() -> None:
    markdown = "# Title\n\nIntro.\n\n## One\n\nText\n\n### Inner\n\nMore\n\n## Two\n\nEnd\n"

    sections = split_sections(markdown)

    assert list(sections) == [INTRO_KEY, "One", "Two"]
    assert join_sections(sections.values()) == markdown


@pytest.mark.parametrize("fence", ["```", "~~~", "````"])
def test_headings_inside_code_fences_do_not_split(fence: str) -> None:
    markdown = f"## Commands\n\n{fence}bash\n## not a heading\n{fence}\n\n## Next\n\nx\n"

    assert list(split_sections(markdown)) == ["Commands", "Next"]


def test_shorter_or_labelled_fence_does_not_close_a_block() -> None:
    markdown = "## A\n\n````\n```\n## no\n```python\n## no\n````\n\n## B\n"

    assert list(split_sections(markdown)) == ["A", "B"]


def test_inline_code_does_not_open_a_fence() -> None:
    assert list(split_sections("## A\n\n```x``` inline\n\n## B\n")) == ["A", "B"]


def test_repeated_headings_get_unique_keys() -> None:
    assert list(split_sections("## A\n1\n## A\n2\n## A #2\n3\n")) == ["A", "A #2", "A #2 #2"]


def test_windows_line_endings_are_normalized() -> None:
    assert split_sections("## A\r\n\r\nx\r\n") == {"A": "## A\n\nx"}


@pytest.mark.parametrize("content", ["bad\x00text", f"## {'x' * (HEADING_MAX_LENGTH + 1)}\n"])
def test_unstorable_content_is_rejected(content: str) -> None:
    with pytest.raises(InvalidInputError):
        split_sections(content)


def test_put_section_replaces_in_place_and_keeps_the_heading() -> None:
    sections = split_sections("## A\n\nold\n\n## B\n\nb\n")

    assert put_section(sections, "A", "new") == {"A": "## A\n\nnew", "B": "## B\n\nb"}


def test_put_section_adds_a_new_section_at_the_end() -> None:
    assert list(put_section({"A": "## A"}, "B", "text")) == ["A", "B"]


def test_put_section_with_another_heading_renames() -> None:
    sections = split_sections("## Old\n\n1\n\n## B\n\n2\n")

    assert put_section(sections, "Old", "## New\n\n1") == {"New": "## New\n\n1", "B": "## B\n\n2"}


@pytest.mark.parametrize("content", ["second, edited", "## A\n\nsecond, edited"])
def test_put_section_edits_a_repeated_heading(content: str) -> None:
    sections = split_sections("## A\n\nfirst\n\n## A\n\nsecond\n")

    assert put_section(sections, "A #2", content) == {
        "A": "## A\n\nfirst",
        "A #2": "## A\n\nsecond, edited",
    }


@pytest.mark.parametrize(
    ("key", "content"),
    [
        ("A", "## A\n\nx\n\n## B2\n\ny"),
        ("A", "x\n\n## C\n\ny"),
        ("A", "## B\n\nx"),
        (INTRO_KEY, "## A\n\nx"),
    ],
)
def test_put_section_rejects_ambiguous_edits(key: str, content: str) -> None:
    with pytest.raises(InvalidInputError):
        put_section({INTRO_KEY: "# T", "A": "## A", "B": "## B"}, key, content)


def test_chunks_follow_inner_headings() -> None:
    section = "## A\n\nintro\n\n### B\n\none\n\ntwo\n\n#### C ##\n\nthree"

    assert split_chunks(section, 100) == [
        Chunk(None, "intro"),
        Chunk("B", "one\ntwo"),
        Chunk("C", "three"),
    ]


def test_long_text_is_cut_between_items_and_nothing_is_lost() -> None:
    words = [f"word{i}" for i in range(400)]
    section = "## A\n\n- " + " ".join(words[:50]) + "\n- " + " ".join(words[50:])

    chunks = split_chunks(section, 300)

    assert all(len(chunk.text) <= 300 for chunk in chunks)
    assert " ".join(chunk.text for chunk in chunks).replace("- ", "").split() == words


def test_text_without_spaces_is_still_cut() -> None:
    assert [len(chunk.text) for chunk in split_chunks("x" * 250, 100)] == [100, 100, 50]


def test_code_fence_content_is_not_read_as_a_heading() -> None:
    chunks = split_chunks("## A\n\n```\n# comment\n\n### no\n```", 100)

    assert chunks == [Chunk(None, "```\n# comment\n\n### no\n```")]


@pytest.mark.parametrize("section", ["", "## Only a heading"])
def test_section_without_text_has_no_chunks(section: str) -> None:
    assert split_chunks(section, 100) == []
