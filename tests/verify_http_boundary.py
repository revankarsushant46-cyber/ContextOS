"""Exercise the actual HTTP handler without a network socket or a real workspace."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from http_bridge import ContextOS, exchange

BASE = "http://127.0.0.1:8765"
EXT = "chrome-extension://" + "a" * 32

with TemporaryDirectory() as root:
    path = Path(root) / "state.json"
    app = ContextOS(path, BASE)
    original = path.read_bytes()

    def call(method, route, body=b"", **overrides):
        headers = {"Host": "127.0.0.1:8765", "Origin": BASE,
                   "Content-Type": "application/json", "Content-Length": str(len(body))}
        headers.update(overrides)
        return exchange(app, method, route, headers, body)

    status, headers, page = call("GET", "/")
    assert status == 200 and b"ContextOS" in page
    assert headers["Cache-Control"] == "no-store"
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert call("GET", "/api/state", Host="example.test")[0] == 403
    assert call("GET", "/missing")[0] == 404
    assert call("GET", "/api/state", **{"Sec-Fetch-Site": "cross-site"})[0] == 403

    for body in (b"", b"{broken", b"[]", b"null", b" " * 65537):
        assert call("POST", "/api/add", body)[0] == 400
    assert call("POST", "/api/add", b"{}", Origin="https://example.test")[0] == 403
    assert call("POST", "/api/add", b"{}", **{"Content-Type": "text/plain"})[0] == 403
    assert path.read_bytes() == original

    status, _, response = call("POST", "/api/pairing", json.dumps({"workspace": app.projects[0]["id"]}).encode())
    assert status == 200
    token = json.loads(response)["key"]
    body = json.dumps({"url": "https://example.com/products?token=private#private"}).encode()
    assert call("POST", "/api/browser-focus", body, Origin=EXT)[0] == 403
    assert call("POST", "/api/browser-focus", body, Origin=EXT, **{"X-ContextOS-Key": "incorrect"})[0] == 403
    assert call("POST", "/api/browser-focus", body, Origin="https://example.test", **{"X-ContextOS-Key": token})[0] == 403
    status, headers, _ = call("OPTIONS", "/api/browser-focus", Origin=EXT)
    assert status == 204 and headers["Access-Control-Allow-Origin"] == EXT
    status, headers, _ = call("POST", "/api/browser-focus", body, Origin=EXT, **{"X-ContextOS-Key": token})
    assert status == 200 and headers["Access-Control-Allow-Origin"] == EXT
    assert b"token=private" not in path.read_bytes()

print("HTTP entry page, security headers, invalid host/origin/body, pairing and extension CORS passed.")
