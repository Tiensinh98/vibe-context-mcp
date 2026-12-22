# Container image

One image runs the server, the migrations and the admin CLI. The embedding model is inside, so it starts without
internet access.

```bash
docker build --platform linux/amd64 -t vibe-context .
```

Azure Container Apps runs only `linux/amd64`, so keep `--platform` when building on an Apple silicon Mac. Behind a
proxy, add `--build-arg HTTP_PROXY=... --build-arg HTTPS_PROXY=...`.

## Commands

| Task | Command in the container |
| --- | --- |
| Server (default) | `uvicorn --factory app.api.main:create_app --host 0.0.0.0 --port 8000 ...` |
| Migrations | `alembic upgrade head` |
| Projects and API keys | `python -m app.cli ...`, see [setup](setup.md) |
| Separate worker (optional) | `python -m app.worker` |

The server does not migrate on its own, because several replicas could do it at the same time. Run the migrations once
before starting a new version.

## Settings

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Secret. `postgresql+asyncpg://user:password@host:5432/database` |
| `QDRANT_URL` | `http://host:6333` |
| `QDRANT_API_KEY` | Secret |
| `MCP_ALLOWED_HOSTS` | Public host name of the app, without `https://`. Any other host gets 421 |

All other settings have defaults, see `.env.example`. `EMBEDDING_MODEL` is fixed when building
(`--build-arg EMBEDDING_MODEL=...`); after changing it, run `python -m app.cli reindex`.

## Azure Container Apps

- Ingress: target port 8000, HTTPS only.
- Size: 1 CPU and 2 GiB. The idle server uses about 370 MiB.
- At least 1 replica: without one nothing is indexed.
- Liveness probe `/health/live`, readiness probe `/health/ready`, both on port 8000.
- The container runs as user 1001 and writes only to `/tmp`.
