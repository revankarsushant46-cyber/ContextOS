"""Test Mac routing without launching GUI apps. Run under either OS."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys
from http_bridge import ContextOS
import contextos
import mac_desktop


with TemporaryDirectory() as tmp, patch.object(contextos, "MAC", True):
    root = Path(tmp).resolve()
    viewer = root / "Test App.app"
    (viewer / "Contents").mkdir(parents=True)
    (viewer / "Contents/Info.plist").touch()
    doc = root / "Research notes.pdf"
    doc.write_bytes(b"%PDF example")
    app = ContextOS(root / "workspaces.json", "http://127.0.0.1:8765")
    body = {"workspace": app.projects[0]["id"]}
    assert app.view()["platform"] == "darwin"
    with patch("mac_desktop.query", return_value=[{"path": str(viewer), "app": "Test App", "title": "private"}]):
        rows = app.dispatch("windows", body)["windows"]
        assert len(rows) == 1 and "title" not in rows[0]
    with patch("mac_desktop.pick", side_effect=[str(viewer), str(doc), str(root), ""]):
        assert app.dispatch("pick-application", body)["name"] == "Test App"
        assert app.dispatch("pick-document", body)["target"] == str(doc)
        assert app.dispatch("pick-folder", body)["target"] == str(root)
        assert not app.dispatch("pick-folder", body)["selected"]
    with patch("mac_desktop.subprocess.run") as run:
        for kind, path, args in [
            ("application", viewer, []), ("terminal", root, ["-a", "Terminal"]),
            ("explorer", root, []), ("editor", root, ["-a", "Visual Studio Code"]),
            ("pdf", doc, ["-a", str(viewer)]),
        ]:
            item = contextos.clean_resource({"kind": kind, "target": str(path), "name": "Test",
                                             "priority": 10, "viewer": str(viewer) if kind == "pdf" else ""})
            assert contextos.check_resource(item)[0] == "Ready"
            contextos.launch(item)
            assert run.call_args.args[0] == ["/usr/bin/open", *args, str(path)]
        app.dispatch("vault-folder", body)
        assert run.call_args.args[0] == ["/usr/bin/open", str(app.vault.exports.resolve())]
    try:
        contextos.clean_resource({"kind": "application", "target": str(root), "name": "Bad", "priority": 10})
        raise AssertionError("Ordinary directory accepted as app")
    except contextos.UserError:
        pass
if sys.platform == "darwin":
    assert isinstance(mac_desktop.MacDesktop().open_windows(), list)
print("Mac picker, app selection, restore routing and recovered folder checks passed.")
