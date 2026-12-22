"""Branch-aware reads and writes of project memory."""

import uuid
from collections.abc import Callable, Mapping, Sequence

from app.core.constants import HISTORY_DEFAULT_LIMIT, HISTORY_MAX_LIMIT
from app.core.errors import (
    BranchArchivedError,
    InvalidInputError,
    RevisionConflictError,
    RevisionNotFoundError,
    SectionNotFoundError,
)
from app.db.repositories.documents import StoredDocument
from app.db.uow import UnitOfWork, UnitOfWorkFactory
from app.models import Branch, DocType, Document, DocumentSection, Scope
from app.schemas.memory import (
    DocumentRead,
    MemoryTarget,
    RevisionRead,
    SectionDifference,
    SectionRead,
    WriteResult,
    WriteTarget,
)
from app.services.branch_tree import BranchTree, load_branch_tree
from app.services.overlay import diff_layer, merge_layers
from app.utils.markdown import put_section, split_sections

type _Edit = Callable[[dict[str, str]], dict[str, str]]


class MemoryService:
    """Use cases on memory documents. Each method is one transaction.

    `author` must come from the caller's verified identity, never from request data.
    """

    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        """Create the service.

        Args:
            uow_factory: From `app.db.uow.unit_of_work_factory`.
        """
        self._uow_factory = uow_factory

    async def read_document(self, target: MemoryTarget, doc_type: DocType) -> DocumentRead:
        """Return a document as seen from a branch.

        An unknown branch sees the default branch's content, with `branch_known=False`.
        """
        return (await self.read_documents(target, [doc_type]))[0]

    async def read_documents(
        self, target: MemoryTarget, doc_types: Sequence[DocType]
    ) -> list[DocumentRead]:
        """Return several documents as seen from a branch, in the requested order."""
        async with self._uow_factory() as uow:
            tree = await load_branch_tree(uow, target.project_id)

            return [await _read(uow, tree, target, doc_type) for doc_type in doc_types]

    async def compare_branches(
        self, project_id: str, *, source: str, target: str
    ) -> list[SectionDifference]:
        """List what `source` stores itself that differs on `target`, as input for a merge.

        Shared documents are not listed: both branches already use the same version.
        """
        differences: list[SectionDifference] = []

        async with self._uow_factory() as uow:
            tree = await load_branch_tree(uow, project_id)
            source_branch, target_branch = tree.require(source), tree.require(target)

            for doc_type in DocType:
                if not doc_type.scope.is_shared:
                    differences += await _compare_document(
                        uow, tree, source_branch, target_branch, doc_type
                    )

        return differences

    async def list_revisions(
        self, target: MemoryTarget, doc_type: DocType, *, limit: int = HISTORY_DEFAULT_LIMIT
    ) -> list[RevisionRead]:
        """Return the history of the version this branch stores, newest first."""
        async with self._uow_factory() as uow:
            tree = await load_branch_tree(uow, target.project_id)
            owner = tree.default if doc_type.scope.is_shared else tree.require(target.branch)
            document = (await uow.documents.load_for_branches([owner.id], doc_type)).get(owner.id)

            if document is None:
                return []

            revisions = await uow.revisions.list_recent(
                document.row.id, limit=min(limit, HISTORY_MAX_LIMIT)
            )

            return [RevisionRead.model_validate(revision) for revision in revisions]

    async def replace_document(
        self, target: WriteTarget, doc_type: DocType, markdown: str, *, author: str
    ) -> WriteResult:
        """Replace the whole document. On an overlay only the changed sections are stored.

        Raises:
            InvalidInputError: If the content is empty or cannot be stored.
            RevisionConflictError: If the document changed since it was read.
        """
        sections = split_sections(markdown)

        if not sections:
            raise InvalidInputError("Content is empty.")

        return await self._edit(target, doc_type, lambda _: sections, author=author)

    async def update_section(
        self, target: WriteTarget, doc_type: DocType, section: str, content: str, *, author: str
    ) -> WriteResult:
        """Replace one section, or add it at the end if it is new. A new heading renames it.

        Raises:
            InvalidInputError: If the content is not exactly one section.
            RevisionConflictError: If the document changed since it was read.
        """
        if not section.strip() or not content.strip():
            raise InvalidInputError("Section and content must not be empty.")

        return await self._edit(
            target, doc_type, lambda current: put_section(current, section, content), author=author
        )

    async def delete_section(
        self, target: WriteTarget, doc_type: DocType, section: str, *, author: str
    ) -> WriteResult:
        """Remove one section. On an overlay it is hidden for this branch only.

        Raises:
            SectionNotFoundError: If the branch does not see this section.
            RevisionConflictError: If the document changed since it was read.
        """

        def remove(current: dict[str, str]) -> dict[str, str]:
            if section not in current:
                raise SectionNotFoundError(section, list(current))

            return {key: text for key, text in current.items() if key != section}

        return await self._edit(target, doc_type, remove, author=author)

    async def restore_revision(
        self, target: WriteTarget, doc_type: DocType, revision: int, *, author: str
    ) -> WriteResult:
        """Store an older revision again as a new one.

        Raises:
            RevisionNotFoundError: If the revision does not exist.
            RevisionConflictError: If the document changed since it was read.
        """
        async with self._uow_factory() as uow:
            _, owner, document = await _open_for_write(uow, target, doc_type, author=author)
            snapshot = await uow.revisions.get((document.id, revision))

            if snapshot is None:
                raise RevisionNotFoundError(revision)

            layer = {str(item["key"]): item["text"] for item in snapshot.sections}
            own = (await uow.documents.load_for_branches([owner.id], doc_type)).get(owner.id)
            changed = await _save(uow, target, document, own, layer, author=author)
            await uow.commit()

            return _write_result(target, owner, document, changed=changed)

    async def _edit(
        self, target: WriteTarget, doc_type: DocType, edit: _Edit, *, author: str
    ) -> WriteResult:
        """Apply an edit to what the branch sees, then store what differs from its parents."""
        async with self._uow_factory() as uow:
            tree, owner, document = await _open_for_write(uow, target, doc_type, author=author)
            scope = doc_type.scope
            chain = tree.lookup_chain(owner, scope)
            documents = await uow.documents.load_for_branches([item.id for item in chain], doc_type)
            current = _texts(_visible_sections(chain, documents, scope))
            wanted = edit(current)
            layer: Mapping[str, str | None] = wanted

            if scope is Scope.OVERLAY and owner is not tree.default:
                inherited = _texts(_visible_sections(chain[1:], documents, scope))
                layer = diff_layer(inherited, wanted)

            changed = await _save(
                uow, target, document, documents.get(owner.id), layer, author=author
            )
            await uow.commit()

            return _write_result(
                target,
                owner,
                document,
                changed=changed,
                added=[key for key in wanted if key not in current],
                removed=[key for key in current if key not in wanted],
            )


