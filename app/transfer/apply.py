"""Compare a plan with the server and write what is missing."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from app.models.enums import DocType
from app.schemas.memory import DocumentRead, DocumentWrite, MemoryTarget
from app.transfer.client import MemoryClient
from app.transfer.plan import BranchPlan, DocumentImport
from app.utils.markdown import join_sections, split_sections


class Outcome(StrEnum):
    """What happened to one document."""

    WRITTEN = "written"
    WOULD_WRITE = "would be written"
    UNCHANGED = "already up to date"
    KEPT = "kept: the server has another version (use --overwrite to replace it)"


@dataclass(frozen=True, slots=True)
class DocumentOutcome:
    """The outcome for one document of one branch."""

    branch: str
    doc_type: DocType
    outcome: Outcome


async def apply_plans(
    client: MemoryClient,
    project_id: str,
    plans: Sequence[BranchPlan],
    *,
    write: bool,
    overwrite: bool,
) -> list[DocumentOutcome]:
    """Import the plans in order, the default branch first. Running it again changes nothing.

    Args:
        client: Connected to the server.
        project_id: The registered project.
        plans: From `app.transfer.plan`.
        write: Without it, only report what would happen.
        overwrite: Replace versions that differ on the server. They stay in its history.
    """
    outcomes: list[DocumentOutcome] = []

    for plan in plans:
        target = MemoryTarget(project_id=project_id, branch=plan.branch)
        current = await client.read_documents(target)

        for item in plan.documents:
            existing = current[item.doc_type]
            content = _content(item, existing)
            stored = existing.revision > 0

            if content == existing.text:
                outcome = Outcome.UNCHANGED
            elif stored and not overwrite:
                outcome = Outcome.KEPT
            elif not write:
                outcome = Outcome.WOULD_WRITE
            else:
                await client.replace_document(
                    item.doc_type,
                    DocumentWrite(
                        project_id=project_id,
                        branch=plan.branch,
                        expected_revision=existing.revision,
                        commit=plan.commit,
                        create_branch=True,
                        content=content,
                    ),
                )
                outcome = Outcome.WRITTEN

            outcomes.append(DocumentOutcome(plan.branch, item.doc_type, outcome))

    return outcomes


def _content(item: DocumentImport, existing: DocumentRead) -> str:
    """The text to store. Changes are applied to what the branch sees on the server."""
    if item.text is not None:
        return join_sections(split_sections(item.text).values())

    sections = {section.key: section.text for section in existing.sections}

    for change in item.changes:
        if change.branch_text is None:
            sections.pop(change.key, None)
        else:
            sections[change.key] = change.branch_text

    return join_sections(sections.values())
