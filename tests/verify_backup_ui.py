"""Headless local checks for the vault controls with disposable data."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from http_bridge import ContextOS, ROOT
from contextos import Handler, ThreadingHTTPServer, resource

sys.path.insert(0, str(ROOT / ".capture"))
from playwright.sync_api import sync_playwright

with TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
    origin = f"http://127.0.0.1:{server.server_port}"
    root = Path(tmp)
    folder = root / "project"
    folder.mkdir()
    (folder / "report.md").write_text("A private test")
    app = server.app = ContextOS(root / "state" / "workspaces.json", origin)
    app.projects[0]["resources"] = [resource("editor", "Study project", str(folder), 80)]
    Thread(target=server.serve_forever, daemon=True).start()
    with sync_playwright() as engine:
        browser = engine.chromium.launch(channel="chrome", args=["--disable-gpu"])
        page = browser.new_page(viewport={"width": 1180, "height": 830})
        page.set_default_timeout(6500)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(origin)
        submit = page.locator('#dialog button[type="submit"]')

        def click(action):
            page.locator(f'[data-action="{action}"]').first.click()

        def password():
            for field in page.locator('#dialog input[type="password"]').all():
                field.fill("only for a test")
            submit.click()

        page.locator(".resource-row .actions-menu summary").first.click()
        click("edit")
        page.locator("#dialog input[name=priority_locked]").check()
        submit.click()
        page.locator('[aria-label="Locked priority 80"]').wait_for()
        click("save")
        page.locator('#dialog input[name=name]').fill("First")
        page.locator("#dialog .select-trigger").click()
        page.get_by_role("option", name="Study project", exact=True).click()
        submit.click()
        page.locator(".snapshot.selected", has_text="1/1 offline").wait_for()
        page.locator('[data-tab="timeline"]').click()
        page.locator(".timeline-meta", has_text="Manual checkpoint").first.wait_for()
        page.locator('.timeline-node [data-action="inspect-snapshot"]').first.click()
        page.get_by_text("Priority locked at 80").wait_for()
        click("close")
        page.locator('[data-tab="workspace"]').click()
        click("vault")
        click("vault-history")
        page.locator("#dialog .select-trigger").click()
        page.get_by_role("option", name="report.md", exact=True).click()
        click("version-save")
        page.get_by_text("Saved a separate copy at", exact=False).wait_for()
        assert any((root / "state/Recovered").glob("*/report.md"))
        click("back-to-vault")
        click("vault-transfer")
        password()
        page.get_by_text("Transfer ready", exact=True).wait_for()
        pack = next((root / "state/Recovered").glob("*.ctxpack"))
        click("close")
        click("protection")
        password()
        page.locator('[data-action="protection"]', has_text="Lock vault").wait_for()
        click("protection")
        submit.click()
        page.locator('[data-action="protection"]', has_text="Unlock vault").wait_for()
        click("protection")
        password()
        page.locator('[data-action="protection"]', has_text="Lock vault").wait_for()
        click("new-project")
        click("transfer-in")
        page.locator('#dialog input[name=name]').fill("Portable test")
        page.locator('#dialog input[name=target]').fill(str(pack))
        password()
        page.locator("h1", has_text="Portable test").wait_for()
        page.set_viewport_size({"width": 380, "height": 760})
        click("vault")
        page.locator(".vault-list").wait_for()
        assert page.locator("dialog").evaluate("(d) => d.scrollWidth <= d.clientWidth")
        assert not errors, errors
        browser.close()
    server.shutdown()
print("Project save, single version export, encrypted transfer, lock, unlock and narrow layout passed.")
