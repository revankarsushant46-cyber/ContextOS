"""Browser regression for a moved document and a stale snapshot selection."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
import sys

from http_bridge import ContextOS, ROOT
from contextos import Handler, ThreadingHTTPServer, SnapshotIndex

sys.path.insert(0, str(ROOT / ".capture"))
from playwright.sync_api import sync_playwright

with TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
    root = Path(tmp).resolve()
    origin = f"http://127.0.0.1:{server.server_port}"
    app = server.app = ContextOS(root / "state.json", origin)
    project = app.projects[0]
    old = root / "old path.pdf"
    moved = root / "new path.pdf"
    moved.write_bytes(b"%PDF new")
    latest = project["snapshots"][-1]
    for rows in (project["resources"], latest["resources"]):
        next(row for row in rows if row["kind"] == "pdf")["target"] = str(old)
    Thread(target=server.serve_forever, daemon=True).start()
    with sync_playwright() as engine, patch("contextos.launch") as launch, \
            patch("contextos.pick_document", return_value=str(moved)), \
            patch("mac_desktop.pick", return_value=str(moved)):
        browser = engine.chromium.launch(channel="chrome", args=["--disable-gpu"])
        page = browser.new_page(viewport={"width": 1250, "height": 800})
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(origin)

        def click(name):
            page.locator(f'[data-action="{name}"]').first.click()

        submit = page.locator('#dialog button[type="submit"]')
        click("preview")
        click("locate")
        page.set_viewport_size({"width": 380, "height": 770})
        assert page.locator("#dialog").evaluate("d => d.scrollWidth <= d.clientWidth")
        submit.click()
        page.locator(".form-error").wait_for()
        click("browse-replacement")
        page.wait_for_function("p => document.querySelector('#dialog [name=target]').value === p", arg=str(moved))
        submit.click()
        page.locator('[data-action="open-current"]').wait_for()
        launch.assert_not_called()
        click("open-current")
        page.wait_for_load_state("networkidle")
        launch.assert_called_once()
        assert launch.call_args.args[0]["target"] == str(moved)
        page.set_viewport_size({"width": 1250, "height": 800})
        click("undo")
        page.locator('[data-action="locate"]').wait_for()
        click("redo")
        page.locator('[data-action="open-current"]').wait_for()
        with app.lock:
            # Simulate a helper restart with an older saved state while this tab is open.
            project["snapshots"].pop()
            remaining = project["snapshots"][0]
            index = app.indices[project["id"]] = SnapshotIndex()
            index.insert(remaining["at"], remaining)
        click("preview")
        page.get_by_role("heading", name="Snapshot unavailable").wait_for()
        assert remaining["name"] in page.locator("#dialog").inner_text()
        click("close")
        assert len(app.restores) == 1
        click("preview")
        page.get_by_role("heading", name="Snapshot unavailable").wait_for()
        app.dispatch("save", {"workspace": project["id"], "name": "Newer than confirmation"})
        app.queue.join()
        submit.click()
        page.locator(".lookup-note", has_text=remaining["name"]).wait_for()
        assert list(app.restores.values())[-1]["at"] == remaining["at"]
        assert launch.call_count == 1 and not errors, errors
        browser.close()
    server.shutdown()
print("Repair dialog, narrow layout, single launch, undo/redo and timestamp confirmation passed.")
