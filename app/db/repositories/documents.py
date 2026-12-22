"""Queries on memory documents and their history."""

import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories.base import SqlAlchemyRepository
from app.models import Branch, DocType, Document, DocumentSection, Revision


@dataclass(frozen=True, slots=True)
class StoredDocument:
    """A document row with its section rows, in document order."""

    row: Document
    sections: tuple[DocumentSection, ...]


@dataclass(frozen=True, slots=True)
class SectionRef:
    """Identifies a stored section and its version. A hidden one has no text."""

    branch_id: uuid.UUID
    doc_type: DocType
    key: str
    revision: int
    hidden: bool


class DocumentRepository(SqlAlchemyRepository[Document]):
    """Documents as stored by each branch."""

    def __init__(self, session: AsyncSession) -> None:
        """Bind to the unit of work's session."""
        super().__init__(session, Document)

    async def load_for_branches(
        self, branch_ids: Sequence[uuid.UUID], doc_type: DocType
    ) -> dict[uuid.UUID, StoredDocument]:
        """Load one document type for several branches.

        This is a single statement, so the result is one consistent snapshot.

        Args:
            branch_ids: The branches to load.
            doc_type: The document type.

        Returns:
            Documents by branch ID. Branches that never wrote the document are missing.
        """
        query = (
            select(Document, DocumentSection)
            .outerjoin(DocumentSection, DocumentSection.document_id == Document.id)
            .where(
                Document.branch_id.in_(branch_ids),
                Document.doc_type == doc_type,
                Document.revision > 0,
            )
            .order_by(DocumentSection.position)
        )
        rows: dict[uuid.UUID, Document] = {}
        sections: defaultdict[uuid.UUID, list[DocumentSection]] = defaultdict(list)

        for document, section in await self._session.execute(query):
            rows[document.branch_id] = document

            # The outer join yields no section for an empty document.
            if section is not None:
                sections[document.branch_id].append(section)

        return {
            branch_id: StoredDocument(row=row, sections=tuple(sections[branch_id]))
            for branch_id, row in rows.items()
        }

    async def get_with_sections(
        self, document_id: uuid.UUID
    ) -> tuple[StoredDocument, Branch] | None:
        """Load one document with its sections and the branch that stores it."""
        query = (
            select(Document, Branch, DocumentSection)
            .join(Branch, Branch.id == Document.branch_id)
            .outerjoin(DocumentSection, DocumentSection.document_id == Document.id)
            .where(Document.id == document_id)
            .order_by(DocumentSection.position)
        )
        rows = (await self._session.execute(query)).all()

        if not rows:
            return None

        document, branch, _ = rows[0]
        sections = tuple(section for _, _, section in rows if section is not None)

        return StoredDocument(row=document, sections=sections), branch

    async def list_section_refs(self, branch_ids: Sequence[uuid.UUID]) -> Sequence[SectionRef]:
        """List all sections that several branches store, without their text."""
        query = (
            select(
                Document.branch_id,
                Document.doc_type,
                DocumentSection.key,
                DocumentSection.revision,
                DocumentSection.text.is_(None),
            )
            .join(DocumentSection, DocumentSection.document_id == Document.id)
            .where(Document.branch_id.in_(branch_ids))
        )

        return [
            SectionRef(branch_id, DocType(doc_type), key, revision, hidden)
            for branch_id, doc_type, key, revision, hidden in await self._session.execute(query)
        ]

    async def lock(self, branch_id: uuid.UUID, doc_type: DocType, *, author: str) -> Document:
        """Lock a document row for writing, creating it at revision 0 if needed.

        The insert makes parallel first writes wait for each other as well.
        """
        await self._session.execute(
            insert(Document)
            .values(branch_id=branch_id, doc_type=doc_type, author=author)
            .on_conflict_do_nothing(index_elements=[Document.branch_id, Document.doc_type])
        )
        query = (
            select(Document)
            .where(Document.branch_id == branch_id, Document.doc_type == doc_type)
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        return (await self._session.scalars(query)).one()

    async def save_revision(
        self,
        document: Document,
        layer: Mapping[str, str | None],
        *,
        author: str,
        commit: str | None,
    ) -> None:
        """Store `layer` as the next revision. Unchanged sections keep their author and commit.

        Args:
            document: A row returned by `lock` in this transaction.
            layer: Section texts by key; `None` hides an inherited section.
            author: Who makes the change.
            commit: The git commit the content describes.
        """
        document.revision += 1
        document.author = author
        document.commit = commit
        document.updated_at = func.now()

        rows = await self._session.scalars(
            select(DocumentSection).where(DocumentSection.document_id == document.id)
        )
        existing = {row.key: row for row in rows}

        for position, (key, text) in enumerate(layer.items()):
            row = existing.pop(key, None)

            if row is not None and row.text == text:
                row.position = position
                continue

            if row is None:
                row = DocumentSection(document_id=document.id, key=key)
                self._session.add(row)

            row.position = position
            row.text = text
            row.revision = document.revision
            row.author = author
            row.commit = commit
            row.updated_at = func.now()

        if existing:
            await self._session.execute(
                delete(DocumentSection).where(
                    DocumentSection.document_id == document.id, DocumentSection.key.in_(existing)
                )
            )

        self._session.add(
            Revision(
                document_id=document.id,
                revision=document.revision,
                author=author,
                commit=commit,
                sections=[{"key": key, "text": text} for key, text in layer.items()],
            )
        )


class RevisionRepository(SqlAlchemyRepository[Revision]):
    """Document history. The primary key is `(document_id, revision)`."""

    def __init__(self, session: AsyncSession) -> None:
        """Bind to the unit of work's session."""
        super().__init__(session, Revision)

    async def list_recent(self, document_id: uuid.UUID, *, limit: int) -> Sequence[Revision]:
        """Load the newest revisions first."""
        query = (
            select(Revision)
            .where(Revision.document_id == document_id)
            .order_by(Revision.revision.desc())
            .limit(limit)
        )

        return (await self._session.scalars(query)).all()
