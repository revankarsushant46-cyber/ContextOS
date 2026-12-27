"""Opt-in snapshot catalog. No desktop control, provider credentials or vault files."""
from datetime import datetime, timezone
from hashlib import sha256
import os
import re
from uuid import UUID

from flask import Flask, abort, request
import psycopg
from werkzeug.exceptions import HTTPException
from database import connect

app = Flask(__name__)
app.config.update(MAX_CONTENT_LENGTH=2048, DEBUG=False)


@app.after_request
def headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    return response


@app.errorhandler(HTTPException)
def reject(error):
    return {"error": error.name}, error.code


@app.errorhandler(psycopg.Error)
def unavailable(_error):
    return {"error": "Database unavailable"}, 503


@app.get("/health")
def health():
    with connect() as db:
        db.execute("SELECT workspace FROM catalog.snapshots LIMIT 0")
    return {"ok": True}


def validate(body):
    if not isinstance(body, dict) or set(body) != {"workspace", "saved_at", "resources", "offline"}:
        abort(400)
    try:
        workspace = UUID(str(body["workspace"]))
        at = datetime.fromisoformat(str(body["saved_at"]))
        if at.tzinfo is None:
            abort(400)
        at = at.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        abort(400)
    total, offline = body["resources"], body["offline"]
    if type(total) is not int or type(offline) is not int or not 0 <= offline <= total <= 10000:
        abort(400)
    return workspace, at, total, offline


@app.route("/v1/snapshots", methods=["GET", "POST"])
def snapshots():
    token = re.fullmatch(r"Bearer (ctx_[A-Za-z0-9_-]{43})", request.headers.get("Authorization", ""))
    if not token:
        abort(401)
    if request.query_string:
        abort(400)
    row = validate(request.get_json()) if request.method == "POST" else None
    digest = sha256(token[1].encode("ascii")).hexdigest()
    with connect() as db:
        # Transaction-local, always cleared on exit. RLS resolves the tenant using the private key table.
        db.execute("SELECT set_config('contextos.digest', %s, true)", (digest,))
        if db.execute("SELECT catalog.identity()").fetchone()[0] is None:
            abort(401)
        if row:
            inserted = db.execute("""INSERT INTO catalog.snapshots (workspace, saved_at, resources, offline)
                                     VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""", row).rowcount
            if not inserted:
                existing = db.execute("""SELECT resources,offline FROM catalog.snapshots
                                          WHERE workspace=%s AND saved_at=%s""", row[:2]).fetchone()
                if existing != row[2:]:
                    abort(409)
            return {"created": bool(inserted)}, 201 if inserted else 200
        rows = db.execute("""SELECT workspace,saved_at,resources,offline FROM catalog.snapshots
                             ORDER BY saved_at DESC, workspace LIMIT 100""").fetchall()
    return {"snapshots": [dict(workspace=str(w), saved_at=t.astimezone(timezone.utc).isoformat(),
                               resources=n, offline=o) for w, t, n, o in rows]}


def serve():
    from waitress import serve as run
    if any(os.environ.get(key) for key in ("DB_ADMIN_PASSWORD", "NVIDIA_API_KEY", "CONTEXTOS_NVIDIA_API_KEY")):
        raise SystemExit("Remove operator and model credentials from the API environment.")
    with connect() as db:
        safe = db.execute("""SELECT current_user='contextos_api' AND NOT (rolsuper OR rolbypassrls
             OR rolcreaterole OR rolcreatedb OR rolreplication)
             AND NOT has_schema_privilege('private','USAGE')
             AND row_security_active('catalog.snapshots')
             AND NOT has_table_privilege('catalog.snapshots','DELETE,UPDATE,TRUNCATE')
             FROM pg_roles WHERE rolname=current_user""").fetchone()
        if safe != (True,):
            raise SystemExit("Unsafe runtime database privileges.")
    run(app, host=os.environ.get("API_BIND", "127.0.0.1"), port=int(os.environ.get("PORT", "8080")),
        threads=6, connection_limit=80, max_request_body_size=2048, max_request_header_size=8192,
        channel_timeout=30, expose_tracebacks=False)


if __name__ == "__main__":
    serve()
