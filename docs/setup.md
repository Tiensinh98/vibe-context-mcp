# Setup

## Run the server locally

```bash
docker compose up -d --wait     # Postgres and Qdrant; ports: POSTGRES_PORT, QDRANT_PORT
cp .env.example .env
uv run alembic upgrade head
uv run uvicorn --factory app.api.main:create_app --port 8000
```

The first start downloads the embedding model. The server also indexes changed documents in the background. To do
that in a separate process, set `INDEX_IN_SERVER=false` and run `uv run python -m app.worker`.

Health checks: `/health/live` (process) and `/health/ready` (Postgres). Set `MCP_ALLOWED_HOSTS` to the public host
name when deploying; requests with any other `Host` header get 421.

## Projects and API keys

```bash
uv run python -m app.cli project add mgl-be --default-branch dev
uv run python -m app.cli key create --owner lan --projects mgl-be:rw,other:r --expires-days 90
uv run python -m app.cli key list
uv run python -m app.cli key rotate <prefix>    # new key, same owner and projects
uv run python -m app.cli key revoke <prefix>    # blocks the key immediately
uv run python -m app.cli reindex                # after changing EMBEDDING_MODEL
```

One key per person: the owner becomes the author of every change. A key is shown only once and expires after 90 days
unless `--expires-days` says otherwise (at most 365).

## Connect Claude Code

Put the key in an environment variable, for example in your shell profile, never in a file that is committed:

```bash
export VIBE_CONTEXT_API_KEY=vck_...
```

`.mcp.json` of the project:

```json
{
  "mcpServers": {
    "vibe-context": {
      "type": "http",
      "url": "http://localhost:8000/mcp",
      "headers": { "X-API-Key": "${VIBE_CONTEXT_API_KEY}" }
    }
  }
}
```

`CLAUDE.md` of the project:

```text
Project memory is in the vibe-context MCP server, project_id `mgl-be`. Call get_context at the start of a session.
Run `git branch --show-current` right before every call to it.
```

## Import and export

`app.transfer` runs where the git clone is and talks to the server over HTTP with your API key
(`VIBE_CONTEXT_API_KEY`). It only reads the clone: no checkout, no fetch.

```bash
# Dry run: what would be imported, what needs a decision, which other branches have own changes
uv run python -m app.transfer import --repo ../MGL-BE --project mgl-be --default-branch dev --report import.md
# Really import, together with one active branch
uv run python -m app.transfer import --repo ../MGL-BE --project mgl-be --default-branch dev \
  --branch feature/x --server http://localhost:8000 --write
# Write what a branch sees as Markdown files
uv run python -m app.transfer export --server http://localhost:8000 --project mgl-be --branch dev --folder out
```

- Run `git fetch` first. Branches of the remote (`--remote`, default `origin`) are preferred over local ones.
- From a branch, only what it changed since it split from the default branch is imported. Merged branches have nothing
  to import. If no common commit exists, everything that differs counts as changed.
- Changes to shared documents (lessons, brief, archives) are listed in the report and never imported from a branch.
- A version that already exists on the server is kept unless you pass `--overwrite`. Importing twice changes nothing.
- The importer becomes the author; the commit of the branch is stored with each document.
- The report marks content that looks like a secret. Reports contain project memory, so do not share them.

## Tools

| Tool | Purpose |
| --- | --- |
| `get_context` | Session start: active context and progress, plus a list of all other sections |
| `search_memory` | Find sections by meaning or exact name |
| `read_memory` | Exact text of a document or section, or its history |
| `update_memory` | Change a section or document, or restore a revision |
| `branch_memory` | List, compare, archive branches and correct their parent |

## Problems

| Symptom | Cause |
| --- | --- |
| Claude Code fails to connect with `Dynamic Client Registration rejected (HTTP 404)` or another authentication error | The key is missing, expired or revoked. The server has no OAuth login; check `key list` |
| `permission_denied` | Wrong `project_id`, or the key has no (write) access to the project |
| `revision_conflict` | Someone changed the document. Read it again, merge, then write |
| `search_unavailable` | Qdrant cannot be reached. Reading and writing still work |
