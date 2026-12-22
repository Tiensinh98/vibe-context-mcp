from app.models.enums import DocType
from app.transfer.git import Snapshot
from app.transfer.plan import Change, compare_sections, plan_branch, plan_default_branch


def snapshot(**documents: str) -> Snapshot:
    return Snapshot("c" * 40, {DocType(name): text for name, text in documents.items()})


def test_only_changes_since_the_split_count() -> None:
    base = {"Same": "1", "Stale": "old", "Edited": "1", "Both": "1", "Gone": "1", "Merged": "1"}
    default = {"Same": "1", "Stale": "new", "Edited": "1", "Both": "2", "Gone": "1", "Merged": "9"}
    own = {"Same": "1", "Stale": "old", "Edited": "x", "Both": "x", "Merged": "9", "New": "x"}

    changes = {change.key: change.kind for change in compare_sections(own, base, default)}

    assert changes == {
        "Edited": Change.EDITED,
        "Both": Change.BOTH,
        "New": Change.ADDED,
        "Gone": Change.REMOVED,
    }


def test_section_dropped_by_the_default_branch_is_not_a_branch_change() -> None:
    assert compare_sections({"A": "1"}, {"A": "1"}, {}) == []


def test_each_scope_is_treated_differently() -> None:
    base = snapshot(activeContext="## A\n\n1", techContext="## A\n\n1\n\n## B\n\n1", lessons="## L")
    own = snapshot(
        activeContext="## A\n\n2", techContext="## A\n\n2\n\n## B\n\n1", lessons="## L\n\n## M"
    )

    plan = plan_branch("x", own, base, base)

    assert [(item.doc_type, item.text) for item in plan.documents] == [
        (DocType.ACTIVE_CONTEXT, "## A\n\n2"),
        (DocType.TECH_CONTEXT, None),
    ]
    assert [change.key for change in plan.documents[1].changes] == ["A"]
    assert [change.key for change in plan.needs_review[DocType.LESSONS]] == ["M"]


def test_unrelated_history_compares_with_the_default_branch() -> None:
    plan = plan_branch("x", snapshot(progress="## A\n\n1"), None, snapshot(progress="## A\n\n1"))

    assert plan.documents == []


def test_empty_files_are_not_imported() -> None:
    assert plan_default_branch("dev", snapshot(progress=" \n")).documents == []
