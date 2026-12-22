"""Application-wide constants."""

NAME_MAX_LENGTH = 255
COMMIT_MAX_LENGTH = 40
KEY_HASH_LENGTH = 64
KEY_PREFIX_LENGTH = 16

HEADING_MAX_LENGTH = 500
"""Keeps section keys within the size limit of a Postgres index entry."""

HISTORY_DEFAULT_LIMIT = 20
HISTORY_MAX_LIMIT = 200

CHUNK_MAX_CHARS = 1000
"""Keeps a chunk within the 512-token input limit of the embedding model."""

SEARCH_DEFAULT_LIMIT = 5
SEARCH_MAX_LIMIT = 20
SEARCH_CHUNKS_PER_RESULT = 6
"""Chunks fetched per requested result, because several chunks can belong to one section."""

INDEX_BATCH_SIZE = 32
INDEX_LEASE_SECONDS = 600
"""How long a worker owns a job. If the worker dies, the job is retried after this time."""

INDEX_TIMEOUT_SECONDS = 540
"""Must stay below the lease, so that two workers never index the same document."""

INDEX_RETRY_BASE_SECONDS = 5
INDEX_RETRY_MAX_SECONDS = 300
INDEX_ERROR_MAX_CHARS = 500
INDEX_FAILURE_PAUSE_SECONDS = 30
"""Pause of the indexing loop while Postgres or Qdrant cannot be reached."""

INDEX_SHUTDOWN_SECONDS = 20
"""Time the server gives the indexer to finish. Azure Container Apps stops a replica after 30 s."""

KEY_DEFAULT_EXPIRY_DAYS = 90
KEY_MAX_EXPIRY_DAYS = 365
KEY_EXPIRY_WARNING_DAYS = 7
KEY_LAST_USED_SECONDS = 300
"""`last_used_at` is updated at most this often, so that reads do not write on every request."""

CONTEXT_MAX_CHARS = 20_000
"""Size limit of the documents in `get_context`, about 5,000 tokens."""

PAGE_MAX_CHARS = 32_000
"""Size limit of one page of a tool response, about 8,000 tokens."""

CONTENT_MAX_CHARS = 1_000_000
SECTION_LIST_MAX = 20
SECTION_TITLE_MAX_CHARS = 90
