"""Verify offline recovery upgrades: auto folder backups, FTS5 search, vault health, and SSD backup."""

import contextlib
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cli
from http_bridge import ContextOS, exchange
import tray

BASE = "http://127.0.0.1:8765"


def call(app, route, data=None, expected=200):
    payload = b"" if data is None else json.dumps(data).encode("utf-8")
    headers = {
        "Host": "127.0.0.1:8765",
        "Origin": BASE,
        "Content-Type": "application/json",
        "Content-Length": str(len(payload)),
    }
    status, _, raw = exchange(app, "GET" if data is None else "POST", route, headers, payload)
    assert status == expected, f"{route} returned {status}: {raw}"
    return json.loads(raw)


def verify_folder_autobackup_and_search(root):
    proj_dir = Path(root) / "my-project"
    proj_dir.mkdir()
    readme = proj_dir / "notes.md"
    readme.write_text("# Vigilant Architecture\nThe offline recovery engine uses SQLite FTS5 indexing.\n", encoding="utf-8")
    code = proj_dir / "app.py"
    code.write_text("def teleport_workspace():\n    return 'quantum_marker_42'\n", encoding="utf-8")

    # Excluded secret file must never be archived or indexed.
    (proj_dir / ".env").write_text("SECRET_TOKEN=should_not_be_archived\n", encoding="utf-8")

    data_path = Path(root) / "local-data" / "workspaces.json"
    app = ContextOS(data_path, BASE)
    ws_id = app.projects[0]["id"]

    # Add project folder resource.
    state = call(app, "/api/add", {
        "workspace": ws_id, "kind": "editor", "name": "My Project",
        "target": str(proj_dir), "priority": 95,
    })
    folder_res = next(
        item for group in state["projects"][0]["tree"]["children"]
        for item in group["children"] if item["name"] == "My Project"
    )
    rid = folder_res["id"]

    # Enable automatic backups watching the project folder.
    call(app, "/api/settings", {
        "workspace": ws_id, "track": False, "auto": True, "live": False,
        "minutes": 1, "model": "", "provider": "rules",
        "backup_files": {}, "backup_folders": {rid: str(proj_dir)},
    })
    ws = app.projects[0]
    ws["dirty_since"] = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat().replace("+00:00", "Z")
    app.background_tick()
    app.queue.join()
    assert ws["snapshots"][-1]["source"] == "Automatic"
    assert rid in ws["snapshots"][-1]["vault"]
    assert "backup_folder_versions" in ws

    # Full-text search hits archived folder file contents and excludes .env secrets.
    found = call(app, "/api/search", {"query": "quantum_marker_42"})
    assert found["results"] and found["results"][0]["member"] == "app.py"
    assert "quantum_marker_42" in found["results"][0]["snippet"]
    leaked = call(app, "/api/search", {"query": "should_not_be_archived"})
    assert not leaked["results"]

    # Special characters in query never crash FTS5.
    no_crash = call(app, "/api/search", {"query": 'FTS5 "OR (syntax*)'})
    assert isinstance(no_crash["results"], list)
    safe = call(app, "/api/search", {"query": 'FTS5 "indexing*)'})
    assert safe["results"] and safe["results"][0]["member"] == "notes.md"

    # Modifying a file inside the watched folder triggers a new automatic backup.
    code.write_text("def teleport_workspace():\n    return 'updated_signal_99'\n", encoding="utf-8")
    app.auto_attempts.clear()
    app.background_tick()
    assert ws.get("dirty_since")
    ws["dirty_since"] = (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat().replace("+00:00", "Z")
    app.background_tick()
    app.queue.join()
    assert ws["snapshots"][-1]["reason"] == "Watched folder changed"
    updated = call(app, "/api/search", {"query": "updated_signal_99"})
    assert updated["results"]

    # Version diff compares both folder trees and individual text files inside the archive.
    older_at, newer_at = ws["snapshots"][-2]["at"], ws["snapshots"][-1]["at"]
    tree_diff = call(app, "/api/vault-diff", {"workspace": ws_id, "id": rid, "from_at": older_at, "to_at": newer_at})
    assert tree_diff["kind"] == "tree" and "app.py" in tree_diff["changed_files"] and not tree_diff["same"]
    text_diff = call(app, "/api/vault-diff", {
        "workspace": ws_id, "id": rid, "member": "app.py", "from_at": older_at, "to_at": newer_at,
    })
    assert text_diff["kind"] == "text" and text_diff["added"] == 1 and text_diff["removed"] == 1
    assert any("updated_signal_99" in line for line in text_diff["lines"])
    same_diff = call(app, "/api/vault-diff", {
        "workspace": ws_id, "id": rid, "member": "notes.md", "from_at": older_at, "to_at": newer_at,
    })
    assert same_diff["same"] is True

    # Vault health reports healthy, detects orphans, verifies hashes, and prunes cleanly.
    orphan_digest = sha256(b"orphan test payload").hexdigest()
    orphan_path = app.vault.root / orphan_digest
    orphan_path.write_bytes(b"orphan test payload")
    app.vault.sizes[orphan_digest] = orphan_path.stat().st_size

    health = call(app, "/api/vault-health", {"verify": True})
    assert health["healthy"] is True
    assert health["orphans"]["count"] == 1
    assert health["integrity"]["checked"] is True and not health["integrity"]["corrupt"]

    # Corrupt orphan is reported when verifying, then pruned safely.
    call(app, "/api/vault-prune", {}, expected=400)
    pruned = call(app, "/api/vault-prune", {"confirm": True})
    assert pruned["removed"] == 1 and not orphan_path.exists()

    # SSD backup refuses recursive destination inside local-data.
    call(app, "/api/ssd-backup", {"target": str(data_path.parent)}, expected=400)

    # Create verified SSD backup & verify integrity + tamper detection.
    ssd_dir = Path(root) / "external-ssd"
    ssd_dir.mkdir()
    # Add dummy pairing/dpapi files to confirm exclusion from SSD backup.
    app.pairing_file.write_text("secret-pair-token", encoding="utf-8")
    (data_path.with_suffix(".nvidia.dpapi")).write_bytes(b"dpapi-secret")

    backup = call(app, "/api/ssd-backup", {"target": str(ssd_dir)})
    backup_path = Path(backup["path"])
    assert (backup_path / "MANIFEST.json").is_file()
    manifest = json.loads((backup_path / "MANIFEST.json").read_text(encoding="utf-8"))
    assert all(not name.endswith((".pairing", ".dpapi")) for name in manifest["files"])

    verified = call(app, "/api/ssd-verify", {"target": str(backup_path)})
    assert verified["valid"] is True and verified["verified_files"] == backup["file_count"]

    # Tamper with a copied file and confirm ssd-verify catches it and ssd-restore refuses it.
    target_json = backup_path / data_path.name
    original_backup_json = target_json.read_text(encoding="utf-8")
    target_json.write_text(original_backup_json + "\n ", encoding="utf-8")
    tampered = call(app, "/api/ssd-verify", {"target": str(backup_path)})
    assert tampered["valid"] is False and data_path.name in tampered["corrupt_files"]
    call(app, "/api/ssd-restore", {"target": str(backup_path), "confirm": True}, expected=400)

    # Restore valid backup: check confirm guard, workspace/snapshot preview, live reload, and secret preservation.
    target_json.write_text(original_backup_json, encoding="utf-8")
    expected_ws_count = len(app.projects)
    expected_snap_count = sum(len(ws["snapshots"]) for ws in app.projects)
    preview = call(app, "/api/ssd-verify", {"target": str(backup_path)})
    assert preview["valid"] is True and preview["workspace_count"] == expected_ws_count and preview["snapshot_count"] == expected_snap_count
    call(app, "/api/ssd-restore", {"target": str(backup_path)}, expected=400)

    # Mutate live workspaces and credentials, then restore from the verified backup.
    saved_snap_count = len(app.projects[0]["snapshots"])
    app.projects[0]["name"] = "Corrupted Local Name"
    app.projects[0]["snapshots"].clear()
    app.persist()
    app.pairing_file.write_text("keep-my-pairing", encoding="utf-8")
    (data_path.with_suffix(".nvidia.dpapi")).write_bytes(b"keep-my-dpapi")

    restored = call(app, "/api/ssd-restore", {"target": str(backup_path), "confirm": True})
    assert restored["restored"] is True and restored["snapshot_count"] == expected_snap_count
    assert app.projects[0]["name"] != "Corrupted Local Name"
    assert len(app.projects[0]["snapshots"]) == saved_snap_count
    assert app.pairing_file.read_text(encoding="utf-8") == "keep-my-pairing"
    assert (data_path.with_suffix(".nvidia.dpapi")).read_bytes() == b"keep-my-dpapi"
    # Verify search index was cleared on restore and can re-index restored content cleanly.
    assert app.search_index.count() == 0
    refound = call(app, "/api/search", {"query": "updated_signal_99"})
    assert refound["results"]


def verify_cli_recovery_commands(root):
    data_path = Path(root) / "cli-local" / "workspaces.json"
    ssd_dir = Path(root) / "cli-ssd"
    ssd_dir.mkdir()
    daemon = tray.HelperDaemon(port=0, data_path=data_path)
    daemon.start()
    port = str(daemon.port)
    try:
        for argv in (
            ["--port", port, "--json", "vault-health", "--verify"],
            ["--port", port, "--json", "ssd-backup", str(ssd_dir)],
        ):
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = cli.main(argv)
            assert code == 0, err.getvalue()
            if "ssd-backup" in argv:
                backup_path = json.loads(out.getvalue())["path"]

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--port", port, "--json", "ssd-verify", backup_path])
        assert code == 0 and json.loads(out.getvalue())["valid"] is True

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--port", port, "--json", "ssd-restore", backup_path, "--yes"])
        assert code == 0 and json.loads(out.getvalue())["restored"] is True

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["--port", port, "--json", "search", "nothing"])
        assert code == 0 and json.loads(out.getvalue())["results"] == []
    finally:
        daemon.stop()


with TemporaryDirectory() as directory:
    resolved_dir = str(Path(directory).resolve())
    verify_folder_autobackup_and_search(resolved_dir)
    verify_cli_recovery_commands(resolved_dir)

print("Auto folder backups, FTS5 offline search, vault health/pruning, and SSD disaster recovery passed.")
