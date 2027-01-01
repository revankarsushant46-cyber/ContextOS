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
app.config.update(MAX_CONTENT_LENGTH=2 * 1024 * 1024, DEBUG=False)
MAX_SNAPSHOT_BODY = 2048
MAX_CIPHERTEXT = 1572864
VALID_PLATFORMS = {"windows", "macos", "linux", "other"}
HEX64 = re.compile(r"^[0-9a-f]{64}$")
B64_SALT = re.compile(r"^[A-Za-z0-9+/=_-]{16,64}$")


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


def _auth_digest():
    token = re.fullmatch(r"Bearer (ctx_[A-Za-z0-9_-]{43})", request.headers.get("Authorization", ""))
    if not token:
        abort(401)
    if request.query_string:
        abort(400)
    return sha256(token[1].encode("ascii")).hexdigest()


def _bind_tenant(db, digest):
    # Transaction-local, always cleared on exit. RLS resolves the tenant using the private key table.
    db.execute("SELECT set_config('contextos.digest', %s, true)", (digest,))
    if db.execute("SELECT catalog.identity()").fetchone()[0] is None:
        abort(401)


@app.route("/v1/snapshots", methods=["GET", "POST"])
def snapshots():
    digest = _auth_digest()
    if request.method == "POST" and (request.content_length or 0) > MAX_SNAPSHOT_BODY:
        abort(413)
    row = validate(request.get_json()) if request.method == "POST" else None
    with connect() as db:
        _bind_tenant(db, digest)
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


@app.route("/v1/devices", methods=["GET", "POST"])
def devices():
    digest = _auth_digest()
    body = request.get_json() if request.method == "POST" else None
    if request.method == "POST":
        if not isinstance(body, dict) or set(body) != {"device_id", "label", "platform"}:
            abort(400)
        try:
            device_id = UUID(str(body["device_id"]))
        except (ValueError, TypeError):
            abort(400)
        label = body["label"]
        platform_name = body["platform"]
        if (not isinstance(label, str) or not 1 <= len(label.strip()) <= 80
                or platform_name not in VALID_PLATFORMS):
            abort(400)
        label = label.strip()
    with connect() as db:
        _bind_tenant(db, digest)
        if request.method == "POST":
            inserted = db.execute(
                """INSERT INTO catalog.devices (device_id, label, platform)
                   VALUES (%s, %s, %s) ON CONFLICT DO NOTHING""",
                (device_id, label, platform_name),
            ).rowcount
            return {"created": bool(inserted), "device_id": str(device_id)}, 201 if inserted else 200
        rows = db.execute(
            """SELECT device_id, label, platform, created_at, revoked_at
               FROM catalog.devices ORDER BY created_at DESC LIMIT 100"""
        ).fetchall()
    return {"devices": [
        {
            "device_id": str(d),
            "label": lbl,
            "platform": plat,
            "created_at": created.astimezone(timezone.utc).isoformat(),
            "revoked_at": revoked.astimezone(timezone.utc).isoformat() if revoked else None,
        }
        for d, lbl, plat, created, revoked in rows
    ]}


@app.delete("/v1/devices/<device_id>")
def revoke_device(device_id):
    digest = _auth_digest()
    try:
        target_id = UUID(device_id)
    except ValueError:
        abort(400)
    with connect() as db:
        _bind_tenant(db, digest)
        updated = db.execute(
            "UPDATE catalog.devices SET revoked_at = now() WHERE device_id = %s AND revoked_at IS NULL",
            (target_id,),
        ).rowcount
        if not updated:
            exists = db.execute("SELECT 1 FROM catalog.devices WHERE device_id = %s", (target_id,)).fetchone()
            if not exists:
                abort(404)
    return {"revoked": True, "device_id": str(target_id)}


