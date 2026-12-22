"""Register projects and manage their branches."""

from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError

from app.core.errors import InvalidInputError, ProjectExistsError
from app.db.uow import UnitOfWorkFactory
from app.models import Branch, Project
from app.schemas.projects import BranchRead, ProjectCreate
from app.services.branch_tree import load_branch_tree


class ProjectService:
    """Use cases on projects and branches. Each method is one transaction."""

    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        """Create the service.

        Args:
            uow_factory: From `app.db.uow.unit_of_work_factory`.
        """
        self._uow_factory = uow_factory

    async def register(self, payload: ProjectCreate, *, author: str) -> None:
        """Register a project together with its default branch.

        Raises:
            ProjectExistsError: If the project ID is taken.
        """
        async with self._uow_factory() as uow:
            uow.projects.add(Project(id=payload.project_id, default_branch=payload.default_branch))

            try:
                # The branch refers to the project, so the project must be inserted first.
                await uow.flush()
            except IntegrityError as error:
                raise ProjectExistsError(payload.project_id) from error

            uow.branches.add(
                Branch(
                    project_id=payload.project_id, name=payload.default_branch, created_by=author
                )
            )
            await uow.commit()

    async def list_projects(self) -> list[str]:
        """Return all project IDs."""
        async with self._uow_factory() as uow:
            return [project.id for project in await uow.projects.list_all()]

    async def list_branches(self, project_id: str) -> list[BranchRead]:
        """Return all branches that have memory, including archived ones."""
        async with self._uow_factory() as uow:
            tree = await load_branch_tree(uow, project_id)

            return [
                BranchRead(
                    name=branch.name,
                    parent=parent.name if (parent := tree.parent_of(branch)) else None,
                    archived=branch.archived_at is not None,
                )
                for branch in tree.branches
            ]

    async def set_parent(self, project_id: str, branch: str, parent: str) -> None:
        """Change the branch that `branch` inherits from.

        Raises:
            InvalidInputError: If `branch` is the default branch or the change would form a cycle.
        """
        async with self._uow_factory() as uow:
            tree = await load_branch_tree(uow, project_id, lock=True)
            child, new_parent = tree.require(branch), tree.require(parent)

            if child is tree.default:
                raise InvalidInputError("The default branch cannot have a parent.")

            if child in tree.ancestry(new_parent):
                raise InvalidInputError(f"{parent!r} already inherits from {branch!r}.")

            child.parent_id = new_parent.id
            await uow.commit()

    async def set_archived(self, project_id: str, branch: str, *, archived: bool) -> None:
        """Archive a branch after a merge, or bring it back. Its memory is kept.

        Raises:
            InvalidInputError: If `branch` is the default branch.
        """
        async with self._uow_factory() as uow:
            tree = await load_branch_tree(uow, project_id)
            row = tree.require(branch)

            if row is tree.default:
                raise InvalidInputError("The default branch cannot be archived.")

            row.archived_at = datetime.now(UTC) if archived else None
            await uow.commit()
