# ContextOS snapshot catalog

This optional API records a snapshot's workspace UUID, timestamp, resource count and offline copy count. The catalog is a metadata index. It cannot recover file contents or launch apps. No connector runs automatically. Keep the desktop helper bound to loopback.

## Local development

Use Python 3.12+ and an installed PostgreSQL 17 binary directory including initdb, pg_ctl and postgres. Use an unprivileged local account. On Windows set PG_BIN in PowerShell if the binaries are outside PATH. From the repository root run

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r service/requirements.txt
.\.venv\Scripts\python.exe service/dev.py test
.\.venv\Scripts\python.exe service/dev.py issue
.\.venv\Scripts\python.exe service/dev.py serve
```

On Mac or Linux use .venv/bin/python. Start and test use 127.0.0.1 port 55432 and a dedicated contextos_dev database. The development database and generated credentials are under service/.dev-db in your user profile. Restrict directory permissions to your account. Never share that folder. Issue creates a 30-day development token file once. The API listens locally on port 8080. Use a separate terminal to preview a single snapshot and optionally publish it.

```powershell
python tools/publish_summary.py --workspace Vigilant
python tools/publish_summary.py --workspace Vigilant --send --key-file service/.dev-db/dev.key
```

Stop the API with Control+C, then run the virtual environment's Python with service/dev.py stop. Start reuses the same data. Dev and CI must never use real customer data.

### Alternative: Docker Compose PostgreSQL 17 (dev)

If you prefer Docker over a local PostgreSQL binary install, start an isolated loopback-bound `contextos_dev` container using [docker-compose.yml](docker-compose.yml) and [.env.dev.example](.env.dev.example):

```powershell
Copy-Item service/.env.dev.example service/.env.dev
# Replace both CHANGE_ME_* values in service/.env.dev with random 24+ char strings.
docker compose -f service/docker-compose.yml --env-file service/.env.dev up -d
```

Export those variables into your shell, then apply migrations (`001_catalog.sql` and `002_sync.sql`), issue a tenant key, and run the API:

```powershell
.\.venv\Scripts\python.exe service/manage.py migrate
.\.venv\Scripts\python.exe service/manage.py issue --out service/.dev-db/dev.key
.\.venv\Scripts\python.exe service/api.py
```

For production deployments, copy [.env.prod.example](.env.prod.example) into your secret manager (never commit real secrets). Keep `DB_ADMIN_USER` and `DB_ADMIN_PASSWORD` restricted to the one-shot migration job; pass only `CONTEXTOS_ENV=prod`, `DB_HOST`, `DB_PORT`, `DB_CA_FILE`, `DB_PASSWORD`, and `API_BIND` to the runtime container.

## Deployment contract

GitHub Actions runs the desktop suite and a fresh PostgreSQL integration suite, builds a non-root API container and smoke tests it. Successful main runs deliver a checksum-verified archive as contextos-api-COMMIT under Actions. Production rollout is manual. Use an isolated PostgreSQL 17 cluster per environment. Never bootstrap this schema into a shared project. The bootstrap changes database and public-schema privileges and creates cluster-wide roles.

1. Provision a private database named contextos_prod and a trusted CA. Allow database traffic only from the API and maintenance network. Configure encrypted storage, point-in-time recovery, an independent backup and scheduled restore drills.
2. Verify SHA256SUMS against the downloaded archive. Take a backup before migrations. Use a short-lived provisioning job on the private network with CONTEXTOS_ENV=prod, DB_HOST, DB_PORT, DB_CA_FILE, DB_ADMIN_USER, DB_ADMIN_PASSWORD and DB_PASSWORD. Inject generated secrets through your secret manager. Run `python manage.py migrate` from the artifact with dependencies installed. Provisioning needs authority to create roles and schemas and administer the dedicated database. The role password is set only on first creation. Rotate it through PostgreSQL and the secret manager together.
3. Run `python manage.py issue --out PRIVATE_FILE` in that environment to create a tenant and a 30-day key. Deliver the key privately. Reissue with --tenant UUID. Revoke all keys for a tenant with `python manage.py revoke --tenant UUID`. Only digests are stored in the database. Do not log authorization headers, SQL parameters or secrets.
4. Load the image with `docker load -i api.tar.gz`. Supply only CONTEXTOS_ENV=prod, DB_HOST, DB_PORT, DB_CA_FILE, DB_PASSWORD and a read-only CA mount to the runtime. The API requires certificate and hostname verification. Use API_BIND=0.0.0.0 only on a private container network behind an HTTPS gateway with authentication throttles, request limits and monitoring. Never forward traffic to the desktop helper or port 5432. Run with a read-only filesystem and no extra capabilities.
5. Verify GET /health and a 401 from an unauthenticated GET /v1/snapshots. Compare GET /v1/snapshots using two different tenant tokens. This endpoint returns up to 100 recent records. POST accepts only the four fields in the preview. Replays are idempotent and conflicting writes return 409. Roll back to the previous image if checks fail. Keep migrations backward compatible.

The runtime cannot read the credential table or update or delete records. PostgreSQL enforces row policies using a transaction-local token digest. Database administrators and infrastructure compromises remain outside that boundary. Treat digests as sensitive. Before a public launch add user sign-in, tenant membership management, abuse controls, monitoring, key rotation procedures and tested recovery. The desktop NVIDIA integration is independent of this service.
