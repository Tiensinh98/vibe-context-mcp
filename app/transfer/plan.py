"""Decide what to import, by comparing a branch with the default branch and their common commit.

A branch also carries old copies of files it never touched. Only what changed on the branch since
it was created is its own; the rest would hide newer content of the default branch.
"""

from dataclasses import dataclass, field
from enum import StrEnum

from app.models.enums import DocType, Scope
from app.transfer.git import Snapshot
from app.utils.markdown import split_sections


class Change(StrEnum):
    """How a section of a branch relates to the default branch."""

    ADDED = "added on the branch"
    EDITED = "edited on the branch"
    REMOVED = "removed on the branch"
    BOTH = "changed on both branches"


@dataclass(frozen=True, slots=True)
class SectionChange:
    """A section that a branch changed. `None` means the section does not exist there."""

    key: str
    kind: Change
    branch_text: str | None
    default_text: str | None


@dataclass(frozen=True, slots=True)
class DocumentImport:
    """One document to write: a full text, or changes to what the branch inherits."""

    doc_type: DocType
    text: str | None = None
    changes: tuple[SectionChange, ...] = ()


@dataclass(slots=True)
class BranchPlan:
    """What to do for one branch."""

    branch: str
    commit: str
    documents: list[DocumentImport] = field(default_factory=list)
    needs_review: dict[DocType, list[SectionChange]] = field(default_factory=dict)
    """Changes to shared documents. They are never imported automatically."""


def plan_default_branch(branch: str, snapshot: Snapshot) -> BranchPlan:
    """Import every document of the default branch as it is."""
    return BranchPlan(
        branch,
        snapshot.commit,
        [
            DocumentImport(doc_type, text=text)
            for doc_type, text in snapshot.documents.items()
            if text.strip()
        ],
    )


def plan_branch(branch: str, own: Snapshot, base: Snapshot | None, default: Snapshot) -> BranchPlan:
    """Import only what the branch changed.

    Args:
        branch: Its name.
        own: Its files.
        base: The files at the commit where it split from the default branch.
        default: The files of the default branch now.
    """
    plan = BranchPlan(branch, own.commit)

    for doc_type, text in own.documents.items():
        changes = compare_sections(
            split_sections(text),
            split_sections(base.documents.get(doc_type, "")) if base else {},
            split_sections(default.documents.get(doc_type, "")),
        )

        if not changes:
            continue

        if doc_type.scope is Scope.BRANCH:
            plan.documents.append(DocumentImport(doc_type, text=text))
        elif doc_type.scope is Scope.OVERLAY:
            plan.documents.append(DocumentImport(doc_type, changes=tuple(changes)))
        else:
            plan.needs_review[doc_type] = changes

    return plan


def compare_sections(
    own: dict[str, str], base: dict[str, str], default: dict[str, str]
) -> list[SectionChange]:
    """List the sections that changed since `base` and still differ from `default`."""
    changes: list[SectionChange] = []

    for key in dict.fromkeys([*own, *base]):
        before, mine, theirs = base.get(key), own.get(key), default.get(key)

        if mine in (before, theirs):
            continue

        if theirs != before:
            kind = Change.BOTH
        elif before is None:
            kind = Change.ADDED
        else:
            kind = Change.REMOVED if mine is None else Change.EDITED

        changes.append(SectionChange(key, kind, mine, theirs))

    return changes
