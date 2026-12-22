"""Parent links between the branches of one project."""

import difflib
from collections.abc import Sequence

from app.core.errors import BranchNotFoundError, ProjectNotFoundError
from app.db.uow import UnitOfWork
from app.models import Branch, Project, Scope


class BranchTree:
    """The branches of one project, looked up by name or by inheritance."""

    def __init__(self, project: Project, branches: Sequence[Branch]) -> None:
        """Build the tree.

        Args:
            project: The project the branches belong to.
            branches: All its branches, including the default one.
        """
        self._by_id = {branch.id: branch for branch in branches}
        self._by_name = {branch.name: branch for branch in branches}
        self.default = self._by_name[project.default_branch]

    @property
    def branches(self) -> list[Branch]:
        """All branches, in the order they were loaded."""
        return list(self._by_id.values())

    def find(self, name: str) -> Branch | None:
        """Return the branch, or `None` if it has no memory."""
        return self._by_name.get(name)

    def require(self, name: str) -> Branch:
        """Return the branch.

        Raises:
            BranchNotFoundError: If it has no memory.
        """
        branch = self.find(name)

        if branch is None:
            raise BranchNotFoundError(name, difflib.get_close_matches(name, self._by_name))

        return branch

    def parent_of(self, branch: Branch) -> Branch | None:
        """Return the parent, or `None` for the default branch."""
        return self._by_id[branch.parent_id] if branch.parent_id else None

    def ancestry(self, branch: Branch) -> list[Branch]:
        """Return the branch and all its parents, nearest first."""
        chain = [branch]

        while (parent := self.parent_of(chain[-1])) is not None:
            chain.append(parent)

        return chain

    def lookup_chain(self, branch: Branch | None, scope: Scope) -> list[Branch]:
        """Return the branches to read from, nearest first.

        Archived parents are skipped: their content was merged or abandoned.

        Args:
            branch: The current branch, or `None` if it has no memory yet.
            scope: How the document behaves across branches.
        """
        if branch is None or scope.is_shared:
            return [self.default]

        return [
            item for item in self.ancestry(branch) if item is branch or item.archived_at is None
        ]


async def load_branch_tree(uow: UnitOfWork, project_id: str, *, lock: bool = False) -> BranchTree:
    """Load the branches of a project.

    Args:
        uow: The active unit of work.
        project_id: The project to load.
        lock: Lock the project row, so that parent links cannot change in parallel.

    Raises:
        ProjectNotFoundError: If the project is not registered.
    """
    project = await (
        uow.projects.get_for_update(project_id) if lock else uow.projects.get(project_id)
    )

    if project is None:
        raise ProjectNotFoundError(project_id)

    return BranchTree(project, await uow.branches.list_for_project(project_id))
