"""Repair missing working paths without rewriting history or launching apps."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from http_bridge import ContextOS
from contextos import SnapshotUnavailable, UserError, resource


def reject(app, data):
    try:
        app.dispatch("relink", data)
    except UserError:
        return
    raise AssertionError("An invalid repair was accepted")


with TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    app = ContextOS(root / "state.json", "http://127.0.0.1:8765")
    ws = app.projects[0]
    base = {"workspace": ws["id"]}
    original = root / "notes.pdf"
    original.write_bytes(b"%PDF old")
    doc = resource("pdf", "My notes", str(original), 70)
    other = root / "other.pdf"
    other.write_bytes(b"%PDF other")
    ws["resources"] = [doc, resource("pdf", "Other", str(other), 20)]
    job = app.dispatch("save", base | {"name": "Before move", "archive": [doc["id"]]})
    app.queue.join()
    at = app.jobs[job["id"]]["at"]
    before = deepcopy(ws["snapshots"])
    moved = root / "new notes.pdf"
    body = base | {"id": doc["id"], "at": at, "target": str(moved)}
    reject(app, body | {"target": str(other)})
    original.rename(moved)
    wrong = root / "notes.docx"
    wrong.touch()
    for target in (original, wrong, other, root):
        reject(app, body | {"target": str(target)})
    assert not ws["undo"]
    with patch.object(app, "persist", side_effect=OSError):
        try:
            app.dispatch("relink", body)
        except OSError:
            pass
        else:
            raise AssertionError("Expected persistence failure")
    assert ws["resources"][0] == doc and not ws["undo"]
    app.dispatch("relink", body)
    assert ws["resources"][0] == doc | {"target": str(moved)}
    reject(app, body)
    app.dispatch("undo", base)
    assert ws["resources"][0] == doc
    app.dispatch("redo", base)
    assert ws["resources"][0]["target"] == str(moved)
    assert ws["snapshots"] == before
    app = ContextOS(app.data_path, app.origin)
    ws = app.projects[0]
    assert ws["resources"][0]["target"] == str(moved)
    assert ws["snapshots"] == before
    copy = app.dispatch("vault-copy", body | {"role": "copy"})
    assert Path(copy["path"]).read_bytes() == b"%PDF old"
    app.dispatch("remove", base | {"id": doc["id"]})
    reject(app, body)
    app.dispatch("relink", body | {"add": True})
    assert ws["resources"][-1]["id"] == doc["id"]
    for route in ("teleport", "restore", "load"):
        try:
            app.dispatch(route, base | {"at": "missing"})
        except SnapshotUnavailable as error:
            assert error.latest == {"at": at, "name": "Before move", "count": 2}
        else:
            raise AssertionError("Unexpected automatic fallback")
    assert not app.restores and ws["snapshots"] == before
    with patch("contextos.MAC", True), patch("mac_desktop.pick", return_value=str(moved)):
        assert app.dispatch("pick-editor-file", base)["target"] == str(moved)
print("Relink validation, rollback, undo, redo, restart, vault and missing snapshot checks passed.")
