"""Integration checks against isolated dev/CI PostgreSQL with disposable tenants."""
import os
from uuid import uuid4
from unittest.mock import patch
import psycopg
from database import connect, connection_options
from api import app, serve
from manage import issue, migrate, revoke


def verify():
    if os.environ.get("CONTEXTOS_ENV") not in {"dev", "ci"}:
        raise SystemExit("Tests require a non-production database.")
    migrate()
    migrate()
    with patch.dict(os.environ, CONTEXTOS_ENV="prod", DB_HOST="127.0.0.1"):
        try:
            connection_options()
            raise AssertionError("Unsafe production settings accepted")
        except ValueError:
            pass
    with patch.dict(os.environ, DB_ADMIN_PASSWORD=""), patch("waitress.serve") as server:
        serve()
        server.assert_called_once()
    a, b = uuid4(), uuid4()
    try:
        ka, kb = issue(a), issue(b)
        client = app.test_client()
        endpoint = "/v1/snapshots"
        ha = {"Authorization": "Bearer " + ka}
        hb = {"Authorization": "Bearer " + kb}
        row = dict(workspace=str(uuid4()), saved_at="2026-11-01T00:00:00Z", resources=5, offline=1)
        assert client.get("/health").status_code == 200
        assert client.get(endpoint).status_code == 401
        assert client.get(endpoint, headers={"Authorization":"Bearer ctx_" + "0"*43}).status_code == 401
        for invalid in ({"tenant": str(b)}, {"url": "private"}, {"key": "private"}, {"offline": 6}, {"resources": True}):
            assert client.post(endpoint, headers=ha, json=row | invalid).status_code == 400
        assert client.post(endpoint, headers=ha, json=row).status_code == 201
        assert client.post(endpoint, headers=ha, json=row).status_code == 200
        assert client.post(endpoint, headers=ha, json=row | {"offline": 0}).status_code == 409
        assert client.get(endpoint, headers=hb).json == {"snapshots": []}
        assert client.post(endpoint, headers=hb, json=row | {"offline": 2}).status_code == 201
        result = client.get(endpoint, headers=ha).json["snapshots"]
        assert len(result) == 1 and result[0]["offline"] == 1
        assert set(result[0]) == set(row)
        # Verify encrypted manifest sync + device enrollment isolation across tenants.
        from hashlib import sha256
        dev_id = str(uuid4())
        assert client.post("/v1/devices", headers=ha, json={"device_id": dev_id, "label": "Lab laptop", "platform": "windows"}).status_code == 201
        assert client.get("/v1/devices", headers=hb).json == {"devices": []}
        assert len(client.get("/v1/devices", headers=ha).json["devices"]) == 1
        assert client.delete(f"/v1/devices/{dev_id}", headers=hb).status_code == 404
        assert client.delete(f"/v1/devices/{dev_id}", headers=ha).status_code == 200
        ws_id = str(uuid4())
        cipher1 = "gAAAAABencrypted_payload_one"
        hash1 = sha256(cipher1.encode("ascii")).hexdigest()
        salt = "AAAAAAAAAAAAAAAAAAAAAA=="
        assert client.put(f"/v1/manifests/{ws_id}", headers=ha, json={"expected_version": 0, "salt": salt, "ciphertext": cipher1, "sha256": hash1}).status_code == 201
        assert client.put(f"/v1/manifests/{ws_id}", headers=ha, json={"expected_version": 0, "salt": salt, "ciphertext": cipher1, "sha256": hash1}).status_code == 409
        assert client.get(f"/v1/manifests/{ws_id}", headers=hb).status_code == 404
        assert client.get("/v1/manifests", headers=hb).json == {"manifests": []}
        cipher2 = "gAAAAABencrypted_payload_two"
        hash2 = sha256(cipher2.encode("ascii")).hexdigest()
        assert client.put(f"/v1/manifests/{ws_id}", headers=ha, json={"expected_version": 1, "salt": salt, "ciphertext": cipher2, "sha256": hash2}).status_code == 200
        assert client.get(f"/v1/manifests/{ws_id}", headers=ha).json["version"] == 2
        with connect() as db:
            assert db.execute("SELECT workspace FROM catalog.snapshots").fetchall() == []
        for statement in ("SELECT digest FROM private.access_keys", "DELETE FROM catalog.snapshots",
                          "CREATE TABLE public.should_fail (x integer)", "SET ROLE contextos_owner"):
            try:
                with connect() as db:
                    db.execute(statement)
                    raise AssertionError("Unexpected privilege")
            except psycopg.errors.InsufficientPrivilege:
                pass
        revoke(a)
        assert client.get(endpoint, headers=ha).status_code == 401
        with connect(admin=True) as db:
            db.execute("UPDATE private.access_keys SET expires_at=now() WHERE tenant=%s", (b,))
        assert client.get(endpoint, headers=hb).status_code == 401
        print("PostgreSQL migrations, role limits, RLS, validation, replay, expiry and revocation passed.")
    finally:
        with connect(admin=True) as db:
            for table in ("catalog.manifests", "catalog.devices", "catalog.snapshots", "private.access_keys"):
                db.execute("DELETE FROM " + table + " WHERE tenant IN (%s,%s)", (a,b))


if __name__ == "__main__":
    verify()
