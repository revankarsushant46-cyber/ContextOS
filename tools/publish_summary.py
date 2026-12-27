"""Explicitly publish one snapshot summary. Never import or launch the desktop helper."""
import argparse
from pathlib import Path
import json
import re
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from uuid import UUID
from datetime import datetime, timezone


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def summary(project, saved):
    return {"workspace": str(UUID(project["id"])),
            "saved_at": datetime.fromisoformat(saved["at"]).astimezone(timezone.utc).isoformat(),
            "resources": len(saved["resources"]),
            "offline": sum("copy" in e.get("assets", {}) for e in saved.get("vault", {}).values())}


def publish(origin, key, data):
    url = urlsplit(origin)
    if (not url.hostname or url.username or url.password or url.query or url.fragment or url.path
            or (url.scheme != "https" and origin != "http://127.0.0.1:8080")):
        raise ValueError("Use a trusted HTTPS origin or the loopback dev service.")
    if not re.fullmatch(r"ctx_[A-Za-z0-9_-]{43}", key):
        raise ValueError("Use a catalog key, never a model or browser pairing key.")
    request = Request(origin + "/v1/snapshots", json.dumps(data).encode(),
                      {"Content-Type": "application/json", "Authorization": "Bearer " + key})
    with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=8) as response:
        return response.status


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", type=Path, default=Path(__file__).resolve().parents[1] / "local-data/workspaces.json")
    parser.add_argument("--workspace", required=True, help="Exact local workspace ID or name")
    parser.add_argument("--at", help="Exact timestamp. Defaults to latest.")
    parser.add_argument("--origin", default="http://127.0.0.1:8080")
    parser.add_argument("--key-file", type=Path)
    parser.add_argument("--send", action="store_true")
    args = parser.parse_args()
    projects = [p for p in json.loads(args.file.read_text(encoding="utf8"))
                if args.workspace in (p["id"], p["name"])]
    if len(projects) != 1:
        parser.error("Select one workspace by its exact name or ID.")
    saved = next((s for s in reversed(projects[0]["snapshots"]) if not args.at or s["at"] == args.at), None)
    if not saved:
        parser.error("No matching snapshot.")
    data = summary(projects[0], saved)
    print(json.dumps(data, indent=2))
    if args.send:
        if not args.key_file:
            parser.error("Choose a catalog key file to publish.")
        print("Catalog response", publish(args.origin, args.key_file.read_text().strip(), data))
    else:
        print("Local preview only. Add --send and --key-file to submit this summary.")
