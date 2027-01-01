"""Verify Milestone 4: setup diagnostics, isolated demo reset, portable transfer, and unified lab."""

from copy import deepcopy
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from http_bridge import ContextOS, exchange

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8765"
TARGET_BASE = "http://127.0.0.1:9911"


def call(app, origin, method, route, data=None, expected=200):
    payload = b"" if data is None else json.dumps(data).encode("utf-8")
    headers = {
        "Host": origin.removeprefix("http://"),
        "Origin": origin,
        "Content-Type": "application/json",
        "Content-Length": str(len(payload)),
    }
    status, _, raw = exchange(app, method, route, headers, payload)
    assert status == expected, f"{route} returned {status}: {raw}"
    return json.loads(raw)


def verify_setup_and_demo(root):
    app = ContextOS(Path(root) / "state.json", BASE)
    vigilant = app.projects[0]
    personal_before = deepcopy(app.projects)

    # Ensure pairing key exists, then verify setup-check never leaks its value.
    token = call(app, BASE, "POST", "/api/pairing", {"workspace": vigilant["id"]})["key"]
    report = call(app, BASE, "POST", "/api/setup-check", {})
    assert token not in json.dumps(report)
    ids = {row["id"] for row in report["checks"]}
    assert {"helper", "python", "viewer", "editor", "terminal", "extensions", "demo"} <= ids
    assert report["summary"]["total"] == len(report["checks"])

    # Demo reset requires explicit confirmation and isolates changes from personal workspaces.
    call(app, BASE, "POST", "/api/reset-demo", {}, expected=400)
    created = call(app, BASE, "POST", "/api/reset-demo", {"confirm": True})
    assert created["replaced"] is False
    demo_id = created["id"]
    assert demo_id not in {p["id"] for p in personal_before}
    assert app.projects[:len(personal_before)] == personal_before

    # Modify the isolated demo workspace, then reset it again — personal workspaces stay untouched.
    demo_ws = next(p for p in app.projects if p["id"] == demo_id)
    call(app, BASE, "POST", "/api/add", {
        "workspace": demo_id, "kind": "tab", "name": "Scratch",
        "target": "https://example.org/scratch", "priority": 20,
    })
    assert len(demo_ws["resources"]) == 7
    reset = call(app, BASE, "POST", "/api/reset-demo", {"confirm": True})
    assert reset["replaced"] is True and reset["id"] == demo_id
    demo_ws = next(p for p in app.projects if p["id"] == demo_id)
    assert len(demo_ws["resources"]) == 6 and len(demo_ws["snapshots"]) == 2
    assert app.projects[:len(personal_before)] == personal_before


