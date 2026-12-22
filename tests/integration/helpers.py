"""Short builders for service calls."""

from app.models import DocType
from app.schemas.memory import MemoryTarget, WriteTarget
from app.services.memory import MemoryService

CONTEXT = DocType.ACTIVE_CONTEXT
PATTERNS = DocType.SYSTEM_PATTERNS
LESSONS = DocType.LESSONS


def on(
    branch: str,
    revision: int = 0,
    *,
    project: str = "mgl-be",
    commit: str | None = None,
    create: bool = True,
    parent: str | None = None,
) -> WriteTarget:
    return WriteTarget(
        project_id=project,
        branch=branch,
        expected_revision=revision,
        commit=commit,
        create_branch=create,
        parent=parent,
    )


def at(branch: str, project: str = "mgl-be") -> MemoryTarget:
    return MemoryTarget(project_id=project, branch=branch)


async def text(memory: MemoryService, branch: str, doc: DocType, project: str = "mgl-be") -> str:
    return (await memory.read_document(at(branch, project), doc)).text