async def _read(
    uow: UnitOfWork, tree: BranchTree, target: MemoryTarget, doc_type: DocType
) -> DocumentRead:
    branch = tree.find(target.branch)
    chain = tree.lookup_chain(branch, doc_type.scope)
    documents = await uow.documents.load_for_branches([item.id for item in chain], doc_type)
    owner = tree.default if doc_type.scope.is_shared else branch
    own = documents.get(owner.id) if owner else None
    nearest = next((documents[item.id] for item in chain if item.id in documents), None)

    return DocumentRead(
        project_id=target.project_id,
        branch=target.branch,
        branch_known=branch is not None,
        doc_type=doc_type,
        revision=own.row.revision if own else 0,
        commit=nearest.row.commit if nearest else None,
        sections=list(_visible_sections(chain, documents, doc_type.scope).values()),
    )


async def _open_for_write(
    uow: UnitOfWork, target: WriteTarget, doc_type: DocType, *, author: str
) -> tuple[BranchTree, Branch, Document]:
    """Find the branch that owns the document, lock the document and check the revision."""
    tree = await load_branch_tree(uow, target.project_id)

    if doc_type.scope.is_shared:
        owner = tree.default
    else:
        if target.create_branch and tree.find(target.branch) is None:
            parent = tree.require(target.parent) if target.parent else tree.default
            await uow.branches.add_if_missing(
                project_id=target.project_id,
                name=target.branch,
                parent_id=parent.id,
                created_by=author,
            )
            tree = await load_branch_tree(uow, target.project_id)

        owner = tree.require(target.branch)

        if owner.archived_at is not None:
            raise BranchArchivedError(owner.name)

    document = await uow.documents.lock(owner.id, doc_type, author=author)

    if document.revision != target.expected_revision:
        raise RevisionConflictError(expected=target.expected_revision, current=document.revision)

    return tree, owner, document


