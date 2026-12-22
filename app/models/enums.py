"""Memory document types and how each one relates to git branches."""

from enum import StrEnum


class Scope(StrEnum):
    """How a document behaves across branches."""

    BRANCH = "branch"
    """Each branch owns a full version; without one it reads the nearest parent's."""

    OVERLAY = "overlay"
    """A branch stores only the sections that differ from its parents."""

    PROJECT = "project"
    """One version shared by all branches."""

    ARCHIVE = "archive"
    """Shared like PROJECT, but meant for search and not loaded by default."""

    @property
    def is_shared(self) -> bool:
        """Whether the document is stored once, on the default branch."""
        return self in (Scope.PROJECT, Scope.ARCHIVE)

    @property
    def is_archive(self) -> bool:
        """Whether the document holds superseded notes, which may be outdated."""
        return self is Scope.ARCHIVE


class DocType(StrEnum):
    """Known memory documents."""

    ACTIVE_CONTEXT = "activeContext"
    PROGRESS = "progress"
    SYSTEM_PATTERNS = "systemPatterns"
    TECH_CONTEXT = "techContext"
    PROJECT_BRIEF = "projectbrief"
    PRODUCT_CONTEXT = "productContext"
    LESSONS = "lessons"
    LESSONS_META = "lessonsMeta"
    LESSONS_DETAILED = "lessonsDetailed"
    LESSONS_PENDING = "lessonsPending"
    HISTORY = "history"

    @property
    def scope(self) -> Scope:
        """The branch behaviour of this document."""
        return _SCOPES[self]


_SCOPES = {
    DocType.ACTIVE_CONTEXT: Scope.BRANCH,
    DocType.PROGRESS: Scope.BRANCH,
    DocType.SYSTEM_PATTERNS: Scope.OVERLAY,
    DocType.TECH_CONTEXT: Scope.OVERLAY,
    DocType.PROJECT_BRIEF: Scope.PROJECT,
    DocType.PRODUCT_CONTEXT: Scope.PROJECT,
    DocType.LESSONS: Scope.PROJECT,
    DocType.LESSONS_META: Scope.PROJECT,
    DocType.LESSONS_DETAILED: Scope.PROJECT,
    DocType.LESSONS_PENDING: Scope.ARCHIVE,
    DocType.HISTORY: Scope.ARCHIVE,
}
