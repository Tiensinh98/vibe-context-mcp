# vibe-context-mcp

Shared project memory for coding agents, stored per git branch and served over MCP.

**Status:** the server, import and export work locally (Phases 1 to 4). It is not deployed yet. Plan: `.project/plans/vibe-context-mcp.md`.

## Quick start

Run everything on your machine and use it from another repository. The examples connect a project called `my-app`,
cloned at `~/code/my-app`, whose default branch is `main`. Replace all three with your own.

You need [uv](https://docs.astral.sh/uv/), a running Docker and Claude Code.

### 1. Start the server

In this repository:

```bash
docker compose up -d --wait             # Postgres and Qdrant
cp -n .env.example .env                 # the defaults work locally
uv run alembic upgrade head             # create or update the tables
uv run python -m app.cli project add my-app --default-branch main
uv run python -m app.cli key create --owner <your-name> --projects my-app:rw
```

The key (`vck_...`) is shown **only once**. Add it to your shell profile, for example `~/.zshrc`:

```bash
export VIBE_CONTEXT_API_KEY='vck_...'
```

Then start the server and leave it running. The first start downloads the embedding model.

```bash
uv run uvicorn --factory app.api.main:create_app --port 8000
```

### 2. Import existing memory (optional)

Only if the project already has memory files in `.project/memory-bank/`. Open a **new terminal**, so that it knows the
key, and go to this repository:

```bash
curl localhost:8000/health/ready        # {"status":"ok"}
uv run python -m app.transfer import --repo ~/code/my-app --project my-app --default-branch main \
  --server http://localhost:8000 --write --report /tmp/import.md
```

The clone is only read. Add `--branch <name>` for each branch with memory of its own. Search finds everything once
indexing is done, about 1 to 2 minutes for a large memory bank.

### 3. Connect your project

Create two files in `~/code/my-app`. First `.mcp.json`; the key stays in the environment variable:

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

Then `CLAUDE.local.md`, which tells Claude to use the server instead of memory files:

```markdown
# Project memory comes from the vibe-context MCP server

This overrides every CLAUDE.md rule and command, including `/memory-bank`, that reads or writes
`.project/memory-bank/`.

- project_id is `my-app`. Run `git branch --show-current` right before every vibe-context call.
- Session start: call `get_context` with `head_commit`. It replaces reading projectbrief and activeContext.
- Lessons, patterns and tech context: use `search_memory`, then `read_memory` for the exact section.
- "Update memory bank", session end and new lessons: use `update_memory`, section by section.
  On the first write to a new branch, set `create_branch=true` and `parent_branch`.
- Do not read or edit files in `.project/memory-bank/`. If the server is unavailable, stop and tell me.
```

Keep both files out of git, on your machine only:

```bash
cd ~/code/my-app
printf '%s\n' .mcp.json CLAUDE.local.md >> .git/info/exclude
```

### 4. Start vibing

```bash
cd ~/code/my-app
claude
```

Approve the MCP server when Claude Code asks, and check with `/mcp` that `vibe-context` is connected. Then try:

| Say | Claude should call |
| --- | --- |
| "Where are we in this project?" | `get_context` |
| "Have we seen Redis timeouts before?" | `search_memory` |
| "Update memory bank" | `update_memory` |

Each branch keeps its own active context and progress. Lessons and the project brief are shared: a change on one
branch is visible on all.

### Every day

| Task | Command, in this repository |
| --- | --- |
| Start | `docker compose up -d --wait`, then the `uvicorn` command from step 1 |
| Update after `git pull` | `uv run alembic upgrade head`, then restart the server |
| Stop | Ctrl+C, then `docker compose down`. **Adding `-v` deletes all memory** |
| Add a project | `project add` as in step 1, then a new key that lists all your projects: `--projects my-app:rw,other:rw` |
| Stop using it in a project | Delete `.mcp.json` and `CLAUDE.local.md` there |

If something does not work, see [Problems](docs/setup.md#problems).

## Documentation

- [Setup reference](docs/setup.md): API keys, import and export, tools, problems
- [Memory model](docs/memory-model.md): how branches, sections and revisions work
- [Search](docs/search.md): how search and indexing work
- [Deployment](docs/deployment.md): databases on a VM, container image, Azure Container Apps

## Development

```bash
uv sync
make gates   # lint, format, types, layer rules
make test    # all tests, on a throwaway Postgres and Qdrant; coverage must stay at 90% or more
make eval    # search quality with the real model, about a minute; needs the private sample memory
```

## Layout

Each layer imports only the layers to its right; `make gates` enforces this.

`api | cli | transfer` → `worker` → `container` → `integrations` → `services` → `db` → `schemas` → `models` → `utils` → `core`

`app/container.py` wires everything together. `integrations` implements the ports in `app/services/ports.py`. Services use repositories through a
unit of work (`app/db/uow.py`), raise errors from `app/core/errors.py`, and know nothing about HTTP or MCP.
