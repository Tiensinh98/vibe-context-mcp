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
