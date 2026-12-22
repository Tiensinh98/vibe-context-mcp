"""REST routes for whole documents, used by `python -m app.transfer`.

Agents use the MCP tools instead, which keep responses small.
"""

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import ContainerDep, PrincipalDep
from app.models import DocType
from app.schemas.memory import DocumentRead, DocumentWrite, MemoryTarget, WriteResult
from app.services.api_keys import require_read, require_write

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])


@router.get("")
async def read_documents(
    target: Annotated[MemoryTarget, Query()], container: ContainerDep, principal: PrincipalDep
) -> list[DocumentRead]:
    """Return every document as the branch sees it, including empty ones."""
    require_read(principal, target.project_id)

    return await container.memory.read_documents(target, list(DocType))


@router.put("/{doc_type}")
async def replace_document(
    doc_type: DocType, payload: DocumentWrite, container: ContainerDep, principal: PrincipalDep
) -> WriteResult:
    """Replace one document. The author is the owner of the API key."""
    require_write(principal, payload.project_id)

    return await container.memory.replace_document(
        payload, doc_type, payload.content, author=principal.owner
    )
