"""Turn results into compact text for the model. Every response names its project and branch."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from app.core.constants import (
    CONTEXT_MAX_CHARS,
    KEY_EXPIRY_WARNING_DAYS,
    PAGE_MAX_CHARS,
    SECTION_LIST_MAX,
    SECTION_TITLE_MAX_CHARS,
)
from app.core.errors import InvalidInputError
from app.models import DocType
from app.schemas.api_keys import Principal
from app.schemas.memory import (
    DocumentRead,
    MemoryTarget,
    RevisionRead,
    SectionDifference,
    WriteResult,
)
from app.schemas.projects import BranchRead
from app.schemas.search import SearchResult
from app.utils.text import shorten, split_pages

_FULL_DOCUMENTS = (DocType.ACTIVE_CONTEXT, DocType.PROGRESS)


def context(
    documents: Sequence[DocumentRead],
    branches: Sequence[BranchRead],
    principal: Principal,
    head_commit: str | None,
) -> str:
    """Session start: the branch documents in full, everything else as a list of sections."""
    first = documents[0]
    lines = [_header(first.project_id, first.branch)]
    branch = next((item for item in branches if item.name == first.branch), None)

    if branch is None:
        lines.append(
            "This branch has no memory yet; you see what it would inherit from the default "
            "branch. The first write needs create_branch=true and, if it was not created from "
            "the default branch, parent_branch."
        )
    elif branch.archived:
        lines.append("This branch is archived: it can be read but not changed.")
    elif branch.parent:
        lines.append(f"Inherits from: {branch.parent}")

    if principal.expires_at - datetime.now(UTC) < timedelta(days=KEY_EXPIRY_WARNING_DAYS):
        lines.append(
            f"WARNING: the API key of {principal.owner} expires on "
            f"{principal.expires_at:%Y-%m-%d}. Tell the user to ask for a new one."
        )

    full = [item for item in documents if item.doc_type in _FULL_DOCUMENTS]
    remaining = CONTEXT_MAX_CHARS

    for item in full:
        text = item.text
        shown = split_pages(text, remaining)[0] if remaining else ""
        remaining -= len(shown)
        lines += ["", _document_line(item)]

        if note := _staleness(item, head_commit):
            lines.append(note)

        lines += ["", shown.rstrip()]

        if len(shown) < len(text):
            lines.append(
                f"[CUT: {len(text) - len(shown)} more characters. Read them with read_memory. "
                f"Sections: {_section_list(item)}]"
            )

    lines += ["", "# Other documents (search_memory finds details, read_memory reads them)"]
    lines += [
        f"- {_document_line(item, prefix='')}: {_section_list(item)}"
        for item in documents
        if item not in full and item.sections
    ]

    return "\n".join(lines)


def document(item: DocumentRead, section: str | None, page: int) -> str:
    """One document or one of its sections."""
    chosen = [entry for entry in item.sections if section in (None, entry.key)]
    lines = [_header(item.project_id, item.branch), _document_line(item)]

    if section and chosen:
        entry = chosen[0]
        written = f"{entry.updated_at:%Y-%m-%d} by {entry.author}"
        commit = f" at commit {entry.commit[:10]}" if entry.commit else ""
        lines.append(f"Section from branch {entry.source_branch}, written {written}{commit}")

    text = chosen[0].text if section else item.text

    return "\n".join([*lines, "", _page(text, page)])


def history(target: MemoryTarget, doc_type: DocType, revisions: Sequence[RevisionRead]) -> str:
    """The stored revisions of a document, newest first."""
    lines = [_header(target.project_id, target.branch), f"# History of {doc_type}"]
    lines += [
        f"- {item.revision}: {item.created_at:%Y-%m-%d %H:%M} UTC by {item.author}"
        + (f" at commit {item.commit[:10]}" if item.commit else "")
        for item in revisions
    ]

    return "\n".join(lines if revisions else [*lines, "This branch stores no version of its own."])


def search_result(result: SearchResult) -> str:
    """Excerpts, best first."""
    lines = [_header(result.project_id, result.branch)]

    if not result.branch_known:
        lines.append("This branch has no memory yet; results come from the default branch.")

    if result.not_indexed_yet:
        lines.append(
            f"Still being indexed, so recent changes may be missing: "
            f"{', '.join(result.not_indexed_yet)}"
        )

    if not result.hits:
        lines.append("Nothing found.")

    for number, hit in enumerate(result.hits, 1):
        lines += [
            "",
            f"## {number}. {hit.doc_type} > {hit.section}",
            f"(branch {hit.source_branch}, {hit.updated_at:%Y-%m-%d})",
            hit.excerpt,
        ]

    return "\n".join(lines)


def write_result(result: WriteResult, secret_kinds: Sequence[str]) -> str:
    """What a write changed. New and removed sections are named, because they may be mistakes."""
    state = "Saved" if result.changed else "Nothing changed"
    lines = [
        _header(result.project_id, result.branch),
        f"{state}: {result.doc_type} on branch {result.stored_on} is at revision "
        f"{result.revision}.",
    ]

    if result.stored_on != result.branch:
        lines.append("This document is shared: the change is visible on all branches.")

    if result.added_sections:
        lines.append(
            f"NEW sections: {'; '.join(result.added_sections)}. If you meant to change an "
            "existing section, its title was different: delete the new one and try again."
        )

    if result.removed_sections:
        lines.append(f"REMOVED sections: {'; '.join(result.removed_sections)}.")

    if secret_kinds:
        lines.append(
            f"WARNING: the content seems to contain a secret ({', '.join(secret_kinds)}). It is "
            "now stored and in the history. Remove it and tell the user to replace the secret."
        )

    return "\n".join(lines)


def branches(project_id: str, items: Sequence[BranchRead]) -> str:
    """All branches with memory."""
    lines = [f"[project {project_id}]"]

    for item in items:
        parent = f"inherits from {item.parent}" if item.parent else "default branch"
        lines.append(f"- {item.name}: {parent}{', archived' if item.archived else ''}")

    return "\n".join(lines)


def comparison(
    source: str, target: str, differences: Sequence[SectionDifference], page: int
) -> str:
    """Both versions of every section that differs."""
    if not differences:
        return f"{source} stores nothing that differs from {target}. It can be archived."

    parts = [f"{len(differences)} sections of {source} differ from {target}."]

    for item in differences:
        parts += [
            "",
            f"===== {item.doc_type} > {item.key} "
            f"(expected_revision on {target}: {item.target_revision}) =====",
            f"--- {source}",
            "(missing)" if item.source_text is None else item.source_text,
            f"--- {target}",
            "(missing)" if item.target_text is None else item.target_text,
        ]

    return _page("\n".join(parts), page)


def _header(project_id: str, branch: str) -> str:
    return f"[project {project_id}, branch {branch}]"


def _document_line(item: DocumentRead, *, prefix: str = "# ") -> str:
    sources = {section.source_branch for section in item.sections} - {item.branch}
    origin = f", from {', '.join(sorted(sources))}" if sources else ""

    return f"{prefix}{item.doc_type} (revision {item.revision}{origin})"


def _staleness(item: DocumentRead, head_commit: str | None) -> str | None:
    if not head_commit or not item.commit:
        return None

    if head_commit.startswith(item.commit) or item.commit.startswith(head_commit):
        return "Up to date with your HEAD."

    return (
        f"Last confirmed at commit {item.commit[:10]}, not at your HEAD. See what changed since "
        f"then: git log --oneline {item.commit[:10]}..HEAD"
    )


def _section_list(item: DocumentRead) -> str:
    titles = [shorten(section.key, SECTION_TITLE_MAX_CHARS) for section in item.sections]
    more = f"; and {len(titles) - SECTION_LIST_MAX} more" if len(titles) > SECTION_LIST_MAX else ""

    return "; ".join(titles[:SECTION_LIST_MAX]) + more


def _page(text: str, page: int) -> str:
    pages = split_pages(text, PAGE_MAX_CHARS)

    if page > len(pages):
        raise InvalidInputError(f"There are only {len(pages)} pages.")

    if len(pages) == 1:
        return text or "(empty)"

    more = f" Read on with page={page + 1}." if page < len(pages) else ""

    return f"{pages[page - 1].rstrip()}\n[PAGE {page} of {len(pages)}.{more}]"
