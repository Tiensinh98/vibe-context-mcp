# Search

`SearchService` (`app/services/search.py`) returns the best sections for a question, one excerpt per section.
Postgres stays the source of truth: Qdrant can be deleted and rebuilt at any time.

## What a branch can find

- Search follows the same branch rules as reading ([memory model](memory-model.md)). Sections that the branch
  overrides or hides are filtered out before ranking, so they cannot push out better results.
- Every query is filtered by project and branch on the server, in both the dense and the BM25 search.
- Archives (`history`, `lessonsPending`) are searched only when `doc_types` names them. They hold outdated notes.
- A chunk is returned only if its section revision is still current in Postgres. Old text is never shown; a
  document that is still being indexed is listed in `not_indexed_yet`.

## How it ranks

Sections are split into chunks of up to 1000 characters, at inner headings, paragraphs and list items. Each chunk is
embedded together with its heading path. Two searches are combined with reciprocal rank fusion:

- **Dense:** `BAAI/bge-small-en-v1.5`, computed in our process. It is an English model, so ask in English.
- **BM25:** computed by Qdrant. It finds exact identifiers such as setting names.

## Indexing

Each write queues one job per document in Postgres, in the same transaction. A loop inside the server
processes them (or `python -m app.worker`, see [setup](setup.md)):

- Only new or changed chunks are embedded again.
- A worker owns a job for 10 minutes. If it dies, the job is retried after that time.
- When indexing fails, the job is retried after 10 seconds, then with growing pauses of up to 5 minutes, without a
  limit. The error is kept in `index_jobs.last_error`. New writes to that document wait for the next retry.
- Each embedding model has its own collection. After changing `EMBEDDING_MODEL`, run
  `python -m app.cli reindex`.
- If Qdrant is unreachable when the server starts, reading and writing work, and indexing starts once it is back.
- On shutdown the current document gets 20 seconds to finish. Otherwise it is indexed again when its lease ends.
