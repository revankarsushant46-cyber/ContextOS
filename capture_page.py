"""Short-lived, isolated Playwright worker for one explicitly selected public page."""
from html import escape
from html.parser import HTMLParser
import http.client
from ipaddress import ip_address
from pathlib import Path
import socket
import time
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent


def public_html(url):
    data, _, charset = fetch_public(url, {"text/html"}, 5 * 1024 * 1024, 10)
    return data.decode(charset or "utf-8", "replace")


def fetch_public(url, types, limit, timeout):
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.port not in (None, 443) or parts.username is not None:
        raise ValueError("Use a public HTTPS page.")
    host = parts.hostname.encode("idna").decode()
    addresses = [info[4][0] for info in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]
    if not addresses or any(not ip_address(addr).is_global or ip_address(addr).is_multicast for addr in addresses):
        raise ValueError("Only public addresses are supported.")
    # Connect to the checked address. Keep TLS certificate and SNI checks on the original host.
    connection = http.client.HTTPSConnection(host, timeout=timeout)
    connection._create_connection = lambda _, *a, **kw: socket.create_connection((addresses[0], 443), *a, **kw)
    try:
        connection.request("GET", parts.path or "/", headers={"Accept": ", ".join(sorted(types)), "User-Agent": "ContextOS/2"})
        response = connection.getresponse()
        if response.status != 200 or response.headers.get_content_type() not in types:
            raise ValueError("Use a direct link to a public HTML page.")
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("Page too large.")
        return data, response.headers.get_content_type(), response.headers.get_content_charset()
    finally:
        connection.close()


class Reader(HTMLParser):
    """Keep readable text only. Never forward third-party markup to the renderer."""
    skip = {"script", "style", "template", "noscript", "svg", "head", "form", "iframe"}
    blocks = {"p", "div", "br", "li", "pre", "section", "article", "tr", "h1", "h2", "h3", "h4"}

    def __init__(self):
        super().__init__()
        self.parts = []
        self.title = []
        self.in_title = False
        self.hidden = []

    def handle_starttag(self, tag, attrs):
        if tag == "title" and self.hidden in ([], ["head"]):
            self.in_title = True
        elif tag == "body" and self.hidden == ["head"]:
            self.hidden.clear()
        elif tag in self.skip:
            self.hidden.append(tag)
        elif not self.hidden and tag in self.blocks:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        elif self.hidden and self.hidden[-1] == tag:
            self.hidden.pop()
        elif not self.hidden and tag in self.blocks:
            self.parts.append("\n")

    def handle_data(self, data):
        if self.in_title:
            self.title.append(data)
        elif not self.hidden:
            self.parts.append(data)

    def article(self, html, url):
        self.feed(html)
        self.close()
        lines = [line.strip() for line in "".join(self.parts).splitlines() if line.strip()]
        if not lines:
            raise ValueError("No readable HTML text")
        title = "".join(self.title).strip()
        if title and title != lines[0]:
            lines.insert(0, title)
        paragraphs = "".join(f"<p>{escape(line)}</p>" for line in lines)
        return ("<!doctype html><meta charset=utf-8><style>body{font:18px/1.55 Segoe UI,sans-serif;"
                "overflow-wrap:anywhere;max-width:850px;margin:38px auto;color:#152332}header{color:#006588;font-size:14px;"
                "border-bottom:2px solid #1facdc;padding-bottom:14px}p:first-of-type{font-size:24px;"
                "font-weight:bold}</style><header>ContextOS Â· Offline reader Â· " + escape(url) +
                "</header><main>" + paragraphs + "</main>")


def layout_pdf(page, url, raw, dest, local):
    """Print an inert page with tightly bounded same-host image and stylesheet requests."""
    context = page.context
    context.unroute("**/*")
    page.set_default_timeout(11000)
    origin = urlsplit(url)
    start = time.monotonic()
    remaining, budget = 12, 12 * 1024 * 1024
    csp = ("default-src 'none'; style-src 'unsafe-inline' https:; img-src data: https:; "
           "base-uri 'none'; form-action 'none'; frame-src 'none'")

    def handle(route):
        nonlocal remaining, budget
        req = route.request
        parts = urlsplit(req.url)
        types = {"image": {"image/jpeg", "image/png", "image/webp", "image/gif"},
                 "stylesheet": {"text/css"}}
        if (not local and remaining > 0 and budget > 0 and time.monotonic() - start < 8
                and req.method == "GET" and req.resource_type in types and not parts.query
                and not parts.fragment and parts.netloc == origin.netloc and parts.scheme == "https"
                and parts.path.lower().endswith((".css", ".jpg", ".jpeg", ".png", ".gif", ".webp"))):
            remaining -= 1
            try:
                body, mime, _ = fetch_public(req.url, types[req.resource_type], min(budget, 3 * 1024 * 1024), 2)
                budget -= len(body)
                route.fulfill(body=body, content_type=mime)
                return
            except (ValueError, OSError, http.client.HTTPException):
                pass
        route.abort()

    context.route("**/*", handle)
    try:
        prefix = (f'<base href="{escape(url, quote=True)}">'
                  f'<meta http-equiv="Content-Security-Policy" content="{escape(csp, quote=True)}">')
        prefix += "<style>form,input,select,textarea,iframe,video,object{display:none!important}</style>"
        page.set_content(prefix + raw, wait_until="domcontentloaded")
        page.wait_for_load_state("load", timeout=10000)
        if page.locator("body").bounding_box()["height"] > 28000:
            return
        page.emulate_media(media="screen")
        page.pdf(path=dest / "layout.pdf", format="A4", print_background=True)
    finally:
        context.unroute("**/*")


def render(url, demo, dest):
    sys.path.insert(0, str(ROOT / ".capture"))
    from playwright.sync_api import sync_playwright
    raw = demo or public_html(url)
    html = demo or Reader().article(raw, url)
    with sync_playwright() as engine:
        browser = None
        for channel in ("chrome", "msedge", None):
            try:
                browser = engine.chromium.launch(channel=channel, headless=True, timeout=8000,
                                                  args=["--disable-background-networking", "--disable-sync", "--disable-gpu"])
                break
            except Exception:
                continue
        if browser is None:
            return 2
        try:
            context = browser.new_context(offline=True, java_script_enabled=False, service_workers="block",
                                          accept_downloads=False, viewport={"width": 1280, "height": 900})
            context.route("**/*", lambda route: route.abort())
            page = context.new_page()
            page.set_default_timeout(12000)
            page.set_content(html, wait_until="domcontentloaded")
            text = page.locator("body").inner_text().strip()
            if not text or page.locator("body").bounding_box()["height"] > 28000:
                return 1
            page.emulate_media(media="screen")
            page.pdf(path=dest / "page.pdf", format="A4", print_background=True,
                     margin={"top": "12mm", "bottom": "12mm", "left": "12mm", "right": "12mm"})
            (dest / "page.txt").write_text(text, encoding="utf-8")
            try:
                page.screenshot(path=dest / "page.png", full_page=True, animations="disabled")
            except Exception:
                (dest / "page.png").unlink(missing_ok=True)
            if "--layout" in sys.argv:
                try:
                    layout_pdf(page, url, raw, dest, bool(demo))
                except Exception:
                    (dest / "layout.pdf").unlink(missing_ok=True)
        finally:
            browser.close()
    return 0


if __name__ == "__main__":
    url, _, demo = sys.stdin.buffer.read().decode().partition("\n")
    try:
        sys.exit(render(url, demo, Path(sys.argv[1])))
    except ImportError:
        sys.exit(2)
