"""Run with --web to exercise the optional browser worker on the bundled demo."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

from http_bridge import ContextOS
from contextos import UserError, resource
from vault import MIB, Vault, VaultError, stage_file
from capture_page import Reader, public_html


ORIGIN = "http://127.0.0.1:8765"


def save(app, project, ids):
    job = app.dispatch("save", {"workspace": project["id"], "name": "Offline", "archive": ids, "layout": True})
    app.queue.join()
    result = app.jobs[job["id"]]
    assert result["status"] == "Saved", result
    return result


def check_versions(folder):
    app = ContextOS(folder / "projects.json", ORIGIN)
    project = app.projects[0]
    source = folder / "report.pdf"
    source.write_bytes(b"PDF version one")
    doc = resource("pdf", "Report", str(source), 80)
    tab = resource("tab", "Remote", "https://example.com/", 100)
    project["resources"] = [doc, tab]
    first = save(app, project, [doc["id"]])
    second = save(app, project, [doc["id"]])
    assert first["archived"] == second["archived"] == 1
    assert app.vault.stats()["used"] == app.vault.stats()["saved"] == len(source.read_bytes())
    source.write_bytes(b"PDF version two")
    third = save(app, project, [doc["id"]])
    assert app.compare(project, {"before": first["at"], "after": third["at"]})["changed"][0]["content"]
    params = {"workspace": project["id"], "at": first["at"]}
    result = app.dispatch("vault-copy", params | {"id": doc["id"], "role": "copy"})
    assert Path(result["path"]).read_bytes() == b"PDF version one"
    assert source.read_bytes() == b"PDF version two"
    source.unlink()
    app = ContextOS(app.data_path, ORIGIN)
    with patch("contextos.launch") as launch:
        run = app.dispatch("restore", params | {"offline": True})
        live = app.restores[run["id"]]
        deadline = time.monotonic() + 5
        while live["status"] == "Running" and time.monotonic() < deadline:
            time.sleep(.02)
        assert [step["outcome"] for step in live["steps"]] == ["Skipped", "Recovered"]
        launch.assert_called_once()
        assert Path(launch.call_args.args[0]["target"]).read_bytes() == b"PDF version one"
        assert not source.exists()
        launch.reset_mock()
        app.dispatch("remove", {"workspace": project["id"], "id": doc["id"]})
        with patch("socket.create_connection", side_effect=AssertionError("Network used")), \
             patch("webbrowser.open", side_effect=AssertionError("Live tab requested")):
            jump = app.dispatch("teleport", params | {"offline": True})
            live = app.restores[jump["run"]["id"]]
            deadline = time.monotonic() + 5
            while live["status"] == "Running" and time.monotonic() < deadline:
                time.sleep(.02)
            assert live["offline"] and [step["outcome"] for step in live["steps"]] == ["Skipped", "Recovered"]
            assert Path(launch.call_args.args[0]["target"]).read_bytes() == b"PDF version one"
            launch.assert_called_once()
            assert len(app.projects[0]["resources"]) == 2
        app.dispatch("undo", {"workspace": project["id"]})
        assert len(app.projects[0]["resources"]) == 1
        app.dispatch("redo", {"workspace": project["id"]})
    project = app.projects[0]
    missing = save(app, project, [doc["id"]])
    assert not missing["archived"]
    assert app.dispatch("vault", params | {"at": missing["at"]})["rows"][1]["issue"]
    digest = project["snapshots"][-2]["vault"][doc["id"]]["assets"]["copy"]
    (app.vault.root / digest).write_bytes(b"corrupt")
    try:
        app.dispatch("vault-copy", params | {"at": third["at"], "id": doc["id"], "role": "copy"})
        raise AssertionError("Accepted corrupt content")
    except UserError:
        pass
    try:
        save(app, project, ["unknown"])
        raise AssertionError("Accepted an unknown resource")
    except UserError:
        pass
    app.dispatch("vault-limit", params | {"mib": 2})
    assert ContextOS(app.data_path, ORIGIN).vault.limit == 2 * MIB
    source.write_bytes(b"x" * (3 * MIB))
    assert not save(app, project, [doc["id"]])["archived"]
    assert app.vault.stats()["used"] <= 2 * MIB
    previous = len(project["snapshots"])
    source.write_bytes(b"rollback")
    original_stats = app.vault.stats()
    with patch.object(app, "persist", side_effect=OSError):
        failed = app.dispatch("save", params | {"name": "Failure", "archive": [doc["id"]]})
        app.queue.join()
        assert app.jobs[failed["id"]]["status"] == "Failed"
    assert len(project["snapshots"]) == previous and app.vault.stats() == original_stats
    assert save(app, project, [doc["id"]])["archived"] == 1


def check_lru(folder):
    v = Vault(folder / "lru.json", [])
    refs = []
    keys = []
    for i in range(4):
        file = folder / str(i)
        file.write_bytes(bytes([i]) * (300 * 1024))
        key = v.put(stage_file(file, folder))
        keys.append(key)
        role = "copy" if i == 3 else "preview"
        refs.append({"vault": {"resource": {"assets": {role: key}}}, "pinned": i == 2})
    v.reindex([{"snapshots": refs}])
    v.verified(keys[0])
    v.set_limit(1)
    assert set(v.sizes) == {keys[0], keys[2], keys[3]}
    try:
        v.make_room(MIB, MIB)
        raise AssertionError("Protected assets must survive quota pressure")
    except VaultError:
        assert len(v.sizes) == 3


def check_browser(folder):
    app = ContextOS(folder / "browser.json", ORIGIN)
    project = app.projects[0]
    tab = project["resources"][1]
    result = save(app, project, [tab["id"]])
    params = {"workspace": project["id"], "at": result["at"]}
    rows = app.dispatch("vault", params)["rows"]
    assert result["archived"] == 1, rows
    app.dispatch("vault-pin", params | {"pinned": True})
    assert app.vault.stats()["cache"] == 0
    app = ContextOS(app.data_path, ORIGIN)
    for role, marker in [("copy", b"%PDF"), ("layout", b"%PDF"), ("text", b"Vigilant"), ("preview", b"\x89PNG")]:
        result = app.dispatch("vault-copy", params | {"id": tab["id"], "role": role})
        assert marker in Path(result["path"]).read_bytes()
    print("Offline web PDF, screenshot, text and pin persistence passed.")


with TemporaryDirectory() as root:
    check_versions(Path(root))
    check_lru(Path(root))
    for host in ("127.0.0.1", "[::1]", "192.168.1.1"):
        try:
            public_html("https://" + host)
            raise AssertionError("Private address was accepted")
        except ValueError:
            pass
    html = Reader().article("<head><title>Test title</title></head><p>Hello</p><form>private</form><script>private</script>", "https://example.com")
    assert "Test title" in html and "Hello" in html and "private" not in html
    print("Deduplication, versions, restart, recovery, integrity, quota, LRU, rollback and privacy passed.")
    if "--web" in sys.argv:
        check_browser(Path(root))
