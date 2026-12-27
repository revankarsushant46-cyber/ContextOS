"""End-to-end local backups with synthetic projects. No real apps or network."""
from pathlib import Path
import json
import time
from tempfile import TemporaryDirectory
from unittest.mock import patch
from http_bridge import ContextOS
from contextos import UserError, resource
from backups import safe_relative, VaultError

ORIGIN = "http://127.0.0.1:8765"


def reject(route, **values):
    try:
        call(route, **values)
    except UserError:
        return
    raise AssertionError("Expected rejection for " + route)


def call(route, **values):
    return app.dispatch(route, dict(workspace=wid, **values))


def save():
    job = call("save", name="Project", archive=[rid])
    app.queue.join()
    saved = app.jobs[job["id"]]
    assert saved["status"] == "Saved", saved
    return saved["at"]


with TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    path = root / "state" / "test.json"
    repo = root / "Project"
    src = repo / "src"
    src.mkdir(parents=True)
    (repo / "empty").mkdir()
    (repo / ".git").mkdir()
    (repo / ".env.local").write_text("private environment")
    (repo / ".git" / "config").write_text("private remote")
    (repo / "private.key").write_text("private token")
    (src / "main.py").write_text("original value")
    (repo / "notes.txt").write_text("shared file")
    try:
        (repo / "link.txt").symlink_to(repo / "private.key")
    except OSError:
        pass
    app = ContextOS(path, ORIGIN)
    ws = app.projects[0]
    wid = ws["id"]
    folder = resource("editor", "Demo", str(repo), 50)
    rid = folder["id"]
    terminal = resource("terminal", "Shell", str(src), 100)
    code = resource("editor-file", "Source", str(src / "main.py"), 80)
    ws["resources"] = [folder, terminal, code]
    app.editor_focus({"client": "c" * 32, "tabs": [{"target": code["target"], "cursor": [7, 3]}]})
    a = save()
    assert ws["snapshots"][-1]["resources"][-1]["cursor"] == [7, 3]
    entry = ws["snapshots"][-1]["vault"][rid]
    assert entry["files"] == 2 and entry["skipped"] >= 3, entry
    assert app.vault.stats()["unique"] == 3
    (src / "main.py").write_text("second version")
    b = save()
    assert app.vault.stats()["unique"] == 5
    assert app.vault.stats()["saved"] >= len("shared file")
    assert call("compare", before=a, after=b)["changed"][0]["content"]
    assert len(call("vault-history", id=rid, member="src/main.py")["versions"]) == 2
    reject("vault-copy", at=a, id=rid, member="../outside", role="copy")
    for name in ("../foo", "/foo", "a//b", "C:/file", "CON.txt", "src\\x.txt"):
        try:
            safe_relative(name)
        except VaultError:
            continue
        raise AssertionError(name)
    key = "test only long phrase"
    reject("vault-protect", mode="enable", password="short")
    call("vault-protect", mode="enable", password=key)
    assert all(b"original value" not in (app.vault.root / d).read_bytes() for d in app.vault.sizes)
    assert key not in path.read_text() and 'private token' not in path.read_text()
    app = ContextOS(path, ORIGIN)
    assert app.vault.protection.locked
    reject("vault-copy", id=rid, role="copy", at=a)
    reject("vault-protect", mode="unlock", password="incorrect passphrase")
    reject("teleport", at=a, offline=True)
    call("vault-protect", mode="unlock", password=key)
    assert app.vault.protection.key is not None
    single = call("vault-copy", at=a, id=rid, role="copy", member="src/main.py")
    assert Path(single["path"]).read_text() == "original value"
    (src / "main.py").unlink()
    with patch("contextos.launch") as launch:
        run = call("restore", at=a, offline=True)
        live = app.restores[run["id"]]
        deadline = time.monotonic() + 6
        while live["status"] == "Running" and time.monotonic() < deadline:
            time.sleep(.05)
        assert [r["outcome"] for r in live["steps"]] == ["Recovered"] * 3, live
        term, file, project = [Path(c.args[0]["target"]) for c in launch.call_args_list]
        assert file.parent == term == project / "src"
        assert (project / "empty").is_dir() and file.read_text() == "original value"
        assert not (project / "link.txt").exists() and not (project / ".env.local").exists()
    pack = call("vault-export", at=b, password=key)
    assert pack["count"] == 1
    contents = Path(pack["path"]).read_bytes()
    assert b"src/main.py" not in contents and b"second version" not in contents
    app = ContextOS(root / "second" / "copy.json", ORIGIN)
    wid = app.projects[0]["id"]
    reject("vault-import", target=pack["path"], password="incorrect passphrase", name="Transfer")
    with patch("contextos.launch") as launch:
        result = call("vault-import", target=pack["path"], password=key, name="Transfer")
        launch.assert_not_called()
    imported = app.find_project(result["id"])
    new_root = Path(imported["resources"][0]["target"])
    assert (new_root / "src/main.py").read_text() == "second version"
    assert len(imported["resources"]) == 3 and not imported.get("activity")
    assert Path(imported["resources"][1]["target"]) == new_root / "src"
    assert imported["resources"][2]["cursor"] == [7, 3]
    bad = root / "damaged.ctxpack"
    bad.write_bytes(contents[:30])
    reject("vault-import", target=str(bad), password=key, name="Damaged")
    assert len(app.projects) == 3
    assert app.vault.stats()["unique"] == 3
    print("Folder deduplication, exclusions, file history, cursor, lock, offline restore and portable import passed.")
