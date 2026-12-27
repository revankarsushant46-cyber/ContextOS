"""Exercise opt-in backups with synthetic files and a shortened clock."""
from pathlib import Path
from tempfile import TemporaryDirectory
from datetime import datetime, timedelta, timezone
from http_bridge import ContextOS
from contextos import resource, UserError


with TemporaryDirectory() as tmp:
    root = Path(tmp)
    app = ContextOS(root / "state.json", "http://127.0.0.1:8765")
    project = app.projects[0]
    source = root / "notes.txt"
    source.write_text("first", encoding="utf8")
    item = resource("editor-file", "Notes", str(source), 80)
    project["resources"].append(item)
    base = {"workspace": project["id"]}
    settings = base | {"auto": True, "minutes": 1, "backup_files": {item["id"]: str(source)}}
    try:
        app.dispatch("settings", settings | {"backup_files": {item["id"]: str(root / "other.txt")}})
        raise AssertionError("Unexpected path accepted")
    except UserError:
        pass
    app.dispatch("settings", settings)

    def flush():
        with app.lock:
            app.auto_attempts.clear()
            app.check_automatic_save(project, project["settings"], datetime.now(timezone.utc) + timedelta(minutes=2), 100)
        app.queue.join()

    flush()
    first = project["snapshots"][-1]
    assert first["source"] == "Automatic" and list(first["vault"]) == [item["id"]]
    source.touch()
    project["dirty_since"] = first["at"]
    flush()
    assert project["snapshots"][-1] is first
    app.background_tick()
    assert not project.get("dirty_since")
    source.write_text("second version", encoding="utf8")
    app.background_tick()
    assert project.get("dirty_since")
    flush()
    second = project["snapshots"][-1]
    assert second["at"] != first["at"]
    assert second["reason"] == "Selected file changed" and second["changes"]["changed"] == 1
    for version, expected in [(first, "first"), (second, "second version")]:
        copy = app.dispatch("vault-copy", base | {"id": item["id"], "at": version["at"], "role": "copy"})
        assert Path(copy["path"]).read_text(encoding="utf8") == expected
    app.dispatch("edit", base | item | {"target": str(root / "different.txt")})
    flush()
    assert not project["snapshots"][-1].get("vault")
    app.dispatch("settings", settings | {"auto": False, "backup_files": {}})
    assert not project["settings"].get("backup_files")
    print("Selected files, changes, recovery, unchanged files and path isolation passed.")
