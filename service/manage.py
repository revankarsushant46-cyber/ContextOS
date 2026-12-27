"""Operator-only commands. This file is excluded from the API image."""
import argparse
import hashlib
import os
from pathlib import Path
import secrets
from uuid import UUID, uuid4
from psycopg import sql
from database import connect, connection_options


def migrate():
    opts = connection_options()
    with connect(admin=True) as db:
        db.execute("SELECT pg_advisory_xact_lock(78123111)")
        name = sql.Identifier(opts["dbname"])
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='contextos_owner'").fetchone():
            db.execute("CREATE ROLE contextos_owner NOLOGIN NOSUPERUSER NOBYPASSRLS")
        if not db.execute("SELECT 1 FROM pg_roles WHERE rolname='contextos_api'").fetchone():
            db.execute("CREATE ROLE contextos_api LOGIN NOINHERIT NOSUPERUSER NOBYPASSRLS "
                       "NOCREATEDB NOCREATEROLE NOREPLICATION CONNECTION LIMIT 24")
            verifier = db.pgconn.encrypt_password(opts["password"].encode(), b"contextos_api", b"scram-sha-256")
            db.execute(sql.SQL("ALTER ROLE contextos_api PASSWORD {}").format(sql.Literal(verifier.decode())))
        if db.execute("""SELECT 1 FROM pg_roles r WHERE rolname IN ('contextos_api','contextos_owner')
            AND (rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication
                 OR (rolname='contextos_owner' AND rolcanlogin)
                 OR EXISTS (SELECT 1 FROM pg_auth_members WHERE member=r.oid)
                 OR EXISTS (SELECT 1 FROM pg_database WHERE datname=current_database() AND datdba=r.oid))""").fetchone():
            raise RuntimeError("Unsafe existing database roles. Use an isolated cluster.")
        db.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(name))
        db.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO contextos_api").format(name))
        db.execute("CREATE SCHEMA IF NOT EXISTS migrations")
        db.execute("CREATE TABLE IF NOT EXISTS migrations.applied (name text PRIMARY KEY, digest text NOT NULL)")
        for path in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
            source = path.read_text(encoding="utf8")
            digest = hashlib.sha256(source.encode()).hexdigest()
            row = db.execute("SELECT digest FROM migrations.applied WHERE name=%s", (path.name,)).fetchone()
            if row:
                if row[0] != digest:
                    raise RuntimeError("An applied migration changed. Add a new migration.")
                continue
            db.execute(source)
            db.execute("INSERT INTO migrations.applied VALUES (%s,%s)", (path.name, digest))


def issue(tenant):
    key = "ctx_" + secrets.token_urlsafe(32)
    with connect(admin=True) as db:
        db.execute("""INSERT INTO private.access_keys (digest, tenant, expires_at)
                      VALUES (%s,%s,now() + interval '30 days')""",
                   (hashlib.sha256(key.encode()).hexdigest(), tenant))
    return key


def revoke(tenant):
    with connect(admin=True) as db:
        db.execute("UPDATE private.access_keys SET revoked_at=now() WHERE tenant=%s", (tenant,))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["migrate", "issue", "revoke"])
    parser.add_argument("--tenant", type=UUID)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.command == "migrate":
        migrate()
    elif args.command == "issue" and args.out:
        tenant = args.tenant or uuid4()
        with os.fdopen(os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as out:
            out.write(issue(tenant))
        print("Issued 30-day token for tenant", tenant)
    elif args.command == "revoke" and args.tenant:
        revoke(args.tenant)
    else:
        parser.error("Use issue --out PRIVATE_PATH or revoke --tenant UUID")
