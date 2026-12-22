"""Application errors.

They are transport-agnostic: services raise them and the API layer maps them to responses. Each has
a stable `code`. Messages are returned to the calling agent, so they say what to do next and never
contain secrets.
"""

from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import ClassVar


class AppError(Exception):
    """Base class for every expected error."""

    code: ClassVar[str] = "internal_error"

    def __init__(self, message: str, *, details: Mapping[str, object] | None = None) -> None:
        """Create the error.

        Args:
            message: Description for the caller.
            details: Structured context, safe to show to the caller.
        """
        super().__init__(message)
        self.message = message
        self.details: Mapping[str, object] = MappingProxyType(dict(details or {}))


class InvalidInputError(AppError):
    """Input breaks a rule beyond schema validation."""

    code = "invalid_input"


class NotFoundError(AppError):
    """Something the caller named does not exist."""

    code = "not_found"


class ConflictError(AppError):
    """The request does not fit the current state."""

    code = "conflict"


class AuthenticationError(AppError):
    """The API key is missing, unknown, expired or revoked."""

    code = "unauthenticated"


class PermissionDeniedError(AppError):
    """The API key is valid but does not allow this."""

    code = "permission_denied"


class SearchUnavailableError(AppError):
    """The search index cannot be reached. Reading documents still works."""

    code = "search_unavailable"


class ProjectNotFoundError(NotFoundError):
    """The project is not registered."""

    code = "project_not_found"

    def __init__(self, project_id: str) -> None:
        """Create the error for `project_id`."""
        super().__init__(f"Project {project_id!r} is not registered.")


class ProjectExistsError(ConflictError):
    """The project ID is already taken."""

    code = "project_exists"

    def __init__(self, project_id: str) -> None:
        """Create the error for `project_id`."""
        super().__init__(f"Project {project_id!r} already exists.")


class BranchNotFoundError(NotFoundError):
    """The branch has no memory yet."""

    code = "branch_not_found"

    def __init__(self, branch: str, similar: Sequence[str] = ()) -> None:
        """Create the error.

        Args:
            branch: The unknown branch name.
            similar: Known names close to it, to help with typos.
        """
        hint = f" Similar branches: {', '.join(similar)}." if similar else ""
        super().__init__(
            f"Branch {branch!r} is not known.{hint} Check the name with "
            "`git branch --show-current`. To start memory for a new branch, write with "
            "create_branch=true.",
            details={"similar": list(similar)},
        )


class BranchArchivedError(ConflictError):
    """The branch is archived and read-only."""

    code = "branch_archived"

    def __init__(self, branch: str) -> None:
        """Create the error for `branch`."""
        super().__init__(
            f"Branch {branch!r} is archived and cannot be changed. Unarchive it first."
        )


class SectionNotFoundError(NotFoundError):
    """The section does not exist in the document."""

    code = "section_not_found"

    def __init__(self, section: str, available: Sequence[str]) -> None:
        """Create the error.

        Args:
            section: The unknown section key.
            available: The keys the document has.
        """
        super().__init__(
            f"Section {section!r} not found. Available sections: {', '.join(available) or 'none'}.",
            details={"available": list(available)},
        )


class RevisionNotFoundError(NotFoundError):
    """The requested revision does not exist."""

    code = "revision_not_found"

    def __init__(self, revision: int) -> None:
        """Create the error for `revision`."""
        super().__init__(f"Revision {revision} not found.")


class RevisionConflictError(ConflictError):
    """Someone else changed the document after it was read."""

    code = "revision_conflict"

    def __init__(self, *, expected: int, current: int) -> None:
        """Create the error.

        Args:
            expected: The revision the caller had read.
            current: The revision stored now.
        """
        super().__init__(
            f"The document changed: you read revision {expected}, the current one is {current}. "
            "Read it again, merge your change, then write with the new revision.",
            details={"expected": expected, "current": current},
        )
