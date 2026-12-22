# Memory model

Postgres is the source of truth. `MemoryService` (`app/services/memory.py`) reads and writes documents;
`ProjectService` (`app/services/projects.py`) manages projects and branches.

## Documents and branches

| Scope | Documents | Reading from a branch | Writing from a branch |
| --- | --- | --- | --- |
| Branch | `activeContext`, `progress` | Own version, else the nearest parent's | Stores a full version for this branch |
| Overlay | `systemPatterns`, `techContext` | Default branch, plus the changes of each parent and of the branch | Stores only the sections that differ |
| Project | `projectbrief`, `productContext`, `lessons`, `lessonsMeta`, `lessonsDetailed` | Same everywhere | Changes the shared version |
| Archive | `history`, `lessonsPending` | Same everywhere; meant for search | Changes the shared version |

- An unknown branch can be read: it shows the default branch's content with `branch_known=False`.
- The first write to an unknown branch needs `create_branch=True`. Its parent is the default branch unless given.
- Archived branches are read-only. Branches that inherit from them skip them, so merge their content first.

## Sections

- A document is split at its `##` headings; headings inside code fences are ignored.
- The heading text is the section key. Text above the first heading is `(intro)`. Repeated headings get ` #2`, ` #3`.
- Blank lines between sections and Windows line endings are normalized. All other text is kept as written.
- On an overlay, a deleted section is hidden for that branch only. Reordering sections has no effect there.

## Revisions

- Every read returns a `revision`; every write must send it back as `expected_revision`. Use 0 when the branch has
  no version of its own.
- If someone else wrote in between, the write fails with `RevisionConflictError` and changes nothing.
- Writing identical content creates no revision, but updates the commit the document was confirmed at.
- Each revision keeps a snapshot and can be restored as a new revision.
- Each change queues one index job per document, for [search](search.md).

## Merging

`compare_branches(source, target)` lists the sections that differ. The agent writes the merged text to the target
with normal updates, then archives the source branch.
