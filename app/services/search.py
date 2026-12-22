"""Search the memory a branch sees."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field

from app.core.constants import SEARCH_CHUNKS_PER_RESULT
from app.db.repositories.documents import SectionRef
from app.db.uow import UnitOfWorkFactory
from app.models import Branch, DocType, Scope
from app.schemas.search import ChunkPayload, SearchHit, SearchRequest, SearchResult, SearchSource
from app.services.branch_tree import BranchTree, load_branch_tree
from app.services.ports import SearchIndex, TextEmbedder

type _SectionId = tuple[str, DocType, str]


@dataclass(slots=True)
class _Visible:
    """What a branch sees: where to search, and the current revision of each section."""

    sources: list[SearchSource] = field(default_factory=list)
    revisions: dict[_SectionId, int] = field(default_factory=dict)
    documents: set[tuple[uuid.UUID, DocType]] = field(default_factory=set)


class SearchService:
    """Finds relevant sections without loading whole documents."""

    def __init__(
        self, uow_factory: UnitOfWorkFactory, embedder: TextEmbedder, index: SearchIndex
    ) -> None:
        """Create the service.

        Args:
            uow_factory: From `app.db.uow.unit_of_work_factory`.
            embedder: The embedder the index was built with.
            index: The search index.
        """
        self._uow_factory = uow_factory
        self._embedder = embedder
        self._index = index

    async def search(self, request: SearchRequest) -> SearchResult:
        """Return the best sections for a query, one hit per section.

        Raises:
            ProjectNotFoundError: If the project is not registered.
            SearchUnavailableError: If the index cannot be reached.
        """
        # Superseded notes push current answers out of the results, so they must be asked for.
        doc_types = request.doc_types or [item for item in DocType if not item.scope.is_archive]

        async with self._uow_factory() as uow:
            tree = await load_branch_tree(uow, request.project_id)
            branch = tree.find(request.branch)
            branch_ids = [item.id for item in tree.lookup_chain(branch, Scope.OVERLAY)]
            # Shared documents live on the default branch, which ends every lookup chain.
            refs = await uow.documents.list_section_refs(branch_ids)
            pending = await uow.index_jobs.list_pending(branch_ids)

        visible = _find_visible(tree, branch, refs, doc_types)
        chunks: list[ChunkPayload] = []

        if visible.sources:
            chunks = await self._index.search(
                request.project_id,
                visible.sources,
                text=request.query,
                vector=await self._embedder.embed_query(request.query),
                limit=request.limit * SEARCH_CHUNKS_PER_RESULT,
            )

        return SearchResult(
            project_id=request.project_id,
            branch=request.branch,
            branch_known=branch is not None,
            hits=_best_per_section(chunks, visible.revisions)[: request.limit],
            not_indexed_yet=sorted({doc_type for _, doc_type in pending & visible.documents}),
        )


def _find_visible(
    tree: BranchTree,
    branch: Branch | None,
    refs: Sequence[SectionRef],
    doc_types: Sequence[DocType],
) -> _Visible:
    """Apply the same branch rules as reading a document, without loading any text."""
    stored: dict[tuple[uuid.UUID, DocType], list[SectionRef]] = {}

    for ref in refs:
        stored.setdefault((ref.branch_id, ref.doc_type), []).append(ref)

    visible = _Visible()

    for doc_type in dict.fromkeys(doc_types):
        layers = [
            (item, sections)
            for item in tree.lookup_chain(branch, doc_type.scope)
            if (sections := stored.get((item.id, doc_type)))
        ]

        if doc_type.scope is not Scope.OVERLAY:
            layers = layers[:1]

        overridden: set[str] = set()

        for item, sections in layers:
            visible.sources.append(
                SearchSource(
                    branch=item.name, doc_type=doc_type, excluded_sections=sorted(overridden)
                )
            )
            visible.documents.add((item.id, doc_type))
            visible.revisions.update(
                {
                    (item.name, doc_type, section.key): section.revision
                    for section in sections
                    if section.key not in overridden and not section.hidden
                }
            )
            overridden.update(section.key for section in sections)

    return visible


def _best_per_section(
    chunks: Sequence[ChunkPayload], revisions: dict[_SectionId, int]
) -> list[SearchHit]:
    """Keep the first chunk of each section. Chunks of an outdated revision are dropped."""
    hits: dict[_SectionId, SearchHit] = {}

    for chunk in chunks:
        section_id = (chunk.branch, chunk.doc_type, chunk.section)

        if section_id in hits or revisions.get(section_id) != chunk.revision:
            continue

        hits[section_id] = SearchHit(
            doc_type=chunk.doc_type,
            section=chunk.section,
            source_branch=chunk.branch,
            commit=chunk.commit,
            updated_at=chunk.updated_at,
            excerpt=chunk.text,
        )

    return list(hits.values())
