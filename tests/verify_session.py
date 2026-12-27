"""Terminal-only session tests using temporary data and mocked OS launches."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
from urllib.request import Request, urlopen

from http_bridge import ROOT, ContextOS
from contextos import UserError


def wait_run(app, run):
    deadline = time.monotonic() + 6
    while time.monotonic() < deadline:
        if app.restores[run["id"]]["status"] == "Complete":
            return
        time.sleep(.03)
    raise AssertionError("Restore did not finish")


def reject(app, data):
    try:
        app.dispatch("resume-session", data)
    except UserError:
        return
    raise AssertionError("Invalid resume accepted")


def boot(path):
    app = ContextOS(path, "http://127.0.0.1:8765")
    app.begin_session()
    return app


def crash(path):
    process = subprocess.Popen([sys.executable, "-B", str(ROOT / "contextos.py"), "--port", "0",
                                "--data", str(path)], stdout=subprocess.PIPE, text=True)
    try:
        origin = process.stdout.readline().split(" at ")[1].split(". Press")[0]
        def api(route, body=None):
            req = Request(origin + "/api/" + route, json.dumps(body).encode() if body else None,
                          {"Content-Type": "application/json", "Origin": origin})
            with urlopen(req, timeout=5) as response:
                return json.load(response)
        view = api("state")
        assert not view["session"]["recovery"]
        ws = view["projects"][0]
        pos = {"workspace": ws["id"], "tab": "compare", "before": ws["snapshots"][1]["at"],
               "after": ws["snapshots"][0]["at"], "selected": ws["snapshots"][1]["at"]}
        api("session-position", pos)
        api("add", {"workspace": ws["id"], "kind": "tab", "name": "Persisted",
                    "target": "https://example.com/", "priority": 9})
        return pos
    finally:
        process.kill()
        process.wait(timeout=5)


with TemporaryDirectory() as tmp, patch("contextos.launch") as launch:
    path = Path(tmp) / "test.json"
    pos = crash(path)
    app = boot(path)
    session = app.session_view()
    assert session["position"] == pos and session["recovery"]
    assert app.projects[0]["resources"][-1]["name"] == "Persisted"
    launch.assert_not_called()
    request = {"workspace": pos["workspace"], "recovery": session["recovery"]}
    reject(app, request | {"revision": "stale"})
    revision = app.view()["projects"][0]["revision"]
    run = app.dispatch("resume-session", request | {"revision": revision})
    wait_run(app, run)
    assert launch.call_count == len(app.projects[0]["resources"]) and run["at"] is None
    reject(app, request | {"revision": revision})
    app.end_session()
    app = boot(path)
    assert not app.session_view()["recovery"] and app.session_view()["position"] == pos
    launch.reset_mock()
    # Simulate process loss while an offline launch is in progress.
    saved = app.projects[0]["snapshots"][0]
    with patch("contextos.Thread.start"):
        run = app.dispatch("restore", {"workspace": pos["workspace"], "at": saved["at"], "offline": True})
    first = max(saved["resources"], key=lambda row: row["priority"])
    pending = [r["id"] for r in saved["resources"] if r["id"] != first["id"]]
    with patch("contextos.launch", side_effect=SystemExit):
        try:
            app.restore_worker(run, saved["resources"], {})
        except SystemExit:
            pass
        else:
            raise AssertionError("Expected an interrupted launch")
    app = boot(path)
    session = app.session_view()
    assert session["restore"]["uncertain"] == first["id"]
    launch.assert_not_called()
    request["recovery"] = session["recovery"]
    reject(app, request | {"workspace": app.projects[1]["id"]})
    resumed = app.dispatch("resume-session", request)
    wait_run(app, resumed)
    assert resumed["offline"] and resumed["targets"] == pending and resumed["at"] == saved["at"]
    assert all(call.args[0]["kind"] != "tab" for call in launch.call_args_list)
    assert all(call.args[0]["id"] in pending for call in launch.call_args_list)
    assert not app.session_view()["recovery"]
    app = boot(path)
    request["recovery"] = app.session_view()["recovery"]
    app.dispatch("dismiss-session", request)
    reject(app, request)
    app.end_session()
    assert not boot(path).session_view()["recovery"]
    print("Abrupt helper exit, view, edits, consent, crash resume, offline mode, stale tokens and clean restart passed.")
