# vibe-context-mcp

Shared project memory for coding agents, stored per git branch and served over MCP.

**Status:** the server, import and export work locally (Phases 1 to 4). It is not deployed yet. Plan: `.project/plans/vibe-context-mcp.md`.

## Development

Needs [uv](https://docs.astral.sh/uv/) and a running Docker (tests start a throwaway Postgres and Qdrant).

```bash
uv sync
make gates   # lint, format, types, layer rules
make test    # all tests, coverage must stay at 90% or more
make eval    # search quality with the real model, about a minute; needs the private sample memory
```

Apply migrations to a database (settings are listed in `.env.example`):

```bash
DATABASE_URL=postgresql+asyncpg://... uv run alembic upgrade head
```

Run the server, create API keys, connect Claude Code and import existing memory: [docs/setup.md](docs/setup.md).

Build and run the container image: [docs/deployment.md](docs/deployment.md).

## Layout

Each layer imports only the layers to its right; `make gates` enforces this.

`api | cli | transfer` → `worker` → `container` → `integrations` → `services` → `db` → `schemas` → `models` → `utils` → `core`

`app/container.py` wires everything together. `integrations` implements the ports in `app/services/ports.py`. Services use repositories through a
unit of work (`app/db/uow.py`), raise errors from `app/core/errors.py`, and know nothing about HTTP or MCP.

How branches, sections and revisions work: [docs/memory-model.md](docs/memory-model.md). How search and
indexing work: [docs/search.md](docs/search.md).
