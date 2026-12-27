"""Database connection policy shared by the API and offline provisioning tools."""
import os
from pathlib import Path
import psycopg


def connection_options(admin=False):
    mode = os.environ.get("CONTEXTOS_ENV")
    if mode not in {"dev", "ci", "prod"}:
        raise ValueError("Set CONTEXTOS_ENV to dev, ci or prod.")
    host = os.environ.get("DB_HOST", "127.0.0.1")
    if mode == "prod":
        ca = os.environ.get("DB_CA_FILE", "")
        if host in {"127.0.0.1", "localhost", "::1"} or not Path(ca).is_file():
            raise ValueError("Production requires a private database hostname and CA file.")
        tls = dict(sslmode="verify-full", sslrootcert=ca, gssencmode="disable")
    else:
        if host != "127.0.0.1":
            raise ValueError("Development and CI require loopback PostgreSQL.")
        tls = dict(sslmode="disable")
    user = os.environ.get("DB_ADMIN_USER", "postgres") if admin else "contextos_api"
    password = os.environ["DB_ADMIN_PASSWORD" if admin else "DB_PASSWORD"]
    if len(password) < 24:
        raise ValueError("Use a generated database secret of at least 24 characters.")
    return dict(host=host, port=int(os.environ.get("DB_PORT", "5432")),
                dbname="contextos_" + mode, user=user, password=password, **tls,
                connect_timeout=4, application_name="contextos",
                options="-c search_path=pg_catalog -c statement_timeout=5000 -c lock_timeout=2000"
                        " -c idle_in_transaction_session_timeout=10000")


def connect(admin=False):
    return psycopg.connect(**connection_options(admin))