def verify_portable_transfer(root):
    source_app = ContextOS(Path(root) / "source.json", BASE)
    vigilant = source_app.projects[0]
    ws_id = vigilant["id"]

    # Add sensitive-like metadata that must NEVER appear in the export bundle.
    source_app.pairing_key(create=True)
    secret_value = "nvapi-" + "x" * 32
    vigilant["activity"] = [{"resource": vigilant["resources"][0]["id"], "name": "Private",
                             "kind": "editor", "source": "Windows", "start": "2027-01-01T00:00:00Z",
                             "last": "2027-01-01T00:05:00Z", "seconds": 300}]
    vigilant["settings"] = {"track": True, "auto": True, "model": "local-test", "provider": "rules"}
    call(source_app, BASE, "POST", "/api/add", {
        "workspace": ws_id, "kind": "tab", "name": "External docs",
        "target": "https://docs.python.org/3/", "priority": 40,
    })
    # Also add an outside-root absolute resource to verify it appears in absolute_paths review.
    outside_file = Path(root) / "outside.pdf"
    outside_file.write_bytes(b"%PDF-1.4\n")
    call(source_app, BASE, "POST", "/api/add", {
        "workspace": ws_id, "kind": "pdf", "name": "Outside PDF",
        "target": str(outside_file), "priority": 15,
    })

    # Export using the bundled demo folder as project_root.
    demo_root = ROOT / "demo"
    exported = call(source_app, BASE, "POST", "/api/export-workspace-preview", {
        "workspace": ws_id, "project_root": str(demo_root),
    })
    blob_text = json.dumps(exported["bundle"])
    assert "activity" not in exported["bundle"]["workspace"]
    assert "settings" not in exported["bundle"]["workspace"]
    assert "pairing" not in blob_text.lower()
    assert secret_value not in blob_text
    assert "DSA Lab" not in blob_text
    assert {row["relative"] for row in exported["relative_paths"]} == {"vigilant", "vigilant-brief.pdf"}
    assert any(row["target"] == str(outside_file) for row in exported["absolute_paths"])
    assert any(row["target"] == "https://docs.python.org/3/" and not row["demo"] for row in exported["urls"])
    assert any(row["demo"] for row in exported["urls"])

    # Simulate a second machine with a different origin and relocated demo root.
    relocated = Path(root) / "second-laptop-demo"
    shutil.copytree(demo_root, relocated)
    dest_app = ContextOS(Path(root) / "dest.json", TARGET_BASE)

    # Reject path traversal, invalid format, unconfirmed root, and missing root directory.
    bad_traversal = deepcopy(exported["bundle"])
    bad_traversal["workspace"]["resources"][0]["target"] = "../escape"
    call(dest_app, TARGET_BASE, "POST", "/api/import-workspace-preview", {"bundle": bad_traversal}, expected=400)
    call(dest_app, TARGET_BASE, "POST", "/api/import-workspace-preview", {"bundle": {"format": "wrong"}}, expected=400)
    call(dest_app, TARGET_BASE, "POST", "/api/import-workspace", {
        "bundle": exported["bundle"], "name": "Vigilant Ported",
        "project_root": str(relocated), "confirm_root": False,
    }, expected=400)
    call(dest_app, TARGET_BASE, "POST", "/api/import-workspace", {
        "bundle": exported["bundle"], "name": "Vigilant Ported",
        "project_root": str(Path(root) / "does-not-exist"), "confirm_root": True,
    }, expected=400)

    preview = call(dest_app, TARGET_BASE, "POST", "/api/import-workspace-preview", {"bundle": exported["bundle"]})
    assert preview["needs_root"] is True and preview["snapshot_count"] == 2

    imported = call(dest_app, TARGET_BASE, "POST", "/api/import-workspace", {
        "bundle": exported["bundle"], "name": "Vigilant Ported",
        "project_root": str(relocated), "confirm_root": True,
    })
    new_ws_id = imported["id"]
    new_ws = next(p for p in dest_app.view()["projects"] if p["id"] == new_ws_id)
    newer, older = new_ws["snapshots"]

    # ROADMAP Milestone 4 acceptance check:
    # 1 added tab, 5 unchanged resources, priorities 100, 90, 65, 55, 45, 30.
    diff = call(dest_app, TARGET_BASE, "POST", "/api/compare", {
        "workspace": new_ws_id, "before": older["at"], "after": newer["at"],
    })
    assert [item["name"] for item in diff["added"]] == ["Release notes"]
    assert diff["unchanged"] == 5 and not diff["removed"] and not diff["changed"]
    assert all(item["target"].startswith(str(relocated)) for item in diff["after"]["resources"]
               if item["kind"] in {"editor", "pdf"})
    assert all(item["target"].startswith(TARGET_BASE + "/demo/") for item in diff["after"]["resources"]
               if item["kind"] == "tab")

    trace = call(dest_app, TARGET_BASE, "POST", "/api/restore-trace", {"workspace": new_ws_id, "at": newer["at"]})
    assert [trace["resources"][frame[0]]["priority"] for frame in trace["frames"]] == [100, 90, 65, 55, 45, 30]


def verify_unified_lab(root):
    app = ContextOS(Path(root) / "lab.json", BASE)
    vigilant, empty_lab = app.projects[0], app.projects[1]

    # Empty-snapshot workspace still returns live tree, hash table, stacks, and FIFO queue.
    empty_state = call(app, BASE, "POST", "/api/lab-state", {"workspace": empty_lab["id"]})
    assert empty_state["avl"]["total_snapshots"] == 0
    assert empty_state["heap"]["frames"] == []
    assert empty_state["tree"]["name"] == empty_lab["name"]

    # Duplicate probe checks real resource_key() without mutating workspace.
    dup = call(app, BASE, "POST", "/api/lab-state", {
        "workspace": vigilant["id"],
        "candidate": {"kind": "tab", "name": "Dup", "target": f"{BASE}/demo/dashboard"},
    })
    assert dup["hash_table"]["check"]["duplicate"] is True
    unique = call(app, BASE, "POST", "/api/lab-state", {
        "workspace": vigilant["id"],
        "candidate": {"kind": "tab", "name": "New", "target": "https://example.net/fresh"},
    })
    assert unique["hash_table"]["check"]["duplicate"] is False

    # Undo/redo stacks and FIFO save queue show real helper state.
    call(app, BASE, "POST", "/api/add", {
        "workspace": vigilant["id"], "kind": "tab", "name": "Lab check",
        "target": "https://example.net/lab-check", "priority": 50,
    })
    call(app, BASE, "POST", "/api/undo", {"workspace": vigilant["id"]})
    call(app, BASE, "POST", "/api/save", {"workspace": vigilant["id"], "name": "Lab checkpoint"})
    app.queue.join()

    full = call(app, BASE, "POST", "/api/lab-state", {"workspace": vigilant["id"]})
    assert full["stacks"]["redo_depth"] == 1
    assert full["fifo"]["recent"][0]["name"] == "Lab checkpoint"
    assert full["fifo"]["recent"][0]["status"] == "Saved"
    assert full["avl"]["tree_height"] >= 2 and full["avl"]["visited"] >= 1
    assert [full["heap"]["resources"][frame[0]]["priority"] for frame in full["heap"]["frames"]] == [100, 90, 65, 55, 45, 30]


with TemporaryDirectory() as directory:
    resolved_dir = str(Path(directory).resolve())
    verify_setup_and_demo(resolved_dir)
    verify_portable_transfer(resolved_dir)
    verify_unified_lab(resolved_dir)

print("Setup check, isolated demo reset, portable workspace transfer, and unified Restore lab passed.")
