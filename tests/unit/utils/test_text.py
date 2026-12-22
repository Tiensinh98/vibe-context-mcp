from app.utils.text import shorten, split_pages


def test_pages_end_at_lines_and_keep_everything() -> None:
    text = "\n".join(f"line {number}" for number in range(100)) + "\n" + "x" * 130

    pages = split_pages(text, 50)

    assert "".join(pages) == text
    assert all(len(page) <= 50 for page in pages)
    assert pages[0].endswith("\n")


def test_short_text_is_one_page() -> None:
    assert split_pages("", 10) == [""]
    assert split_pages("abc", 3) == ["abc"]


def test_shorten_marks_the_cut() -> None:
    assert shorten("abcdef", 6) == "abcdef"
    assert shorten("abcdefg", 6) == "abcde…"
