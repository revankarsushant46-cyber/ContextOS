"""Smart ranking, queued saves and manual checkpoints with no external calls."""
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from http_bridge import ContextOS
from contextos import resource, timestamp

with TemporaryDirectory() as tmp:
    path = Path(tmp) / "state.json"
    app = ContextOS(path, "http://127.0.0.1:8765")
    project = app.projects[0]
    base = {"workspace": project["id"]}
    locked = resource("tab", "Locked", "https://example.org/", 80)
    other = resource("tab", "Scored", "https://example.com/", 50)
    project["resources"] = [locked, other]
    app.dispatch("edit", base | locked | {"priority_locked": True})
    app.dispatch("settings", base | {"provider": "nvidia", "model": "", "minutes": 5})
    project["activity"] = [{"resource": r["id"], "last": timestamp(datetime.now(timezone.utc)), "seconds": 90}
                           for r in (locked, other)]
    history = project["snapshots"]
    initial = len(history)

    def queue(automatic=True):
        with app.lock:
            return app.enqueue(project, {"name": "Check"}, automatic)["id"]

    with patch("activity.nvidia_scores", side_effect=OSError) as scorer:
        first, second = queue(), queue()
        app.queue.join()
        assert scorer.call_args.args[1] == [{"kind": "tab", "manual": 50, "seconds": 90, "visits": 1}]
        assert len(history) == initial + 1 and app.jobs[second]["reused"]
        assert app.jobs[first]["at"] == app.jobs[second]["at"]
        saved = history[-1]
        assert saved["ranking"] == "Activity rules (model unavailable)"
        assert saved["resources"][0]["priority"] == 80 and saved["resources"][0]["priority_locked"]
        assert saved["resources"][1]["priority"] == 55
        assert saved["resources"][1]["signals"] == {"seconds": 90, "visits": 1}
        assert saved["reason"] == "Workspace edited"
        project["activity"][1]["seconds"] += 1
        queue()
        app.queue.join()
        assert len(history) == initial + 1
        project["activity"][1]["seconds"] += 30
        queue()
        app.queue.join()
        assert len(history) == initial + 2 and history[-1]["changes"]["changed"] == 1

    app.dispatch("load", base | {"at": saved["at"]})
    assert project["resources"][0]["priority_locked"] and project["resources"][1] == other
    queue(False)
    queue(False)
    app.queue.join()
    assert len(history) == initial + 4 and history[-1]["at"] > history[-2]["at"]
    assert not any(history[-1]["changes"].values())
    assert ContextOS(path, "http://127.0.0.1:8765").projects[0]["snapshots"] == history
    print("Priority lock, filtered model input, fallback, automatic dedup and manual history passed.")
