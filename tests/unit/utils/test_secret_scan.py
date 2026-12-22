import pytest

from app.utils.secret_scan import find_secret_kinds


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("-----BEGIN RSA PRIVATE KEY-----", "private key"),
        ("id AKIA" + "A1" * 8, "AWS access key"),
        ("ghp_" + "a" * 36, "GitHub token"),
        ("sk-ant-api03-" + "a" * 30, "Anthropic or OpenAI key"),
        ("AccountKey=" + "a" * 60, "Azure storage key"),
        ("vck_" + "a" * 43, "vibe-context API key"),
        ("postgresql+asyncpg://user:hunter22@db/x", "password in a URL"),
    ],
)
def test_secrets_are_recognized(text: str, kind: str) -> None:
    assert find_secret_kinds(f"before {text} after") == [kind]


@pytest.mark.parametrize(
    "text",
    ["Set `AICORE_CLIENT_SECRET` in .env", "https://host:8080/a@b", "redis://<user>:<pass>@host"],
)
def test_normal_notes_are_not_flagged(text: str) -> None:
    assert find_secret_kinds(text) == []