async def _save(
    uow: UnitOfWork,
    target: WriteTarget,
    document: Document,
    own: StoredDocument | None,
    layer: Mapping[str, str | None],
    *,
    author: str,
) -> bool:
    """Store the layer as a new revision, unless the branch already stores exactly this."""
    stored = {section.key: section.text for section in own.sections} if own else {}

    # Compared as lists, because the order of sections matters too.
    if list(stored.items()) != list(layer.items()):
        await uow.documents.save_revision(document, layer, author=author, commit=target.commit)
        await uow.index_jobs.enqueue(document.id, document.revision)
        return True

    if target.commit is not None:
        # The content was confirmed at a newer commit, so it is no longer stale.
        document.commit = target.commit

    return False


async def _compare_document(
    uow: UnitOfWork, tree: BranchTree, source: Branch, target: Branch, doc_type: DocType
) -> list[SectionDifference]:
    scope = doc_type.scope
    chain = tree.lookup_chain(target, scope)
    branch_ids = {source.id, *(branch.id for branch in chain)}
    documents = await uow.documents.load_for_branches(list(branch_ids), doc_type)
    own = documents.get(source.id)

    if own is None:
        return []

    source_texts = {section.key: section.text for section in own.sections}
    target_texts = _texts(_visible_sections(chain, documents, scope))
    target_own = documents.get(target.id)
    keys = list(source_texts)

    # A full document also differs by the sections it lacks; an overlay marks those itself.
    if scope is not Scope.OVERLAY:
        keys += [key for key in target_texts if key not in source_texts]

    return [
        SectionDifference(
            doc_type=doc_type,
            key=key,
            source_text=source_texts.get(key),
            target_text=target_texts.get(key),
            target_revision=target_own.row.revision if target_own else 0,
        )
        for key in keys
        if source_texts.get(key) != target_texts.get(key)
    ]


def _visible_sections(
    chain: Sequence[Branch], documents: Mapping[uuid.UUID, StoredDocument], scope: Scope
) -> dict[str, SectionRead]:
    """Combine the documents of a lookup chain (nearest first) into what the branch sees."""
    layers = [
        {section.key: _section_read(section, branch) for section in stored.sections}
        for branch in chain
        if (stored := documents.get(branch.id))
    ]

    if scope is not Scope.OVERLAY:
        layers = layers[:1]

    return merge_layers(layers[::-1])


def _section_read(section: DocumentSection, branch: Branch) -> SectionRead | None:
    """Convert a row, or return `None` when it hides the inherited section."""
    if section.text is None:
        return None

    return SectionRead(
        key=section.key,
        text=section.text,
        source_branch=branch.name,
        author=section.author,
        commit=section.commit,
        updated_at=section.updated_at,
    )


def _texts(sections: Mapping[str, SectionRead]) -> dict[str, str]:
    return {key: section.text for key, section in sections.items()}


def _write_result(
    target: WriteTarget,
    owner: Branch,
    document: Document,
    *,
    changed: bool,
    added: Sequence[str] = (),
    removed: Sequence[str] = (),
) -> WriteResult:
    return WriteResult(
        project_id=target.project_id,
        branch=target.branch,
        stored_on=owner.name,
        doc_type=DocType(document.doc_type),
        revision=document.revision,
        changed=changed,
        added_sections=list(added),
        removed_sections=list(removed),
    )
