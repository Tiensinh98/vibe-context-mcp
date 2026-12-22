"""The import report, as Markdown."""

import difflib
from collections.abc import Sequence
from dataclasses import dataclass

from app.models.enums import DocType
from app.transfer.apply import DocumentOutcome
from app.transfer.plan import BranchPlan, SectionChange
from app.utils.markdown import split_sections
from app.utils.secret_scan import find_secret_kinds


@dataclass(frozen=True, slots=True)
class Candidate:
    """A branch that was not selected but has memory changes of its own."""

    branch: str
    documents: tuple[DocType, ...]


def render_report(
    project_id: str,
    plans: Sequence[BranchPlan],
    outcomes: Sequence[DocumentOutcome],
    candidates: Sequence[Candidate],
    other_files: Sequence[str],
) -> str:
    """Describe what is imported, what needs a decision and what is left out."""
    lines = [f"# Import of {project_id}"]
    states = {(item.branch, item.doc_type): item.outcome for item in outcomes}

    for plan in plans:
        lines += ["", f"## {plan.branch} at {plan.commit[:10]}", ""]

        if not plan.documents and not plan.needs_review:
            lines.append("Nothing of its own: it sees the default branch.")

        for item in plan.documents:
            state = states.get((plan.branch, item.doc_type))
            suffix = f" - {state}" if state else ""

            if item.text is not None:
                size = f"{len(split_sections(item.text))} sections, {len(item.text):,} characters"
                lines.append(f"- {item.doc_type}: {size}{suffix}")
            else:
                lines.append(f"- {item.doc_type}: {len(item.changes)} changed sections{suffix}")
                lines += [f"  - {change.key}: {change.kind}" for change in item.changes]

            texts = [item.text or "", *(change.branch_text or "" for change in item.changes)]

            if kinds := find_secret_kinds("\n".join(texts)):
                lines.append(f"  - **CHECK: may contain a secret ({', '.join(kinds)})**")

    if any(plan.needs_review for plan in plans):
        lines += [
            "",
            "## Needs your decision (not imported)",
            "",
            "These branches changed documents that all branches share. Add what should be kept to "
            "the shared version with `update_memory`. `-` is the default branch, `+` the branch.",
        ]

        for plan in plans:
            for doc_type, changes in plan.needs_review.items():
                for change in changes:
                    lines += [
                        "",
                        f"### {plan.branch}: {doc_type} > {change.key} ({change.kind})",
                        "",
                        "~~~~diff",
                        *_diff(change),
                        "~~~~",
                    ]

    if candidates:
        lines += ["", "## Other branches with memory changes (not selected)", ""]
        lines += [f"- {item.branch}: {', '.join(item.documents)}" for item in candidates]

    if other_files:
        lines += ["", f"Files that are not memory documents: {', '.join(other_files)}"]

    return "\n".join(lines) + "\n"


def _diff(change: SectionChange) -> list[str]:
    before = (change.default_text or "").splitlines()
    after = (change.branch_text or "").splitlines()

    return list(difflib.unified_diff(before, after, lineterm="", n=1))[2:]