@app.get("/v1/manifests")
def list_manifests():
    digest = _auth_digest()
    with connect() as db:
        _bind_tenant(db, digest)
        rows = db.execute(
            """SELECT workspace, version, sha256, updated_at
               FROM catalog.manifests ORDER BY updated_at DESC LIMIT 100"""
        ).fetchall()
    return {"manifests": [
        {
            "workspace": str(w),
            "version": v,
            "sha256": h,
            "updated_at": u.astimezone(timezone.utc).isoformat(),
        }
        for w, v, h, u in rows
    ]}


@app.route("/v1/manifests/<workspace_id>", methods=["GET", "PUT"])
def manifest_item(workspace_id):
    digest = _auth_digest()
    try:
        ws_uuid = UUID(workspace_id)
    except ValueError:
        abort(400)
    if request.method == "PUT":
        body = request.get_json()
        if (not isinstance(body, dict)
                or set(body) != {"expected_version", "salt", "ciphertext", "sha256"}):
            abort(400)
        expected_version = body["expected_version"]
        salt = body["salt"]
        ciphertext = body["ciphertext"]
        content_hash = body["sha256"]
        if (type(expected_version) is not int or expected_version < 0
                or not isinstance(salt, str) or not B64_SALT.fullmatch(salt)
                or not isinstance(ciphertext, str) or not ciphertext.isascii() or not 16 <= len(ciphertext) <= MAX_CIPHERTEXT
                or not isinstance(content_hash, str) or not HEX64.fullmatch(content_hash)):
            abort(400)
        if sha256(ciphertext.encode("ascii")).hexdigest() != content_hash:
            abort(400)
    with connect() as db:
        _bind_tenant(db, digest)
        if request.method == "GET":
            row = db.execute(
                """SELECT version, salt, ciphertext, sha256, updated_at
                   FROM catalog.manifests WHERE workspace = %s""",
                (ws_uuid,),
            ).fetchone()
            if row is None:
                abort(404)
            return {
                "workspace": str(ws_uuid),
                "version": row[0],
                "salt": row[1],
                "ciphertext": row[2],
                "sha256": row[3],
                "updated_at": row[4].astimezone(timezone.utc).isoformat(),
            }
        if expected_version == 0:
            inserted = db.execute(
                """INSERT INTO catalog.manifests (workspace, version, salt, ciphertext, sha256)
                   VALUES (%s, 1, %s, %s, %s) ON CONFLICT DO NOTHING""",
                (ws_uuid, salt, ciphertext, content_hash),
            ).rowcount
            if not inserted:
                abort(409)
            return {"workspace": str(ws_uuid), "version": 1, "sha256": content_hash}, 201
        updated = db.execute(
            """UPDATE catalog.manifests
               SET version = version + 1, salt = %s, ciphertext = %s, sha256 = %s, updated_at = now()
               WHERE workspace = %s AND version = %s""",
            (salt, ciphertext, content_hash, ws_uuid, expected_version),
        ).rowcount
        if not updated:
            exists = db.execute("SELECT 1 FROM catalog.manifests WHERE workspace = %s", (ws_uuid,)).fetchone()
            abort(409 if exists else 404)
        return {"workspace": str(ws_uuid), "version": expected_version + 1, "sha256": content_hash}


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
             AND row_security_active('catalog.devices')
             AND NOT has_table_privilege('catalog.devices','DELETE,TRUNCATE')
             AND row_security_active('catalog.manifests')
             AND NOT has_table_privilege('catalog.manifests','DELETE,TRUNCATE')
             FROM pg_roles WHERE rolname=current_user""").fetchone()
        if safe != (True,):
            raise SystemExit("Unsafe runtime database privileges.")
    run(app, host=os.environ.get("API_BIND", "127.0.0.1"), port=int(os.environ.get("PORT", "8080")),
        threads=6, connection_limit=80, max_request_body_size=2 * 1024 * 1024, max_request_header_size=8192,
        channel_timeout=30, expose_tracebacks=False)


if __name__ == "__main__":
    serve()
