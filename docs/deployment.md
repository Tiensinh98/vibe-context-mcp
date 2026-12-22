# Deployment

Postgres and Qdrant run on a VM, the server on Azure Container Apps (ACA) in the same virtual network.

## Databases on the VM

Copy `docker-compose.prod.yaml` to a folder on the VM and create `.env` next to it:

```bash
umask 077
cat > .env <<END
BIND_ADDRESS=<private IP of the VM>
POSTGRES_PASSWORD=$(openssl rand -hex 32)
QDRANT_API_KEY=$(openssl rand -hex 32)
END
docker compose -f docker-compose.prod.yaml up -d --wait
```

- Allow ports 5432 and 6333 only from the ACA subnet, in the network security group. Never open them to the internet.
  Docker opens published ports past `ufw` and `firewalld`, so those do not protect them.
- Traffic between ACA and the VM is not encrypted. It stays inside the virtual network.
- `POSTGRES_PASSWORD` is used only when the volume is created. To change it later, use `ALTER USER` in Postgres too.
- `down -v` deletes all memory.

Back up Postgres regularly, and copy the file to another machine. Qdrant needs no backup.

```bash
# Back up
docker compose -f docker-compose.prod.yaml exec -T postgres pg_dump -U vibe -Fc vibe_context > "vibe-$(date +%F).dump"
# Restore: stop the server first, this replaces the current content
docker compose -f docker-compose.prod.yaml exec -T postgres pg_restore -U vibe -d vibe_context --clean --if-exists < vibe-2026-01-31.dump
```

After a restore, start the server and run `python -m app.cli reindex` in it.

## Container image

One image runs the server, the migrations and the admin CLI. The embedding model is inside, so it starts without
internet access.

```bash
docker build --platform linux/amd64 -t vibe-context .
```

Azure Container Apps runs only `linux/amd64`, so keep `--platform` when building on an Apple silicon Mac. Behind a
proxy, add `--build-arg HTTP_PROXY=... --build-arg HTTPS_PROXY=...`.

### Commands

| Task | Command in the container |
| --- | --- |
| Server (default) | `uvicorn --factory app.api.main:create_app --host 0.0.0.0 --port 8000 ...` |
| Migrations | `alembic upgrade head` |
| Projects and API keys | `python -m app.cli ...`, see [setup](setup.md) |
| Separate worker (optional) | `python -m app.worker` |

The server does not migrate on its own, because several replicas could do it at the same time. Run the migrations once
before starting a new version.

### Settings

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Secret. `postgresql+asyncpg://vibe:<POSTGRES_PASSWORD>@<private IP>:5432/vibe_context` |
| `QDRANT_URL` | `http://<private IP>:6333` |
| `QDRANT_API_KEY` | Secret, the same as on the VM |
| `MCP_ALLOWED_HOSTS` | Public host name of the app, without `https://`. Any other host gets 421 |

All other settings have defaults, see `.env.example`. `EMBEDDING_MODEL` is fixed when building
(`--build-arg EMBEDDING_MODEL=...`); after changing it, run `python -m app.cli reindex`.

## Azure Container Apps

- Ingress: target port 8000, HTTPS only.
- Size: 1 CPU and 2 GiB. The idle server uses about 370 MiB.
- At least 1 replica: without one nothing is indexed.
- Liveness probe `/health/live`, readiness probe `/health/ready`, both on port 8000.
- The container runs as user 1001 and writes only to `/tmp`.
