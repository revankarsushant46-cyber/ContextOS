"""Local ContextOS dashboard, snapshot storage, and desktop restore helper."""

import argparse
from hashlib import sha256
from importlib.util import find_spec
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from queue import Queue
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import mac_desktop
from threading import RLock, Thread, Timer
import time
from urllib.parse import parse_qs, unquote, urlsplit, urlunsplit
from uuid import uuid4
import webbrowser
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from activity import (DEFAULTS, NVIDIA_DEFAULT_MODEL, NvidiaError, WindowsDesktop, focused_since, isolate_provider_key, model_provider,
                      launchable_apps, native_match, nvidia_key, nvidia_scores, rank_resources, recent_times)
from desktop_capture import (APP_PREFIX, CredentialStore, document_viewers, explorer_locations, pick_document,
                             pick_local_file, registered_app, word_text)
from backups import export_pack, unpack, FOLDERS, stage_tree, manifest_files, safe_relative
from vault import FILE_TYPES, Vault, VaultError, eligible, stage_file, stage_page
from structures import MaxHeap, SnapshotIndex, workspace_tree
from portable import (build_workspace_export, lab_payload, normalize_demo_workspace_name,
                      resolve_imported_target, safe_tree_height, setup_report, validate_workspace_bundle)
from recovery_tools import (OfflineSearchIndex, file_version_diff, folder_fingerprint,
                            prune_orphan_blobs, ssd_backup, ssd_restore, ssd_verify, vault_health)


MAC = sys.platform == "darwin"
FROZEN = bool(getattr(sys, "frozen", False))
# When packaged with PyInstaller, bundled read-only assets (web/, demo/) live in _MEIPASS,
# while writable user data lives outside _MEIPASS beside the executable (or in --data).
ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)).resolve() if FROZEN else Path(__file__).resolve().parent
DATA_ROOT = Path(sys.executable).resolve().parent if FROZEN else ROOT
KINDS = {"editor", "editor-file", "tab", "pdf", "document", "terminal", "application", "explorer"}
DOCUMENT_SUFFIXES = {".pdf", ".doc", ".docx"}
EXTENSION_ORIGIN = re.compile(r"(?:chrome-extension://[a-p]{32}|moz-extension://[0-9a-f-]{36})")
SENSITIVE_SEGMENT = re.compile(r"(?:^|[-_./])(?:oauth2?|login|log-in|signin|sign-in|auth|accounts?|callback|register|sign-up|signup|checkout|billing|payment|password|reset|token|verify|2fa|mfa|inbox|mail|dm|messages|settings|profile)(?:$|[-_./])", re.I)
SENSITIVE_HOSTS = {"login", "signin", "auth", "account", "accounts", "mail", "webmail", "outlook"}


class UserError(Exception):
    pass


class SnapshotUnavailable(UserError):
    def __init__(self, latest):
        super().__init__("This snapshot could not be found.")
        self.latest = ({"at": latest["at"], "name": latest["name"], "count": len(latest["resources"])}
                       if latest else None)


def resource(kind, name, target, priority):
    return {"id": uuid4().hex, "kind": kind, "name": name, "target": target, "priority": priority}


def browser_url(value):
    try:
        parts = urlsplit(value)
        if (parts.scheme not in {"http", "https"} or not parts.hostname
                or parts.username is not None or "\\" in value):
            raise ValueError
        port = parts.port
    except ValueError:
        raise UserError("Enter an HTTP or HTTPS URL such as https://example.com.") from None
    host = parts.hostname.lower()
    if ":" in host:
        host = f"[{host}]"
    if port is not None and (parts.scheme, port) not in {("http", 80), ("https", 443)}:
        host = f"{host}:{port}"
    return urlunsplit((parts.scheme, host, parts.path or "/", parts.query, parts.fragment))


def capture_url(value):
    if not isinstance(value, str) or not 0 < len(value) <= 4096:
        return ""
    try:
        parts = urlsplit(browser_url(value))
    except UserError:
        return ""
    path = unquote(parts.path)
    if (SENSITIVE_SEGMENT.search(path) or any(char in path for char in ("@", "?", "#"))
            or any(label in SENSITIVE_HOSTS for label in parts.hostname.split("."))):
        return ""
    if any(len(segment) >= 24 and re.fullmatch(r"[\w=-]+", segment) for segment in path.split("/")):
        return ""
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def local_path(value):
    candidate = Path(value)
    if not candidate.is_absolute() or value.startswith(("//", "\\\\")):
        raise UserError("Enter an absolute path on this computer.")
    if os.name == "nt" and ":" in str(candidate)[2:]:
        raise UserError("Enter a standard Windows folder or file path.")
    return candidate


def installed_application(path):
    return mac_desktop.bundle(path) if MAC else path.suffix.lower() == ".exe" and path.is_file()


def clean_resource(body):
    kind = body.get("kind")
    if not isinstance(kind, str) or kind not in KINDS:
        raise UserError("Choose a resource type.")
    name = string_field(body, "name", 80)
    target = string_field(body, "target", 4096)
    priority = body.get("priority")
    if type(priority) is not int or not 0 <= priority <= 100:
        raise UserError("Priority must be a whole number from 0 to 100.")
    if kind == "tab":
        if any(char.isspace() for char in target):
            raise UserError("A browser URL cannot contain spaces.")
        target = browser_url(target)
    elif kind == "application" and target.startswith(APP_PREFIX):
        if not registered_app(target):
            raise UserError("Windows could not find this app. Refresh Open windows and choose an installed app.")
    else:
        target = str(local_path(target))
        if kind in {"pdf", "document"}:
            suffix = Path(target).suffix.lower()
            if suffix not in DOCUMENT_SUFFIXES:
                raise UserError("Choose a PDF, DOCX, or DOC file.")
            kind = "pdf" if suffix == ".pdf" else "document"
        if kind == "application" and MAC and not mac_desktop.bundle(Path(target)):
            raise UserError("Choose an installed .app bundle.")
        if kind == "application" and not MAC and Path(target).suffix.lower() != ".exe":
            raise UserError("Choose a Windows application ending in .exe.")
    item = resource(kind, name, target, priority)
    if body.get("priority_locked") is True:
        item["priority_locked"] = True
    if kind in {"pdf", "document"} and body.get("viewer"):
        viewer = local_path(string_field(body, "viewer", 4096))
        if not installed_application(viewer):
            raise UserError("Choose an installed document viewer.")
        item["viewer"] = str(viewer)
        if body.get("prefer_existing") is True:
            item["prefer_existing"] = True
    return item


def string_field(body, field, limit):
    value = body.get(field)
    if isinstance(value, str):
        value = value.strip()
        if value and len(value) <= limit and not any(ord(char) < 32 for char in value):
            return value
    raise UserError(f"Enter a valid {field} (up to {limit} characters).")


def resource_key(item):
    target = item["target"]
    if item["kind"] != "tab":
        target = os.path.normcase(os.path.normpath(target))
    return item["kind"], target


def timestamp(value):
    return value.isoformat(timespec="microseconds").replace("+00:00", "Z")


def snapshot(name, resources, moment):
    return {"name": name, "at": timestamp(moment), "resources": deepcopy(resources)}


def same_checkpoint(previous, saved):
    """Ignore time and scoring telemetry, but preserve order, file versions and failed copies."""
    def rows(entry):
        return [{k: v for k, v in row.items() if k != "signals"} for row in entry["resources"]]

    return (previous.get("source") == "Automatic"
            and previous.get("ranking") == saved["ranking"]
            and previous.get("vault") == saved.get("vault")
            and not any(e.get("error") for e in saved.get("vault", {}).values())
            and rows(previous) == rows(saved))


def project(name, description, resources, snapshots):
    return {"id": uuid4().hex, "name": name, "description": description, "resources": resources,
            "snapshots": snapshots, "undo": [], "redo": []}


def seed_projects(origin):
    demo = ROOT / "demo"
    url = f"{origin}/demo"
    first = [
        resource("editor", "Vigilant repository", str(demo / "vigilant"), 100),
        resource("tab", "Vigilant dashboard", f"{url}/dashboard", 90),
        resource("tab", "API reference", f"{url}/reference", 65),
        resource("tab", "Issue board", f"{url}/issues", 45),
        resource("pdf", "Vigilant research notes", str(demo / "vigilant-brief.pdf"), 30),
    ]
    second = [*first, resource("tab", "Release notes", f"{url}/releases", 55)]
    now = datetime.now(timezone.utc)
    vigilant = project("Vigilant", "Dashboard development and research", second, [
        snapshot("Before the extra tab", first, now - timedelta(minutes=24)),
        snapshot("Added release notes", second, now - timedelta(minutes=6)),
    ])
    lab = project("DSA Lab", "Data structures coursework", [
        resource("editor", "Lab exercises", str(demo / "dsa-lab"), 90),
        resource("terminal", "Lab terminal", str(demo / "dsa-lab"), 70),
        resource("tab", "Heap exercises", f"{url}/lab", 45),
    ], [])
    return [vigilant, lab]


def check_resource(item):
    """Check saved targets without fetching a URL, starting an app or modifying files."""
    target, kind = item["target"], item["kind"]
    try:
        if kind == "tab":
            browser_url(target)
            return "Unverified", "Website not contacted"
        if kind == "application" and target.startswith(APP_PREFIX):
            return "Unverified", "Windows checks registration at launch"
        path = local_path(target)
        if MAC and kind == "application":
            return ("Ready", "App found") if mac_desktop.bundle(path) else ("Missing", "App unavailable")
        folder = kind in {"editor", "terminal", "explorer"}
        if not (path.is_dir() if folder else path.is_file()):
            return "Missing", "Folder unavailable" if folder else "File unavailable"
        if item.get("viewer") and not installed_application(local_path(item["viewer"])):
            return "Missing", "Selected viewer unavailable"
        return "Ready", "Folder found" if folder else "File found"
    except (UserError, OSError, ValueError):
        return "Missing", "Invalid or inaccessible target"


def launch(item):
    kind, target = item["kind"], item["target"]
    if kind == "tab":
        if not webbrowser.open(browser_url(target), new=2):
            raise UserError("Could not open your default browser.")
        return

    if MAC:
        path = local_path(target).resolve()
        viewer = local_path(item["viewer"]).resolve() if item.get("viewer") else None
        if kind == "editor-file" and item.get("cursor"):
            return mac_desktop.goto_file(path, item["cursor"])
        return mac_desktop.launch(kind, path, viewer)
    if kind == "application" and target.startswith(APP_PREFIX):
        if not registered_app(target):
            raise UserError("This app is no longer registered with Windows. Reinstall it or choose another app.")
        os.startfile(target)
        return
    path = local_path(target).resolve()
    local_path(str(path))
    if kind in {"pdf", "document"}:
        if path.suffix.lower() not in DOCUMENT_SUFFIXES or not path.is_file():
            raise UserError("The document could not be found at its saved path.")
        if item.get("viewer"):
            viewer = local_path(item["viewer"]).resolve()
            local_path(str(viewer))
            if not installed_application(viewer):
                raise UserError("The selected viewer could not be found.")
            if item.get("prefer_existing") and os.name == "nt" and WindowsDesktop().focus_document(path, viewer):
                return
            subprocess.Popen([str(viewer), str(path)], cwd=viewer.parent)
        else:
            os.startfile(path)
        return
    if kind == "application":
        if path.suffix.lower() != ".exe" or not path.is_file():
            raise UserError("The application could not be found at its saved path.")
        subprocess.Popen([str(path)], cwd=path.parent)
        return
    if kind == "editor-file":
        if not path.is_file():
            raise UserError("The saved VS Code file could not be found.")
        editor_args, editor_folder = ["--reuse-window", str(path)], path.parent
        if item.get("cursor"):
            line, column = item["cursor"]
            editor_args = ["--reuse-window", "--goto", f"{path}:{line}:{column}"]
    else:
        if not path.is_dir():
            raise UserError("The folder could not be found at its saved path.")
        editor_args, editor_folder = ["--new-window", str(path)], path
    if kind == "explorer":
        os.startfile(path)
        return
    if kind == "terminal":
        terminal = shutil.which("wt.exe")
        if terminal:
            subprocess.Popen([terminal, "-d", str(path)], cwd=path)
        else:
            cmd = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "cmd.exe"
            subprocess.Popen([cmd], cwd=path, creationflags=subprocess.CREATE_NEW_CONSOLE)
        return
    for directory in (Path(os.environ.get("LOCALAPPDATA", "")) / "Programs",
                      Path(os.environ.get("ProgramFiles", "")),
                      Path(os.environ.get("ProgramFiles(x86)", ""))):
        executable = directory / "Microsoft VS Code" / "Code.exe"
        if executable.is_absolute() and executable.is_file():
            subprocess.Popen([executable, *editor_args], cwd=editor_folder)
            return
    executable = shutil.which("Code.exe")
    if not executable:
        command = shutil.which("code.cmd")
        if command:
            candidate = Path(command).parent.parent / "Code.exe"
            if candidate.is_file():
                executable = candidate
    if executable:
        subprocess.Popen([executable, *editor_args], cwd=editor_folder)
        return
    raise UserError("VS Code was not found. Install it or add Code.exe to PATH.")


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     delete=False) as handle:
        temp_path = Path(handle.name)
        try:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
            handle.close()
            temp_path.replace(path)
        finally:
            handle.close()
            temp_path.unlink(missing_ok=True)


class ContextOS:
    def __init__(self, data_path, origin):
        self.data_path = data_path
        self.session_path = data_path.with_suffix(".session.json")
        self.session = None
        self.origin = origin
        self.lock = RLock()
        self.jobs = {}
        self.job_seq = 0
        self.restores = {}
        self.queue = Queue()
        self.projects = json.loads(data_path.read_text(encoding="utf-8")) if data_path.exists() else seed_projects(origin)
        self.vault = Vault(data_path, self.projects)
        self.search_index = OfflineSearchIndex()
        self.signals = {}
        self.auto_attempts = {}
        self.activity_dirty = False
        self.capture_sources = {}
        self.credentials = CredentialStore(data_path.with_suffix(".nvidia.dpapi"))
        self.provider_checks = {}
        self.priority_cache = {}
        self.priority_pending = set()
        self.last_activity_write = time.monotonic()
        self.browser_seen = None
        self.desktop = mac_desktop.MacDesktop() if MAC else WindowsDesktop() if os.name == "nt" else None
        self.pairing_file = data_path.with_suffix(".pairing")
        self.indices = {}
        for workspace in self.projects:
            index = SnapshotIndex()
            for item in workspace["snapshots"]:
                index.insert(item["at"], item)
            self.indices[workspace["id"]] = index
        if not data_path.exists():
            self.persist()
        Thread(target=self.save_worker, daemon=True).start()
        Thread(target=self.background_worker, daemon=True).start()

    def persist(self):
        write_json(self.data_path, self.projects)

    def checkpoint(self, **changes):
        if self.session is None:
            return
        updated = self.session | changes
        if updated != self.session:
            write_json(self.session_path, updated)
            self.session = updated

    def begin_session(self):
        with self.lock:
            try:
                previous = json.loads(self.session_path.read_text("utf-8"))
                if not isinstance(previous, dict):
                    previous = {}
            except (FileNotFoundError, ValueError):
                previous = {}
            self.session = {}
            position = previous.get("position")
            if not isinstance(position, dict):
                position = {}
            interrupted = bool(previous.get("active") or previous.get("recovery"))
            restore = previous.get("restore")
            if (not isinstance(restore, dict) or not isinstance(restore.get("pending"), list)
                    or not all(isinstance(key, str) for key in restore["pending"])):
                restore = None
            self.checkpoint(active=True, position=position, restore=restore,
                            recovery=uuid4().hex if interrupted else None)

    def end_session(self):
        with self.lock:
            if self.activity_dirty:
                self.persist()
            # Keep an unfinished launch marked even on Ctrl+C.
            self.checkpoint(active=bool(self.session.get("restore")), recovery=None)

    @staticmethod
    def revision(resources):
        return sha256(json.dumps(resources, sort_keys=True).encode()).hexdigest()

    def session_view(self):
        if self.session is None:
            return None
        result = {"position": self.session["position"], "recovery": self.session["recovery"]}
        if result["recovery"] and self.session["restore"]:
            result["restore"] = self.session["restore"]
        return result

    def session_action(self, route, workspace, body):
        if self.session is None:
            raise UserError("Session tracking is unavailable.")
        if route == "session-position":
            tab = body.get("tab")
            if tab not in ("workspace", "timeline", "compare", "activity"):
                raise UserError("Unknown view.")
            position = {"workspace": workspace["id"], "tab": tab}
            for key in ("selected", "before", "after"):
                at = body.get(key)
                if isinstance(at, str) and self.indices[workspace["id"]].find(at)[0]:
                    position[key] = at
            self.checkpoint(position=position)
            return {"ok": True}
        if not self.session["recovery"] or self.session["recovery"] != body.get("recovery"):
            raise UserError("This recovery has already been handled. Refresh the dashboard.")
        if route == "dismiss-session":
            self.checkpoint(recovery=None, restore=None)
            return {"ok": True}
        interrupted = self.session["restore"]
        if interrupted:
            if interrupted.get("workspace") != workspace["id"]:
                raise UserError("Choose the interrupted workspace.")
            working = interrupted.get("at") is None
            saved = workspace if working else self.find_snapshot(workspace, interrupted.get("at"))[0]
            if interrupted.get("revision") != self.revision(saved["resources"]):
                raise UserError("Resources changed. Dismiss this recovery and review the current resources.")
            pending = interrupted.get("pending")
            if not isinstance(pending, list) or not pending or not all(isinstance(k, str) for k in pending):
                raise UserError("No remaining launches. Check the last item manually.")
            if not set(pending) <= {item["id"] for item in saved["resources"]}:
                raise UserError("The saved snapshot changed. Preview it again.")
            return self.start_restore(workspace, {"at": saved["at"], "offline": interrupted.get("offline") is True},
                                      set(pending), working=working)
        if not workspace["resources"] or self.revision(workspace["resources"]) != body.get("revision"):
            raise UserError("The working copy changed. Refresh and review it again.")
        return self.start_restore(workspace, {}, working=True)

    def find_project(self, workspace_id):
        for workspace in self.projects:
            if workspace["id"] == workspace_id:
                return workspace
        raise UserError("This workspace could not be found.")

    def view(self):
        with self.lock:
            installed = ((ROOT / ".capture/playwright/sync_api/__init__.py").is_file()
                         or find_spec("playwright") is not None)
            return {"protection": self.vault.protection.status(), "session": self.session_view(), "platform": "darwin" if MAC else sys.platform, "capture_installed": installed, "projects": [{
                "id": item["id"], "name": item["name"], "description": item["description"],
                "demo": bool(item.get("demo")),
                "revision": self.revision(item["resources"]) if self.session and self.session["recovery"] else None,
                "tree": workspace_tree(item["name"], item["resources"]).to_dict(),
                "snapshots": [{"name": saved["name"], "at": saved["at"], "count": len(saved["resources"]),
                               "offline": sum("copy" in e["assets"] for e in saved.get("vault", {}).values()),
                               "attempted": len(saved.get("vault", {})), "pinned": saved.get("pinned", False),
                               "source": saved.get("source", "Manual"), "ranking": saved.get("ranking", "Manual"),
                               "reason": saved.get("reason"), "changes": saved.get("changes")}
                              for saved in self.indices[item["id"]].newest_first()],
                "undo": len(item["undo"]), "redo": len(item["redo"]),
                "settings": DEFAULTS | item.get("settings", {}) | {"provider": model_provider(item.get("settings", {}))},
                "provider": self.provider_status(item),
                "priorities": self.priority_cache.get(item["id"]),
            } for item in self.projects]}

    def find_snapshot(self, workspace, at, path=None):
        if not isinstance(at, str):
            raise UserError("Choose a snapshot.")
        item, visited = self.indices[workspace["id"]].find(at, path)
        if item is None:
            raise SnapshotUnavailable(next(self.indices[workspace["id"]].newest_first(), None))
        return item, visited

    def replacement(self, workspace, body):
        """Validate the original snapshot and the working path again after the native picker closes."""
        saved, _ = self.find_snapshot(workspace, body.get("at"))
        original = saved["resources"][self.resource_position(saved["resources"], body.get("id"))]
        if original["kind"] == "tab" or check_resource(original)[0] != "Missing":
            raise UserError("The saved item is no longer missing. Preview again.")
        current = next((r for r in workspace["resources"] if r["id"] == original["id"]), None)
        if (current is None) != (body.get("add") is True) or (current and any(
                current.get(k) != original.get(k) for k in ("target", "kind", "viewer"))):
            raise UserError("The working copy has changed. Check the resource before replacing it.")
        source = current or original
        candidate = dict(source, target=string_field(body, "target", 4096),
                         priority=source.get("base_priority", source["priority"]))
        if body.get("default_viewer") is True:
            candidate.pop("viewer", None)
            candidate.pop("prefer_existing", None)
        item = clean_resource(candidate)
        if item["kind"] != original["kind"] or check_resource(item)[0] != "Ready":
            raise UserError("Choose an existing replacement of the same type and check its viewer.")
        return item | {"id": original["id"]}

    def update_workspace(self, workspace, action, body):
        previous = workspace | {"undo": workspace["undo"].copy(), "redo": workspace["redo"].copy()}
        current = workspace["resources"]
        if action in {"undo", "redo"}:
            if not workspace[action]:
                raise UserError(f"There are no edits to {action}.")
            opposite = "redo" if action == "undo" else "undo"
            workspace[opposite].append(current)
            workspace["resources"] = workspace[action].pop()
        else:
            updated = current.copy()
            if action == "load":
                saved, _ = self.find_snapshot(workspace, body.get("at"))
                updated = deepcopy(saved["resources"])
                for item in updated:
                    item["priority"] = item.pop("base_priority", item["priority"])
                    item.pop("signals", None)
            elif action in {"add", "edit", "relink"}:
                item = self.replacement(workspace, body) if action == "relink" else clean_resource(body)
                lookup = {resource_key(other) for other in current if other["id"] != body.get("id") or action == "add"}
                if resource_key(item) in lookup:
                    raise UserError("This resource is already in the workspace.")
                if action == "add" or (action == "relink" and body.get("add") is True):
                    updated.append(item)
                else:
                    position = self.resource_position(current, body.get("id"))
                    item["id"] = current[position]["id"]
                    updated[position] = item
            elif action == "import-resources":
                rows = body.get("resources")
                if not isinstance(rows, list) or not 1 <= len(rows) <= 1000 or not all(isinstance(row, dict) for row in rows):
                    raise UserError("Select between 1 and 1,000 resources.")
                lookup = {resource_key(item) for item in current}
                for row in rows:
                    item = clean_resource(row)
                    key = resource_key(item)
                    if key not in lookup:
                        updated.append(item)
                        lookup.add(key)
            elif action == "import-tabs":
                rows = body.get("tabs")
                if not isinstance(rows, list) or not 1 <= len(rows) <= 200:
                    raise UserError("Paste between 1 and 200 browser tabs.")
                lookup = {resource_key(item) for item in current}
                for row in rows:
                    if not isinstance(row, dict):
                        raise UserError("Each tab needs a browser URL.")
                    target = string_field(row, "url", 4096)
                    title = row.get("title")
                    if not isinstance(title, str) or not title.strip():
                        title = urlsplit(browser_url(target)).hostname
                    item = clean_resource({"kind": "tab", "name": " ".join(title.split())[:80],
                                           "target": target, "priority": 55})
                    key = resource_key(item)
                    if key not in lookup:
                        updated.append(item)
                        lookup.add(key)
            else:
                del updated[self.resource_position(current, body.get("id"))]
            if updated == current:
                return self.view()
            workspace["undo"].append(current)
            workspace["redo"].clear()
            workspace["resources"] = updated
        workspace["dirty_since"] = timestamp(datetime.now(timezone.utc))
        try:
            self.persist()
        except OSError:
            workspace.clear()
            workspace.update(previous)
            raise
        self.priority_cache.pop(workspace["id"], None)
        return self.view()

    @staticmethod
    def resource_position(resources, item_id):
        for position, item in enumerate(resources):
            if item["id"] == item_id:
                return position
        raise UserError("This resource could not be found.")

    def demo_html(self, url):
        for key, (title, group, copy) in DEMO_PAGES.items():
            if url == f"{self.origin}/demo/{key}":
                html = (ROOT / "web" / "demo.html").read_text(encoding="utf-8")
                css = (ROOT / "web" / "styles.css").read_text(encoding="utf-8")
                return (html.replace("{{title}}", title).replace("{{group}}", group)
                        .replace("{{copy}}", copy).replace("{{details}}", DEMO_DETAILS[key])
                        .replace("{{theme}}", "light").replace('<link rel="stylesheet" href="/styles.css">',
                                                             f"<style>{css}</style>"))
        return ""

    def stage_selection(self, resources, chosen, folder, layout=False):
        staged = {}
        for item in resources:
            rid, target = item["id"], item["target"]
            if rid not in chosen:
                continue
            try:
                if item["kind"] == "tab":
                    demo = self.demo_html(target)
                    if not demo and (not target.startswith("https://") or capture_url(target) != target):
                        raise VaultError("Use a public HTTPS page without sensitive paths, query or fragment.")
                    staged[rid] = stage_page(target, folder, demo, layout)
                elif item["kind"] in FOLDERS:
                    staged[rid] = stage_tree(local_path(target), folder, self.data_path.parent.resolve(), stage_file)
                else:
                    path = local_path(target).resolve(strict=True)
                    local_path(str(path))
                    if (path.suffix.lower() != Path(target).suffix.lower()
                            or path in (self.data_path.resolve(), self.pairing_file.resolve())
                            or self.vault.root.resolve() in path.parents):
                        raise VaultError("This internal or redirected file cannot be archived.")
                    staged[rid] = {"copy": stage_file(path, folder)}
            except (OSError, UserError, VaultError, RuntimeError, ValueError) as exc:
                staged[rid] = str(exc) if isinstance(exc, VaultError) else "File or page unavailable. Check the source."
        return staged

    @staticmethod
    def backup_files(workspace):
        paths = workspace.get("settings", {}).get("backup_files", {})
        return {r["id"]: r["target"] for r in workspace["resources"]
                if paths.get(r["id"]) == r["target"] and eligible(r)}

    @staticmethod
    def backup_folders(workspace):
        paths = workspace.get("settings", {}).get("backup_folders", {})
        return {r["id"]: r["target"] for r in workspace["resources"]
                if paths.get(r["id"]) == r["target"] and r["kind"] in FOLDERS}

    def folder_versions(self, paths):
        internal = self.data_path.parent.resolve()
        return {key: folder_fingerprint(target, internal) for key, target in paths.items()}

    @staticmethod
    def file_versions(paths):
        versions = {}
        for key, target in paths.items():
            try:
                stat = Path(target).stat()
                versions[key] = [target, stat.st_mtime_ns, stat.st_size, stat.st_ino]
            except (OSError, ValueError):
                versions[key] = [target, None]
        return versions

    def enqueue(self, workspace, body, automatic=False):
        name = string_field(body, "name", 80)
        smart = automatic or body.get("smart") is True
        settings = workspace.get("settings", {})
        chosen = (
            [*self.backup_files(workspace), *self.backup_folders(workspace)]
            if automatic else body.get("archive", [])
        )
        if not isinstance(chosen, list) or len(chosen) > 22 or not all(isinstance(k, str) for k in chosen):
            raise UserError("Select up to 20 files and one page.")
        selected = [item for item in workspace["resources"] if item["id"] in chosen]
        pages = sum(item["kind"] == "tab" for item in selected)
        folders = sum(item["kind"] in FOLDERS for item in selected)
        if (len(chosen) != len(selected) or pages > 1 or folders > 1 or len(selected) - pages - folders > 20
                or any(item["kind"] != "tab" and item["kind"] not in FOLDERS and not eligible(item) for item in selected)):
            raise UserError("Choose up to 20 supported files, one folder and one webpage.")
        if chosen and self.vault.protection.locked:
            raise UserError("Unlock the vault before saving offline copies.")
        self.job_seq += 1
        job = {"id": uuid4().hex, "seq": self.job_seq, "workspace": workspace["id"],
               "name": name, "status": "Queued", "ahead": self.queue.qsize()}
        if automatic:
            job["reason"] = ("Workspace edited" if workspace.get("dirty_since") else "Focus interval reached")
        if body.get("layout") is True:
            job["layout"] = True
        self.jobs[job["id"]] = job
        frozen = deepcopy(workspace["resources"])
        cursors = {os.path.normcase(tab["target"]): tab["cursor"]
                   for group in self.capture_sources.values()
                   if group["source"] == "VS Code" and time.monotonic() - group["tick"] <= 95
                   for tab in group["items"] if tab.get("cursor")}
        for resource_item in frozen:
            if resource_item["kind"] == "editor-file":
                position = cursors.get(os.path.normcase(resource_item["target"]))
                if position:
                    resource_item["cursor"] = position
        self.queue.put((job, workspace, name, chosen, frozen, automatic, smart,
                        deepcopy(workspace.get("activity", [])) if smart else [], settings.get("model", ""), model_provider(settings)))
        return job.copy()

    def save_worker(self):
        while True:
            request = self.queue.get()
            job = request[0]
            try:
                self.commit_save(*request)
            except Exception:
                with self.lock:
                    if job["status"] != "Saved":
                        job.update(status="Failed", message="Could not save. Check local storage and retry.")
            finally:
                self.queue.task_done()

    def commit_save(self, job, workspace, name, chosen, resources, automatic, smart, activity, model, provider):
        original = deepcopy(resources)
        chosen_files = {r["id"]: r["target"] for r in resources if r["id"] in chosen and eligible(r)}
        chosen_folders = {r["id"]: r["target"] for r in resources if r["id"] in chosen and r["kind"] in FOLDERS}
        versions = self.file_versions(chosen_files) if automatic and chosen_files else None
        folder_state = self.folder_versions(chosen_folders) if automatic and chosen_folders else None
        with tempfile.TemporaryDirectory(dir=self.data_path.parent) as temp:
            staged = self.stage_selection(resources, chosen, Path(temp), job.get("layout", False)) if chosen else {}
            ranking = self.rank(resources, activity, model, provider) if smart else "Manual"
            with self.lock:
                now = datetime.now(timezone.utc)
                history = workspace["snapshots"]
                if history:
                    latest = datetime.fromisoformat(history[-1]["at"])
                    now = max(now, latest + timedelta(microseconds=1))
                saved = snapshot(name, resources, now)
                saved.update(source="Automatic" if automatic else "Manual", ranking=ranking)
                if staged:
                    saved["vault"] = self.vault.install(staged)
                previous_versions = workspace.get("backup_versions")
                previous_folder_versions = workspace.get("backup_folder_versions")
                saved["reason"] = (
                    "Watched folder changed" if folder_state and previous_folder_versions and previous_folder_versions != folder_state
                    else "Selected file changed" if versions and previous_versions and previous_versions != versions
                    else job.get("reason", "Manual checkpoint")
                )
                duplicate = automatic and bool(history) and same_checkpoint(history[-1], saved)
                if not duplicate:
                    if history:
                        changes = self.diff(history[-1], saved)
                        saved["changes"] = {k: len(changes[k]) for k in ("added", "removed", "changed")}
                    history.append(saved)
                previous_check = workspace.get("auto_checked")
                if automatic:
                    workspace["auto_checked"] = saved["at"]
                if versions is not None:
                    workspace["backup_versions"] = versions
                if folder_state is not None:
                    workspace["backup_folder_versions"] = folder_state
                dirty = workspace.get("dirty_since")
                if ([{k: v for k, v in r.items() if k != "cursor"} for r in workspace["resources"]]
                        == [{k: v for k, v in r.items() if k != "cursor"} for r in original]):
                    workspace.pop("dirty_since", None)
                try:
                    self.persist()
                except OSError:
                    if not duplicate:
                        history.pop()
                    if previous_check is None:
                        workspace.pop("auto_checked", None)
                    else:
                        workspace["auto_checked"] = previous_check
                    if previous_versions is None:
                        workspace.pop("backup_versions", None)
                    else:
                        workspace["backup_versions"] = previous_versions
                    if previous_folder_versions is None:
                        workspace.pop("backup_folder_versions", None)
                    else:
                        workspace["backup_folder_versions"] = previous_folder_versions
                    if dirty:
                        workspace["dirty_since"] = dirty
                    for entry in saved.get("vault", {}).values():
                        for digest in entry["assets"].values():
                            if not self.vault.refs[digest]:
                                (self.vault.root / digest).unlink(missing_ok=True)
                                self.vault.sizes.pop(digest, None)
                    self.vault.reindex(self.projects)
                    raise
                if duplicate:
                    job.update(status="Saved", at=history[-1]["at"], reused=True)
                else:
                    self.indices[workspace["id"]].insert(saved["at"], saved)
                    job.update(status="Saved", at=saved["at"])
                if staged:
                    self.vault.reindex(self.projects)
                    job.update(archived=sum("copy" in e["assets"] for e in saved["vault"].values()),
                               requested=len(chosen))

    def pairing_key(self, create=False):
        with self.lock:
            if self.pairing_file.is_file():
                return self.pairing_file.read_text(encoding="ascii").strip()
            if not create:
                return ""
            key = secrets.token_urlsafe(24)
            self.pairing_file.write_text(key, encoding="ascii")
            return key

    def record_focus(self, workspace, source, resource_item, now, tick, limit, client=""):
        key = (workspace["id"], source, client)
        previous = self.signals.pop(key, None)
        if previous:
            visit, then = previous
            elapsed = tick - then
            if 0 <= elapsed <= limit:
                visit["seconds"] += elapsed
                visit["last"] = timestamp(now)
                self.activity_dirty = True
                if resource_item and resource_item["id"] == visit["resource"]:
                    self.signals[key] = (visit, tick)
                    return
        if resource_item:
            visit = {"resource": resource_item["id"], "name": resource_item["name"], "kind": resource_item["kind"],
                     "source": source, "start": timestamp(now), "last": timestamp(now), "seconds": 0}
            history = workspace.setdefault("activity", [])
            history.append(visit)
            del history[:-160]
            self.signals[key] = (visit, tick)
            self.activity_dirty = True

    def browser_focus(self, body):
        client = body.get("client", "")
        client = client if isinstance(client, str) and re.fullmatch(r"[a-f0-9-]{16,36}", client) else ""
        target = capture_url(body.get("url"))
        with self.lock:
            now, tick = datetime.now(timezone.utc), int(time.monotonic())
            self.browser_seen = timestamp(now)
            if client:
                self.save_capture(client, body, "Browser", tick)
            for workspace in self.projects:
                if not workspace.get("settings", {}).get("track"):
                    continue
                matching = [item for item in workspace["resources"] if target and item["kind"] == "tab" and capture_url(item["target"]) == target]
                self.record_focus(workspace, "Browser", matching[0] if len(matching) == 1 else None, now, tick, 68, client)
        return {"ok": True}

    def editor_focus(self, body):
        client = string_field(body, "client", 36)
        if not re.fullmatch(r"[a-f0-9-]{16,36}", client):
            raise UserError("This editor session is not valid.")
        with self.lock:
            now, tick = datetime.now(timezone.utc), int(time.monotonic())
            self.save_capture(client, body, "VS Code", tick)
            active = self.capture_target("editor-file", body.get("active"))
            for workspace in self.projects:
                if not workspace.get("settings", {}).get("track"):
                    continue
                resources = workspace["resources"]
                item = next((item for item in resources if active and item["kind"] == "editor-file"
                             and os.path.normcase(item["target"]) == os.path.normcase(active)), None)
                self.record_focus(workspace, "VS Code tab", item, now, tick, 40, client)
        return {"ok": True}

    @staticmethod
    def capture_target(kind, target):
        if kind == "tab":
            return capture_url(target)
        if isinstance(target, str) and 1 <= len(target) <= 4096 and not any(ord(char) < 32 for char in target):
            try:
                return str(local_path(target))
            except UserError:
                return ""
        return ""

    def save_capture(self, client, body, source, tick):
        self.capture_sources = {key: value for key, value in self.capture_sources.items() if tick - value["tick"] <= 95}
        key = (source, client)
        if body.get("disconnect") is True:
            self.capture_sources.pop(key, None)
            return
        items = []
        rows = body.get("tabs", [])
        kind = "tab" if source == "Browser" else "editor-file"
        if isinstance(rows, list):
            for row in rows[:500]:
                if not isinstance(row, dict):
                    continue
                target = self.capture_target(kind, row.get("target"))
                if target:
                    parts = urlsplit(target) if kind == "tab" else None
                    name = ((parts.hostname or "Browser tab") + (unquote(parts.path) if parts.path != "/" else "")) if parts else Path(target).name
                    name = " ".join(name.split())[:80]
                    group = row.get("group", 1)
                    items.append({"kind": kind, "target": target, "name": name or kind,
                                  "group": group if type(group) is int and 1 <= group <= 100 else 1})
                    cursor = row.get("cursor")
                    if (kind == "editor-file" and isinstance(cursor, list) and len(cursor) == 2
                            and all(type(n) is int and 1 <= n <= 10000000 for n in cursor)):
                        items[-1]["cursor"] = cursor
        profile = body.get("label", "")
        label = " ".join(profile.split())[:30] if isinstance(profile, str) else ""
        self.capture_sources[key] = {"source": source, "label": label or source, "tick": tick, "items": items}

    def capture_view(self, source):
        tick = int(time.monotonic())
        with self.lock:
            return {"groups": [{"label": value["label"], "items": value["items"]}
                               for value in self.capture_sources.values() if value["source"] == source and tick - value["tick"] <= 95]}

    def background_worker(self):
        while True:
            time.sleep(5)
            try:
                self.background_tick()
            except OSError:
                continue

    def background_tick(self):
        with self.lock:
            tracking = [item for item in self.projects if item.get("settings", {}).get("track")]
            packages = any(row["kind"] == "application" and row["target"].startswith(APP_PREFIX)
                           for item in tracking for row in item["resources"])
        window = self.desktop.foreground(include_packages=packages) if tracking and self.desktop else None
        # Disk checks stay outside the workspace lock, including on mounted drives.
        with self.lock:
            watches = {w["id"]: self.backup_files(w) for w in self.projects
                       if w.get("settings", {}).get("auto") and w["settings"].get("backup_files")}
            folder_watches = {w["id"]: self.backup_folders(w) for w in self.projects
                              if w.get("settings", {}).get("auto") and w["settings"].get("backup_folders")}
        versions = {key: self.file_versions(paths) for key, paths in watches.items()}
        folder_observed = {key: self.folder_versions(paths) for key, paths in folder_watches.items()}
        with self.lock:
            now, tick = datetime.now(timezone.utc), int(time.monotonic())
            for workspace in self.projects:
                settings = DEFAULTS | workspace.get("settings", {})
                if settings["track"]:
                    self.record_focus(workspace, "macOS" if MAC else "Windows", native_match(workspace["resources"], window), now, tick, 10)
                if settings["auto"] and workspace["resources"]:
                    observed = versions.get(workspace["id"])
                    if observed and watches[workspace["id"]] == self.backup_files(workspace):
                        if observed != workspace.get("backup_versions") and not workspace.get("dirty_since"):
                            workspace["dirty_since"] = timestamp(now)
                    observed_folders = folder_observed.get(workspace["id"])
                    if observed_folders and folder_watches[workspace["id"]] == self.backup_folders(workspace):
                        if observed_folders != workspace.get("backup_folder_versions") and not workspace.get("dirty_since"):
                            workspace["dirty_since"] = timestamp(now)
                    self.check_automatic_save(workspace, settings, now, tick)
                if settings.get("live") and workspace["resources"]:
                    self.request_priorities(workspace)
            if self.activity_dirty and tick - self.last_activity_write >= 30:
                self.persist()
                self.activity_dirty = False
                self.last_activity_write = tick

    def check_automatic_save(self, workspace, settings, now, tick):
        if self.vault.protection.locked and (self.backup_files(workspace) or self.backup_folders(workspace)):
            return
        delay = settings["minutes"] * 60
        previous_attempt = self.auto_attempts.get(workspace["id"])
        if previous_attempt is not None and tick - previous_attempt < delay:
            return
        dirty = workspace.get("dirty_since")
        if dirty:
            due = (now - datetime.fromisoformat(dirty)).total_seconds() >= delay
        elif settings["track"] and workspace["snapshots"]:
            checkpoint = datetime.fromisoformat(workspace["snapshots"][-1]["at"])
            if workspace.get("auto_checked"):
                checkpoint = max(checkpoint, datetime.fromisoformat(workspace["auto_checked"]))
            due = focused_since(workspace.get("activity", []), checkpoint) >= delay
        else:
            due = False
        if due:
            self.enqueue(workspace, {"name": "Automatic snapshot"}, automatic=True)
            self.auto_attempts[workspace["id"]] = tick

    def update_settings(self, workspace, body):
        minutes, model = body.get("minutes"), body.get("model", "")
        provider = model_provider(body)
        if type(minutes) is not int or not 1 <= minutes <= 120:
            raise UserError("Choose a delay from 1 to 120 minutes.")
        if provider not in ("rules", "ollama", "nvidia"):
            raise UserError("Choose a supported priority provider.")
        if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9_.:/-]{0,100}", model):
            raise UserError("Enter only the model ID. Put your API key in the terminal environment.")
        if "nvapi-" in model.lower() or (nvidia_key() and nvidia_key() in model):
            raise UserError("Enter the model ID only. Never paste a key in this field.")
        if provider == "ollama" and (not model or "cloud" in model.lower()):
            raise UserError("Enter the name of an installed local Ollama model.")
        if provider == "nvidia":
            model = self.nvidia_model(model)
        elif provider == "rules":
            model = ""
        files = body.get("backup_files", {})
        allowed = {r["id"]: r["target"] for r in workspace["resources"] if eligible(r)}
        if (not isinstance(files, dict) or len(files) > 20
                or any(key not in allowed or allowed[key] != path for key, path in files.items())):
            raise UserError("Choose up to 20 supported files. Reopen Smart saves if a path changed.")
        folders = body.get("backup_folders", {})
        allowed_folders = {r["id"]: r["target"] for r in workspace["resources"] if r["kind"] in FOLDERS}
        if (not isinstance(folders, dict) or len(folders) > 1
                or any(key not in allowed_folders or allowed_folders[key] != path for key, path in folders.items())):
            raise UserError("Choose up to 1 project folder. Reopen Smart saves if a path changed.")
        before = workspace.copy()
        workspace["settings"] = {"track": body.get("track") is True, "auto": body.get("auto") is True, "live": body.get("live") is True,
                                 "minutes": minutes, "model": model, "provider": provider}
        if files and workspace["settings"]["auto"]:
            workspace["settings"]["backup_files"] = files
        if folders and workspace["settings"]["auto"]:
            workspace["settings"]["backup_folders"] = folders
        if workspace["settings"]["auto"] and (not before.get("settings", {}).get("auto")
                                              or files != before.get("settings", {}).get("backup_files", {})
                                              or folders != before.get("settings", {}).get("backup_folders", {})):
            workspace["dirty_since"] = timestamp(datetime.now(timezone.utc))
        try:
            self.persist()
        except OSError:
            workspace.clear()
            workspace.update(before)
            raise
        if not workspace["settings"]["track"]:
            self.signals = {key: value for key, value in self.signals.items() if key[0] != workspace["id"]}
        if before.get("settings") != workspace["settings"]:
            self.priority_cache.pop(workspace["id"], None)
        return self.view()

    def provider_status(self, workspace, model=None):
        settings = workspace.get("settings", {})
        model = settings.get("model") if model is None else model
        key_ready = bool(self.credentials.key or nvidia_key())
        status = self.provider_checks.get(model) if key_ready else None
        return {"nvidia_key_available": key_ready, "nvidia_default_model": NVIDIA_DEFAULT_MODEL,
                "source": "Windows-protected" if self.credentials.key else "Environment" if key_ready else "None",
                "state": status["state"] if status else "unverified" if key_ready else "missing",
                "checked": status["checked"] if status else None, "error": status.get("error") if status else None}

    def set_provider_check(self, model, state, error=None):
        self.provider_checks[model] = {"state": state, "checked": timestamp(datetime.now(timezone.utc)), "error": error}

    def rank(self, resources, activity, model, provider):
        with self.lock:
            key = self.credentials.key
        method = rank_resources(resources, activity, model, provider, key)
        if provider == "nvidia" and method in {"NVIDIA API", "Activity rules (model unavailable)"}:
            with self.lock:
                if key == self.credentials.key:
                    if method == "NVIDIA API":
                        self.set_provider_check(model, "connected")
                    else:
                        old_status = self.provider_checks.get(model, {})
                        self.set_provider_check(model, "failed", old_status.get("error") or "Recent scoring failed. Use Test NVIDIA connection for details.")
        return method

    def request_priorities(self, workspace, force=False):
        workspace_id = workspace["id"]
        if workspace_id in self.priority_pending:
            return {"queued": True}
        previous = self.priority_cache.get(workspace_id)
        if previous:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(previous["at"])).total_seconds()
            if age < (5 if force else 90):
                return {"queued": False, "priorities": previous}
        if not workspace["resources"]:
            raise UserError("Add at least one resource before scoring priorities.")
        self.priority_pending.add(workspace_id)
        original = deepcopy(workspace["resources"])
        settings = dict(workspace.get("settings", {}))
        activity = deepcopy(workspace.get("activity", []))
        Thread(target=self.priority_worker, args=(workspace, original, settings, activity, self.credentials.key), daemon=True).start()
        return {"queued": True}

    def priority_worker(self, workspace, original, settings, activity, key):
        ranked = deepcopy(original)
        try:
            method = self.rank(ranked, activity, settings.get("model", ""), model_provider(settings))
            scores = {item["id"]: item["priority"] for item in ranked}
            with self.lock:
                if workspace["resources"] == original and workspace.get("settings", {}) == settings and key == self.credentials.key:
                    self.priority_cache[workspace["id"]] = {"method": method, "scores": scores, "at": timestamp(datetime.now(timezone.utc))}
        finally:
            with self.lock:
                self.priority_pending.discard(workspace["id"])

    @staticmethod
    def nvidia_model(model):
        if model == "":
            return NVIDIA_DEFAULT_MODEL
        if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.:/-]+", model) or len(model) > 100:
            raise UserError("Enter an NVIDIA model ID like nvidia/nemotron-3.5-lightning-30b-a3b.")
        return model

    def activity_view(self, workspace):
        history = workspace.get("activity", [])
        times = recent_times(history)
        active = [{"id": item["id"], "name": item["name"], "kind": item["kind"], "target": item["target"], **times[item["id"]]}
                  for item in workspace["resources"] if item["id"] in times]
        active.sort(key=lambda item: item["seconds"], reverse=True)
        catalog = [{key: item[key] for key in ("id", "name", "kind", "target")} for item in workspace["resources"]]
        seen = {item["id"] for item in catalog}
        for visit in reversed(history):
            if visit["resource"] not in seen:
                catalog.append({"id": visit["resource"], "name": visit["name"], "kind": visit["kind"], "target": ""})
                seen.add(visit["resource"])
        return {"totals": active, "resources": catalog, "resource_stats": times,
                "visits": history[::-1], "browser_seen": self.browser_seen}

    def compare(self, workspace, body):
        before, left_visits = self.find_snapshot(workspace, body.get("before"))
        after, right_visits = self.find_snapshot(workspace, body.get("after"))
        return self.diff(before, after) | {"visits": [left_visits, right_visits]}

    @staticmethod
    def diff(before, after):
        left = {resource_key(item): item for item in before["resources"]}
        right = {resource_key(item): item for item in after["resources"]}
        added = [item for key, item in right.items() if key not in left]
        removed = [item for key, item in left.items() if key not in right]
        changed = []
        for key, item in right.items():
            if key not in left:
                continue
            prev = left[key]
            hashes = [snap.get("vault", {}).get(res["id"], {}).get("assets", {}).get("copy")
                      for snap, res in ((before, prev), (after, item))]
            content = bool(all(hashes) and hashes[0] != hashes[1])
            if (content or bool(hashes[0]) != bool(hashes[1]) or any(
                    item.get(f) != prev.get(f) for f in ("name", "priority", "priority_locked", "viewer", "prefer_existing"))):
                change = {"before": prev, "after": item, "content": content}
                if bool(hashes[0]) != bool(hashes[1]):
                    change["copy"] = "added" if hashes[1] else "removed"
                changed.append(change)
        return {"before": before, "after": after, "added": added, "removed": removed, "changed": changed,
                "unchanged": len(right) - len(added) - len(changed)}

    def restore_trace(self, workspace, at):
        path = []
        saved, _ = self.find_snapshot(workspace, at, path)
        resources = saved["resources"]
        heap = MaxHeap(resources)
        frames = []
        # Limit each frame to the visible levels so the replay uses linear space.
        while heap:
            frames.append(heap.visible_positions())
            heap.pop()
        return {"path": path, "frames": frames,
                "resources": [{key: item[key] for key in ("name", "kind", "priority")}
                              for item in resources]}

    def setup_check(self):
        tick = int(time.monotonic())
        active_groups = [value for value in self.capture_sources.values() if tick - value["tick"] <= 95]
        return setup_report(
            ROOT, self.origin, self.data_path, self.pairing_file.is_file(),
            active_groups, self.vault.protection.status(), "darwin" if MAC else sys.platform,
        )

    def reload_after_restore(self):
        self.projects = json.loads(self.data_path.read_text(encoding="utf-8"))
        self.vault = Vault(self.data_path, self.projects)
        self.search_index.clear()
        self.indices = {}
        for workspace in self.projects:
            index = SnapshotIndex()
            for item in workspace["snapshots"]:
                index.insert(item["at"], item)
            self.indices[workspace["id"]] = index
        self.priority_cache.clear()
        self.priority_pending.clear()
        self.auto_attempts.clear()
        self.signals.clear()
        if self.session_path.is_file():
            try:
                loaded_session = json.loads(self.session_path.read_text(encoding="utf-8"))
                self.session = loaded_session if isinstance(loaded_session, dict) else None
            except (OSError, ValueError):
                self.session = None
        else:
            self.session = None

    def reset_demo(self, body):
        if body.get("confirm") is not True:
            raise UserError("Confirm resetting the isolated Vigilant demo workspace.")
        name, existing = normalize_demo_workspace_name(self.projects)
        if existing and any(r["status"] == "Running" and r["workspace"] == existing["id"] for r in self.restores.values()):
            raise UserError("Wait for the active restore in the demo workspace to finish.")
        fresh = seed_projects(self.origin)[0]
        fresh["name"] = name
        fresh["description"] = "Isolated Vigilant demo workspace"
        fresh["demo"] = True
        previous_projects = list(self.projects)
        previous_index = self.indices.get(existing["id"]) if existing else None
        if existing:
            fresh["id"] = existing["id"]
            pos = self.projects.index(existing)
            self.projects[pos] = fresh
        else:
            self.projects.append(fresh)
        try:
            self.persist()
        except OSError:
            self.projects = previous_projects
            if existing and previous_index is not None:
                self.indices[existing["id"]] = previous_index
            raise
        index = SnapshotIndex()
        for saved in fresh["snapshots"]:
            index.insert(saved["at"], saved)
        self.indices[fresh["id"]] = index
        self.priority_cache.pop(fresh["id"], None)
        self.vault.reindex(self.projects)
        return {"id": fresh["id"], "replaced": bool(existing), "state": self.view()}

    def import_workspace(self, body):
        name = string_field(body, "name", 60)
        if any(p["name"].casefold() == name.casefold() for p in self.projects):
            raise UserError("Choose a new workspace name.")
        try:
            parsed = validate_workspace_bundle(body.get("bundle"))
        except ValueError as error:
            raise UserError(str(error)) from None
        data, preview = parsed["workspace"], parsed["preview"]
        raw_root = body.get("project_root", "")
        if not isinstance(raw_root, str):
            raise UserError("Enter a valid replacement project root.")
        project_root = None
        if preview["needs_root"] or raw_root.strip():
            if not raw_root.strip():
                raise UserError("Confirm a replacement project root for relative paths.")
            if body.get("confirm_root") is not True:
                raise UserError("Confirm the replacement project root before importing.")
            project_root = local_path(raw_root.strip())
            if not project_root.is_dir():
                raise UserError("The replacement project root folder does not exist on this device.")
        id_by_key = {}

        def build_item(row):
            target = resolve_imported_target(row, self.origin, project_root)
            item = clean_resource({"kind": row["kind"], "name": row["name"], "target": target, "priority": row["priority"]})
            if "base_priority" in row:
                item["base_priority"] = row["base_priority"]
            if row.get("priority_locked"):
                item["priority_locked"] = True
            key = resource_key(item)
            if key in id_by_key:
                item["id"] = id_by_key[key]
            else:
                id_by_key[key] = item["id"]
            return item

        try:
            working = [build_item(row) for row in data["resources"]]
            snaps = []
            for snap in sorted(data["snapshots"], key=lambda s: s["at"]):
                s_items = [build_item(row) for row in snap["resources"]]
                entry = {"name": snap["name"], "at": snap["at"], "resources": s_items,
                         "source": snap["source"], "ranking": snap["ranking"], "reason": snap["reason"]}
                if snaps:
                    changes = self.diff(snaps[-1], entry)
                    entry["changes"] = {k: len(changes[k]) for k in ("added", "removed", "changed")}
                snaps.append(entry)
        except ValueError as error:
            raise UserError(str(error)) from None

        imported = project(name, data["description"] or "Imported portable workspace", working, snaps)
        self.projects.append(imported)
        try:
            self.persist()
        except OSError:
            self.projects.pop()
            raise
        index = SnapshotIndex()
        for saved in snaps:
            index.insert(saved["at"], saved)
        self.indices[imported["id"]] = index
        statuses = [{"name": item["name"], "kind": item["kind"], "status": check_resource(item)[0]} for item in working]
        return {"id": imported["id"], "state": self.view(), "summary": {
            "snapshots": len(snaps), "resources": len(working),
            "ready": sum(1 for row in statuses if row["status"] == "Ready"),
            "missing": sum(1 for row in statuses if row["status"] == "Missing"),
            "unverified": sum(1 for row in statuses if row["status"] == "Unverified"),
        }}

    def lab_state(self, workspace, at=None, candidate=None):
        index = self.indices[workspace["id"]]
        newest = next(index.newest_first(), None)
        target_at = at if isinstance(at, str) and at else (newest["at"] if newest else None)
        avl_info = {"total_snapshots": len(workspace["snapshots"]), "tree_height": safe_tree_height(index.root),
                    "path": [], "visited": 0, "snapshot_name": "", "at": ""}
        heap_trace = {"path": [], "frames": [], "resources": []}
        if target_at:
            path = []
            saved, visited = self.find_snapshot(workspace, target_at, path)
            avl_info.update(path=path, visited=visited, snapshot_name=saved["name"], at=saved["at"])
            heap_trace = self.restore_trace(workspace, target_at)
        tree = workspace_tree(workspace["name"], workspace["resources"]).to_dict()
        existing_keys = {resource_key(item) for item in workspace["resources"]}
        keys_info = [{"name": item["name"], "kind": item["kind"], "key": f"{resource_key(item)[0]}:{resource_key(item)[1]}"}
                     for item in workspace["resources"]]
        dup_check = None
        if isinstance(candidate, dict):
            try:
                probe = clean_resource({
                    "kind": candidate.get("kind", "tab"),
                    "name": candidate.get("name") or "Candidate resource",
                    "target": candidate.get("target", ""),
                    "priority": 50,
                })
                key = resource_key(probe)
                dup_check = {"duplicate": key in existing_keys, "key": f"{key[0]}:{key[1]}"}
            except UserError as error:
                dup_check = {"error": str(error)}
        ws_jobs = [job for job in self.jobs.values() if job.get("workspace") == workspace["id"]]
        ws_jobs.sort(key=lambda j: j.get("seq", 0))
        pending = [{k: job.get(k) for k in ("id", "name", "status", "ahead", "reason")}
                   for job in ws_jobs if job.get("status") == "Queued"]
        recent = [{k: job.get(k) for k in ("id", "name", "status", "at", "reused", "reason")}
                  for job in ws_jobs if job.get("status") != "Queued"][-5:]
        recent.reverse()
        return lab_payload(workspace, tree, keys_info, self.vault.stats(),
                           {"pending": pending, "recent": recent}, avl_info, heap_trace, dup_check)

    def import_pack(self, body):
        name = string_field(body, "name", 60)
        if any(p["name"].casefold() == name.casefold() for p in self.projects):
            raise UserError("Choose a new workspace name.")
        path = local_path(string_field(body, "target", 4096))
        if self.vault.protection.locked:
            raise UserError("Unlock the destination vault first.")
        run_id = uuid4().hex
        original = set(self.vault.sizes)
        items, staged, links = [], {}, {}
        with tempfile.TemporaryDirectory(dir=self.data_path.parent) as tmp:
            for kind, label, priority, ext, blobs, linked, cursor in unpack(path, body.get("password"), Path(tmp), FILE_TYPES):
                item = resource(kind, label, "imported" + ext, priority)
                item.update(cursor)
                links[item["id"]] = linked
                items.append(item)
                staged[item["id"]] = blobs
            try:
                entries = self.vault.install(staged)
                for item in items:
                    entry = entries[item["id"]]
                    if "error" in entry:
                        raise VaultError(entry["error"])
                    item["target"] = str(self.vault.recover(item, entry, run_id))
                for item in list(items):
                    for kind, label, rel, priority, cursor in links[item["id"]]:
                        target = Path(item["target"]) if rel == "." else Path(item["target"]) / safe_relative(rel)
                        items.append(resource(kind, label, str(target), priority) | cursor)
                saved = snapshot("Imported offline copies", items, datetime.now(timezone.utc))
                saved["vault"] = entries
                imported = project(name, "Imported from an encrypted transfer", items, [saved])
                self.projects.append(imported)
                try:
                    self.persist()
                except OSError:
                    self.projects.pop()
                    raise
            except (VaultError, OSError):
                for digest in set(self.vault.sizes) - original:
                    (self.vault.root / digest).unlink(missing_ok=True)
                    self.vault.sizes.pop(digest, None)
                shutil.rmtree(self.vault.exports / run_id, ignore_errors=True)
                self.vault.reindex(self.projects)
                raise
        index = SnapshotIndex()
        index.insert(saved["at"], saved)
        self.indices[imported["id"]] = index
        self.vault.reindex(self.projects)
        return {"id": imported["id"], "state": self.view()}

    def file_history(self, workspace, body):
        rid = string_field(body, "id", 32)
        member = body.get("member")
        rows, members = [], set()
        for saved in self.indices[workspace["id"]].newest_first():
            entry = saved.get("vault", {}).get(rid, {})
            assets = entry.get("assets", {})
            digest = assets.get("copy")
            if not digest:
                continue
            size = entry.get("bytes", self.vault.sizes.get(digest, 0))
            if entry.get("tree"):
                try:
                    files, _ = manifest_files(self.vault.read(digest), assets)
                except VaultError:
                    continue
                members.update(files)
                if member:
                    digest = files.get(member)
                    if not digest:
                        continue
                    size = self.vault.sizes.get(digest, 0)
            elif member:
                continue
            rows.append({"name": saved["name"], "at": saved["at"], "size": size,
                         "same": bool(rows and rows[-1]["digest"] == digest), "digest": digest})
        for row in rows:
            row.pop("digest")
        return {"versions": rows, "members": sorted(members)}

    def protect(self, body):
        mode = body.get("mode")
        if self.queue.unfinished_tasks or any(r["status"] == "Running" for r in self.restores.values()):
            raise UserError("Wait for saves and restores to finish first.")
        if mode == "lock":
            self.vault.protection.key = None
            self.search_index.clear()
        elif mode in {"enable", "unlock"}:
            try:
                self.vault.protection.unlock(self.vault, body.get("password"), mode == "enable")
            except VaultError as exc:
                raise UserError(str(exc)) from None
        else:
            raise UserError("Choose a valid vault action.")
        return self.view()

    def vault_status(self, saved):
        rows = []
        for item in saved["resources"]:
            entry = saved.get("vault", {}).get(item["id"], {})
            assets = entry.get("assets", {})
            digest = assets.get("copy")
            roles = [role for role, key in assets.items()
                     if role in ("copy", "text", "preview", "layout") and key in self.vault.sizes
                     and (self.vault.root / key).is_file()]
            issue = entry.get("error", "")
            if digest and "copy" not in roles:
                issue = "Offline copy missing"
            if "copy" in roles:
                label = "Offline PDF" if item["kind"] == "tab" else "Saved version"
                if entry.get("tree"):
                    label = f'{entry["files"]} files · {entry["skipped"]} excluded'
                    if any(key not in self.vault.sizes for key in assets.values()):
                        issue = "Some folder contents are unavailable"
            elif item["kind"] == "tab":
                label = "Skip website"
            elif item["kind"] == "application" and item["target"].startswith(APP_PREFIX):
                label = "Request app launch"
            else:
                label = "Open original" if Path(item["target"]).exists() else "Missing original"
            rows.append({"id": item["id"], "name": item["name"], "kind": item["kind"], "roles": roles,
                         "size": entry.get("bytes", self.vault.sizes.get(digest, 0)), "label": label, "issue": issue,
                         "warning": entry.get("warning", ""), "priority": item["priority"]})
        return {"rows": sorted(rows, key=lambda row: -row["priority"]), "stats": self.vault.stats(),
                "pinned": saved.get("pinned", False), "folder": str(self.vault.exports.resolve())}

    def follow_up_restore(self, workspace, body, action):
        previous = self.restores.get(string_field(body, "run", 32))
        if not previous or previous["workspace"] != workspace["id"]:
            raise UserError("No matching restore in this workspace.")
        if action == "stop-restore":
            if previous["status"] == "Running":
                if not previous["preview"]:
                    self.checkpoint(restore=None)
                previous["stopping"] = True
            return {"status": previous["status"]}
        if previous["status"] == "Running" or previous.get("continued"):
            raise UserError("Wait for the current restore to finish or start another preview.")
        if action == "restore-available":
            if not previous["preview"] or previous["status"] != "Complete":
                raise UserError("Preview the snapshot first.")
            targets = {step["resource"]["id"] for step in previous["steps"] if step["outcome"] != "Missing"}
        else:
            if previous["preview"]:
                raise UserError("Choose a restore with failed or pending items.")
            finished = {step["resource"]["id"] for step in previous["steps"] if step["outcome"] != "Failed"}
            targets = set(previous["targets"]) - finished
        if not targets:
            raise UserError("There are no remaining resources to open.")
        working = previous["at"] is None
        if working and previous.get("revision") != self.revision(workspace["resources"]):
            raise UserError("Working copy changed. Review the updated resources before opening them.")
        result = self.start_restore(workspace, {"at": previous["at"], "offline": previous.get("offline", False)},
                                    targets, working=working)
        previous["continued"] = result["id"]
        return result

    def start_restore(self, workspace, body, targets=None, working=False):
        if any(run["status"] == "Running" for run in self.restores.values()):
            raise UserError("A restore is already in progress.")
        if working:
            saved, visited = {"name": "Working copy", "at": None, "resources": workspace["resources"]}, 0
        else:
            saved, visited = self.find_snapshot(workspace, body.get("at"))
        preview = body.get("preview") is True
        resources = [item for item in saved["resources"] if targets is None or item["id"] in targets]
        run = {"id": uuid4().hex, "workspace": workspace["id"], "name": saved["name"],
               "at": saved["at"], "targets": [item["id"] for item in resources],
               "status": "Running", "total": len(resources), "preview": preview,
               "visits": visited, "steps": []}
        entries = None
        if body.get("offline") is True and not preview:
            if self.vault.protection.locked:
                raise UserError("Unlock the vault to restore offline.")
            entries = saved.get("vault", {})
            run["offline"] = True
        if not preview:
            run["revision"] = self.revision(saved["resources"])
            self.checkpoint(recovery=None, restore=self.launch_record(run, run["targets"]))
        self.restores[run["id"]] = run
        Thread(target=self.restore_worker, args=(run, deepcopy(resources), entries), daemon=True).start()
        return deepcopy(run)

    @staticmethod
    def launch_record(run, pending, uncertain=None):
        return {"workspace": run["workspace"], "at": run["at"], "offline": run.get("offline", False),
                "pending": pending, "uncertain": uncertain, "revision": run.get("revision")}

    def restore_worker(self, run, resources, entries=None):
        try:
            self.process_restore(run, resources, entries)
        except OSError:
            with self.lock:
                run["status"] = "Interrupted"
                run["error"] = "Could not record restore progress. Check available disk space."

    def process_restore(self, run, resources, entries):
        heap = MaxHeap(resources)
        pending = dict.fromkeys(run["targets"])
        # Resolve nested paths even when a terminal outranks the project itself.
        tree = None
        restored_root = None
        if entries:
            original, _ = self.find_snapshot(self.find_project(run["workspace"]), run["at"])
            tree = next((r for r in original["resources"] if entries.get(r["id"], {}).get("tree")), None)
        while heap:
            with self.lock:
                if run.get("stopping"):
                    if not run["preview"]:
                        self.checkpoint(restore=None)
                    run["status"] = "Stopped"
                    return
                item = heap.pop()
                if not run["preview"] and self.session is not None:
                    # Record the uncertain launch before asking the OS to open anything.
                    pending.pop(item["id"])
                    self.checkpoint(restore=self.launch_record(run, list(pending), item["id"]))
            outcome, message = "", ""
            if run["preview"]:
                outcome, message = check_resource(item)
            else:
                try:
                    entry = (entries or {}).get(item["id"], {})
                    nested = None
                    if (tree and item["kind"] in FOLDERS | {"terminal", "editor-file", "pdf", "document"}
                            and (tree["id"] == item["id"] or not entry.get("assets"))):
                        try:
                            nested = Path(item["target"]).relative_to(tree["target"])
                        except ValueError:
                            pass
                    if nested is not None and ".." not in nested.parts:
                        if restored_root is None:
                            with self.lock:
                                restored_root = self.vault.recover(tree, entries[tree["id"]], run["id"])
                        path = restored_root / nested
                        if not path.exists():
                            raise VaultError("This path was excluded from the folder backup.")
                        outcome, message = "Recovered", str(path)
                        launch(item | {"target": str(path), "viewer": None})
                    elif "copy" in entry.get("assets", {}):
                        with self.lock:
                            path = self.vault.recover(item, entry, run["id"])
                        outcome, message = "Recovered", str(path)
                        kind = "pdf" if item["kind"] == "tab" else item["kind"]
                        launch(item | {"target": str(path), "kind": kind, "viewer": None})
                    elif entries is not None and item["kind"] == "tab":
                        outcome, message = "Skipped", "No offline page saved"
                    else:
                        launch(item)
                        outcome = "Launch requested"
                except (UserError, VaultError, OSError, RuntimeError, AttributeError, ValueError) as error:
                    if outcome == "Recovered":
                        outcome, message = "Saved only", f"{message} (viewer unavailable)"
                    else:
                        outcome, message = "Failed", str(error)
            with self.lock:
                run["steps"].append({"resource": item, "outcome": outcome, "message": message,
                                     "remaining": heap.remaining()})
            if heap:
                time.sleep(0.08 if run["preview"] else 0.3)
        with self.lock:
            if not run["preview"]:
                self.checkpoint(restore=None)
            run["status"] = "Complete"

    def dispatch(self, route, body):
        if route == "windows":
            with self.lock:
                self.find_project(body.get("workspace"))
            if not self.desktop:
                raise UserError("Open windows is available when the helper is running on Windows.")
            try:
                return {"windows": launchable_apps(self.desktop.open_windows(suggest_apps=True))}
            except OSError as error:
                raise UserError(str(error)) from None
        if route == "forget-nvidia":
            with self.lock:
                workspace = self.find_project(body.get("workspace"))
                if MAC or body.get("confirm") is not True:
                    raise UserError("Confirm removal of the Windows key.")
                self.credentials.forget()
                self.provider_checks.clear()
                self.priority_cache.clear()
                return {"status": self.provider_status(workspace)}
        if route in {"test-nvidia", "replace-nvidia"}:
            with self.lock:
                workspace = self.find_project(body.get("workspace"))
                stored = self.credentials.key
            model = self.nvidia_model(body.get("model", ""))
            change = route == "replace-nvidia"
            if MAC and change:
                raise UserError("Set CONTEXTOS_NVIDIA_API_KEY in Terminal before starting ContextOS.")
            candidate = body.get("key") if change else stored
            if change and (not isinstance(candidate, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{16,512}", candidate)):
                raise UserError("Paste a valid NVIDIA API key.")
            try:
                sample = [{"kind": "editor", "manual": 75, "seconds": 120, "visits": 2}]
                if candidate:
                    nvidia_scores(model, sample, candidate)
                else:
                    nvidia_scores(model, sample)
            except NvidiaError as error:
                if not change:
                    with self.lock:
                        if stored == self.credentials.key:
                            self.set_provider_check(model, "failed", str(error))
                raise UserError(str(error)) from None
            with self.lock:
                if change:
                    if stored != self.credentials.key:
                        raise UserError("The key changed during verification. Try again.")
                    try:
                        self.credentials.replace(candidate)
                    except OSError:
                        raise UserError("Windows could not protect the key. You can still use the PowerShell environment method.") from None
                    self.provider_checks.clear()
                    self.priority_cache.clear()
                elif stored != self.credentials.key:
                    raise UserError("The key changed while the test was running. Test the new key again.")
                self.set_provider_check(model, "connected")
                return {"model": model, "status": self.provider_status(workspace, model)}
        if route in {"pick-editor-file", "pick-document", "pick-application", "pick-folder", "document-viewers", "capture-explorer"}:
            with self.lock:
                self.find_project(body.get("workspace"))
            if route == "capture-explorer":
                try:
                    return {"folders": mac_desktop.folders() if MAC else explorer_locations()}
                except OSError as error:
                    raise UserError(str(error)) from None
            try:
                if MAC and route != "document-viewers":
                    selected = mac_desktop.pick(route)
                elif route in {"pick-editor-file", "pick-application", "pick-folder"}:
                    if not self.desktop:
                        raise UserError("The chooser requires a Windows desktop.")
                    selected = pick_local_file(route)
                else:
                    selected = pick_document() if route == "pick-document" else string_field(body, "target", 4096)
            except (subprocess.SubprocessError, OSError, ValueError):
                raise UserError("Could not open the file chooser. Enter the local file path instead.") from None
            if not selected:
                return {"selected": False}
            path = local_path(selected)
            if route == "pick-editor-file":
                if not path.is_file():
                    raise UserError("Choose an existing file.")
                return {"selected": True, "target": str(path), "name": path.name}
            if route == "pick-folder":
                if not path.is_dir():
                    raise UserError("Choose an existing local folder.")
                return {"selected": True, "target": str(path), "name": path.name or str(path)}
            if route == "pick-application":
                if not installed_application(path):
                    raise UserError("Choose an installed .app bundle." if MAC else "Choose an existing Windows application ending in .exe.")
                return {"selected": True, "target": str(path), "name": path.stem}
            if path.suffix.lower() not in DOCUMENT_SUFFIXES or not path.is_file():
                raise UserError("Choose an existing PDF, DOCX, or DOC file.")
            if MAC:
                return {"selected": True, "target": str(path), "name": path.stem,
                        "viewers": mac_desktop.viewers(path), "viewer_warning": "Choose an installed viewer or use the default app."}
            warning = ""
            try:
                windows = self.desktop.open_windows() if self.desktop else []
            except OSError:
                windows = []
                warning = "Windows could not check for open viewers. You can still choose an installed viewer or the default app."
            return {"selected": True, "target": str(path), "name": path.stem,
                    "viewers": document_viewers(path, windows), "viewer_warning": warning}
        with self.lock:
            if route == "setup-check":
                return self.setup_check()
            if route == "search":
                query = string_field(body, "query", 200)
                ws_id = body.get("workspace")
                if ws_id:
                    self.find_project(ws_id)
                limit = body.get("limit", 25)
                if type(limit) is not int or not 1 <= limit <= 100:
                    raise UserError("Choose a result limit from 1 to 100.")
                try:
                    self.search_index.sync(self.projects, self.vault, ws_id or None)
                    results = self.search_index.search(query, ws_id or None, limit)
                except VaultError as exc:
                    raise UserError(str(exc)) from None
                return {"query": query, "indexed": self.search_index.count(), "results": results}
            if route == "vault-health":
                return vault_health(self.vault, self.projects, verify_hashes=body.get("verify") is True)
            if route == "vault-prune":
                if body.get("confirm") is not True:
                    raise UserError("Confirm pruning unreferenced vault blobs.")
                return prune_orphan_blobs(self.vault, self.projects)
            if route in {"ssd-backup", "ssd-verify", "ssd-restore"}:
                if self.queue.unfinished_tasks or any(r["status"] == "Running" for r in self.restores.values()):
                    raise UserError("Wait for active saves and restores to finish first.")
                target = local_path(string_field(body, "target", 4096))
                try:
                    if route == "ssd-backup":
                        return ssd_backup(self.data_path, self.vault, target)
                    if route == "ssd-verify":
                        return ssd_verify(target, self.data_path.name)
                    if body.get("confirm") is not True:
                        raise UserError("Confirm replacing local workspaces and vault from this backup.")
                    result = ssd_restore(target, self.data_path, self.vault)
                    self.reload_after_restore()
                    return result | {
                        "encrypted": self.vault.protection.status()["encrypted"],
                        "locked": self.vault.protection.locked,
                        "state": self.view(),
                    }
                except (VaultError, OSError) as exc:
                    raise UserError(str(exc) if isinstance(exc, VaultError) else "SSD operation failed. Check disk space and permissions.") from None
            if route == "reset-demo":
                return self.reset_demo(body)
            if route == "import-workspace-preview":
                try:
                    return validate_workspace_bundle(body.get("bundle"))["preview"]
                except ValueError as error:
                    raise UserError(str(error)) from None
            if route == "import-workspace":
                return self.import_workspace(body)
            if route == "new-project":
                name = string_field(body, "name", 60)
                description = body.get("description", "")
                if not isinstance(description, str) or len(description) > 140:
                    raise UserError("The description can contain up to 140 characters.")
                if any(item["name"].casefold() == name.casefold() for item in self.projects):
                    raise UserError("A workspace already uses that name.")
                workspace = project(name, description.strip(), [], [])
                self.projects.append(workspace)
                try:
                    self.persist()
                except OSError:
                    self.projects.pop()
                    raise
                self.indices[workspace["id"]] = SnapshotIndex()
                return {"id": workspace["id"], "state": self.view()}
            workspace = self.find_project(body.get("workspace"))
            if route in {"session-position", "dismiss-session", "resume-session"}:
                return self.session_action(route, workspace, body)
            if route in {"add", "edit", "relink", "remove", "undo", "redo", "load", "import-tabs", "import-resources"}:
                return self.update_workspace(workspace, route, body)
            if route == "activity":
                return self.activity_view(workspace)
            if route == "settings":
                return self.update_settings(workspace, body)
            if route == "provider-status":
                return self.provider_status(workspace)
            if route in {"capture-tabs", "capture-editor"}:
                return self.capture_view("Browser" if route == "capture-tabs" else "VS Code")
            if route == "refresh-priorities":
                return self.request_priorities(workspace, force=True)
            if route == "priority-status":
                return {"queued": workspace["id"] in self.priority_pending,
                        "priorities": self.priority_cache.get(workspace["id"]), "provider": self.provider_status(workspace)}
            if route == "pairing":
                return {"key": self.pairing_key(create=True)}
            if route in {"vault-export", "vault-import"}:
                try:
                    if route == "vault-import":
                        return self.import_pack(body)
                    saved, _ = self.find_snapshot(workspace, body.get("at"))
                    return export_pack(self.vault, saved, body.get("password"))
                except VaultError as exc:
                    raise UserError(str(exc)) from None
            if route == "vault-protect":
                return self.protect(body)
            if route == "vault-history":
                if self.vault.protection.locked:
                    raise UserError("Unlock the vault to view versions.")
                if body.get("member") is not None and not isinstance(body["member"], str):
                    raise UserError("Choose a file.")
                return self.file_history(workspace, body)
            if route == "vault-diff":
                if self.vault.protection.locked:
                    raise UserError("Unlock the vault to compare versions.")
                rid = string_field(body, "id", 120)
                member = body.get("member", "")
                if not isinstance(member, str) or len(member) > 1000:
                    raise UserError("Choose a valid file.")
                older_snap, _ = self.find_snapshot(workspace, body.get("from_at"))
                newer_snap, _ = self.find_snapshot(workspace, body.get("to_at"))
                older_entry = older_snap.get("vault", {}).get(rid)
                newer_entry = newer_snap.get("vault", {}).get(rid)
                try:
                    return file_version_diff(
                        self.vault, older_entry, newer_entry,
                        member=member, from_label=older_snap["at"], to_label=newer_snap["at"],
                    )
                except VaultError as exc:
                    raise UserError(str(exc)) from None
            if route == "vault-folder":
                self.vault.exports.mkdir(parents=True, exist_ok=True)
                if MAC:
                    mac_desktop.launch("explorer", self.vault.exports.resolve())
                else:
                    os.startfile(self.vault.exports.resolve())
                return {"ok": True}
            if route in {"vault", "vault-pin", "vault-limit", "vault-copy"}:
                saved, _ = self.find_snapshot(workspace, body.get("at"))
                try:
                    if route == "vault-limit":
                        self.vault.set_limit(body.get("mib"))
                    elif route == "vault-pin":
                        old = saved.get("pinned", False)
                        saved["pinned"] = body.get("pinned") is True
                        try:
                            self.persist()
                        except OSError:
                            saved["pinned"] = old
                            raise
                        self.vault.reindex(self.projects)
                    elif route == "vault-copy":
                        rows = saved["resources"]
                        item = rows[self.resource_position(rows, body.get("id"))]
                        entry = saved.get("vault", {}).get(item["id"], {})
                        role = body.get("role")
                        if role not in ("copy", "text", "preview", "layout"):
                            raise UserError("Select a valid offline format.")
                        if body.get("member"):
                            member = string_field(body, "member", 1000)
                            if not entry.get("tree"):
                                raise UserError("Choose a project folder.")
                            files, _ = manifest_files(self.vault.read(entry["assets"]["copy"]), entry["assets"])
                            if member not in files:
                                raise UserError("This file is unavailable in that version.")
                            path = self.vault.exports / uuid4().hex / safe_relative(member)
                            path.parent.mkdir(parents=True, exist_ok=True)
                            data = self.vault.read(files[member])
                            with path.open("xb") as out:
                                out.write(data)
                        else:
                            path = self.vault.recover(item, entry, uuid4().hex, role)
                        return {"path": str(path)}
                except VaultError as exc:
                    raise UserError(str(exc)) from None
                return self.vault_status(saved)
            if route == "snapshot":
                saved, visited = self.find_snapshot(workspace, body.get("at"))
                return {"snapshot": saved, "visits": visited}
            if route == "restore-trace":
                return self.restore_trace(workspace, body.get("at"))
            if route == "lab-state":
                return self.lab_state(workspace, body.get("at"), body.get("candidate"))
            if route == "export-workspace-preview":
                requested = body.get("project_root")
                if requested is not None and not isinstance(requested, str):
                    raise UserError("Enter a valid project root path.")
                try:
                    return build_workspace_export(workspace, self.origin, requested)
                except ValueError as error:
                    raise UserError(str(error)) from None
            if route == "open-resource":
                at = body.get("at")
                resources = self.find_snapshot(workspace, at)[0]["resources"] if at else workspace["resources"]
                item = resources[self.resource_position(resources, body.get("id"))]
                try:
                    launch(item)
                except (OSError, RuntimeError, AttributeError):
                    raise UserError("Could not open this resource. Check the app and path.") from None
                return {"ok": True}
            if route == "save":
                return self.enqueue(workspace, body)
            if route == "compare":
                return self.compare(workspace, body)
            if route in {"stop-restore", "retry-restore", "restore-available"}:
                return self.follow_up_restore(workspace, body, route)
            if route == "restore":
                if body.get("at") == "latest":
                    newest = next(self.indices[workspace["id"]].newest_first(), None)
                    if not newest:
                        raise UserError("Save a snapshot first.")
                    body = body | {"at": newest["at"]}
                return self.start_restore(workspace, body)
            if route == "teleport":
                if any(run["status"] == "Running" for run in self.restores.values()):
                    raise UserError("A restore is already in progress.")
                at = body.get("at")
                if at == "latest":
                    newest = next(self.indices[workspace["id"]].newest_first(), None)
                    if not newest:
                        raise UserError("Save a snapshot first.")
                    at = newest["at"]
                if body.get("offline") is True and self.vault.protection.locked:
                    raise UserError("Unlock the vault to teleport offline.")
                updated = self.update_workspace(workspace, "load", {"at": at})
                run = self.start_restore(workspace, {"at": at, "offline": body.get("offline") is True})
                return {"state": updated, "at": at, "run": run}
            raise UserError("Unknown action.")

    def document_path(self, params):
        with self.lock:
            workspace = self.find_project(params.get("workspace", [None])[0])
            saved_at = params.get("at", [None])[0]
            resources = self.find_snapshot(workspace, saved_at)[0]["resources"] if saved_at else workspace["resources"]
            position = self.resource_position(resources, params.get("id", [None])[0])
            item = resources[position]
        if item["kind"] not in {"pdf", "document"}:
            raise UserError("Choose a saved document.")
        path = local_path(item["target"]).resolve()
        local_path(str(path))
        if path.suffix.lower() not in DOCUMENT_SUFFIXES or not path.is_file():
            raise UserError("The saved document is unavailable.")
        return path

    def pdf_preview(self, params):
        path = self.document_path(params)
        if path.suffix.lower() != ".pdf":
            raise UserError("Choose a PDF resource.")
        with path.open("rb") as stream:
            contents = stream.read(32 * 1024 * 1024 + 1)
        if len(contents) > 32 * 1024 * 1024 or b"%PDF-" not in contents[:1024]:
            raise UserError("Open this PDF in your desktop viewer to see it.")
        return contents


DEMO_PAGES = {
    "dashboard": ("Vigilant dashboard", "Local demo", "Vigilant shows the health of a sample backend. This page is bundled with ContextOS for offline restores."),
    "reference": ("API reference", "Vigilant", "GET /health checks service availability. GET /events lists recent events. These are example routes for the demo."),
    "issues": ("Issue board", "Vigilant", "Open issue 12: Add a release notes page to the dashboard workspace."),
    "releases": ("Release notes", "Vigilant", "This is the tab added between the first and second snapshots."),
    "lab": ("Heap exercises", "DSA Lab", "Insert 20, 70, and 40 into a max heap. Predict the order in which the three values will come out."),
}

DEMO_DETAILS = {
    "dashboard": '''<div class="demo-stats"><div><strong>3</strong> monitored services</div><div><strong>3/3</strong> healthy</div><div><strong>42 ms</strong> sample response</div></div>
      <section class="demo-data"><h2>Service health</h2><ul><li>Web dashboard <span>Healthy</span></li><li>Backend API <span>Healthy</span></li><li>Event store <span>Healthy</span></li></ul></section>
      <div class="demo-links"><a class="button" href="/demo/reference">API reference</a><a class="button" href="/demo/issues">Issue board</a></div>''',
    "reference": '''<div class="demo-data"><h2>Endpoints</h2><details open><summary>GET /health</summary><p>Returns service availability. Example response: status is healthy.</p></details><details><summary>GET /events</summary><p>Returns the latest backend events in timestamp order.</p></details></div>''',
    "issues": '''<div class="demo-data"><h2>Open issues</h2><details open><summary>No. 12 Â· Add release notes</summary><p>Capture the release notes tab in a second workspace snapshot.</p><a href="/demo/releases">Open release notes</a></details><details><summary>No. 13 Â· Validate the restore order</summary><p>Use the five-resource snapshot to verify the max heap order.</p></details></div>''',
    "releases": '''<div class="demo-data"><h2>Dashboard demo release</h2><ul><li>Offline dashboard pages <span>Available</span></li><li>Snapshot comparison <span>Available</span></li><li>Restore walkthrough <span>Available</span></li></ul></div>''',
    "lab": '''<div class="demo-data"><h2>Max-heap exercise</h2><details><summary>Show the result</summary><p>The removal order is 70, 40, then 20.</p></details></div>''',
}


class Handler(BaseHTTPRequestHandler):
    def valid_host(self):
        return self.headers.get("Host") == urlsplit(self.server.app.origin).netloc

    def send(self, status, payload, media="application/json; charset=utf-8", embeddable=False, cors=None):
        if not isinstance(payload, bytes):
            payload = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        ancestors = "'self'" if embeddable else "'none'"
        self.send_header("Content-Security-Policy", f"default-src 'self'; frame-src http: https:; base-uri 'none'; frame-ancestors {ancestors}; form-action 'self'")
        if cors:
            self.send_header("Access-Control-Allow-Origin", cors)
            self.send_header("Access-Control-Allow-Methods", "POST")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-ContextOS-Key")
            self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if not self.valid_host() or (self.path.startswith("/api/") and
                self.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site")):
            self.send(403, {"error": "Use the local ContextOS address."})
            return
        url = urlsplit(self.path)
        path = url.path
        app = self.server.app
        static = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
                  "/select-menu.js": ("select-menu.js", "text/javascript"),
                  "/vault.js": ("vault.js", "text/javascript"),
                  "/portable.js": ("portable.js", "text/javascript"),
                  "/restore-lab.js": ("restore-lab.js", "text/javascript"),
                  "/theme.js": ("theme.js", "text/javascript"),
                  "/styles.css": ("styles.css", "text/css"), "/favicon.svg": ("favicon.svg", "image/svg+xml"),
                  "/logo-light.png": ("logo-light.png", "image/png"),
                  "/logo-dark.png": ("logo-dark.png", "image/png")}
        if path in static:
            filename, media = static[path]
            self.send(200, (ROOT / "web" / filename).read_bytes(), media + "; charset=utf-8")
        elif path == "/api/state":
            self.send(200, app.view())
        elif path == "/api/pdf-preview":
            try:
                payload = app.pdf_preview(parse_qs(url.query))
            except (UserError, OSError) as error:
                self.send(404, str(error).encode("utf-8"), "text/plain; charset=utf-8", embeddable=True)
            else:
                self.send(200, payload, "application/pdf", embeddable=True)
        elif path == "/api/word-preview":
            try:
                document = app.document_path(parse_qs(url.query))
                if document.suffix.lower() != ".docx":
                    raise UserError("Open this document in its desktop app to view it.")
                payload = word_text(document)
                self.send(200, {"text": payload})
            except (UserError, OSError, BadZipFile, KeyError, ParseError):
                self.send(404, {"error": "A text preview is unavailable. Open the document in its desktop app."})
        elif path.startswith(("/api/jobs/", "/api/restores/")):
            _, _, kind, item_id = path.split("/", 3)
            with app.lock:
                item = deepcopy((app.jobs if kind == "jobs" else app.restores).get(item_id))
            self.send(200, item) if item else self.send(404, {"error": "This request could not be found."})
        elif path.startswith("/demo/") and path[6:] in DEMO_PAGES:
            title, group, copy = DEMO_PAGES[path[6:]]
            template = (ROOT / "web" / "demo.html").read_text(encoding="utf-8")
            theme = "dark" if parse_qs(url.query).get("theme") == ["dark"] else "light"
            html = (template.replace("{{title}}", title).replace("{{group}}", group).replace("{{copy}}", copy)
                    .replace("{{details}}", DEMO_DETAILS[path[6:]]).replace("{{theme}}", theme))
            self.send(200, html.encode("utf-8"), "text/html; charset=utf-8", embeddable=True)
        else:
            self.send(404, {"error": "Page not found."})

    def do_OPTIONS(self):
        origin = self.headers.get("Origin", "")
        if self.valid_host() and self.path == "/api/browser-focus" and EXTENSION_ORIGIN.fullmatch(origin):
            self.send(204, b"", cors=origin)
        else:
            self.send(403, {"error": "This origin is not supported."})

    def do_POST(self):
        app = self.server.app
        path = urlsplit(self.path).path
        origin = self.headers.get("Origin", "")
        extension = ((path == "/api/browser-focus" and (not origin or EXTENSION_ORIGIN.fullmatch(origin)))
                     or (path == "/api/editor-focus" and not origin))
        cors = origin if extension else None
        if (not self.valid_host() or not (extension or origin == app.origin)
                or self.headers.get_content_type() != "application/json"):
            self.send(403, {"error": "Open ContextOS directly before making changes."})
            return
        if not path.startswith("/api/"):
            self.send(404, {"error": "Page not found."})
            return
        if extension:
            expected_key = app.pairing_key()
            received_key = self.headers.get("X-ContextOS-Key", "")
            if not expected_key or not received_key.isascii() or not secrets.compare_digest(received_key, expected_key):
                self.send(403, {"error": "Pair this extension from Activity settings."}, cors=cors)
                return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            limit = 1024 * 1024 if extension or path in ("/api/import-resources", "/api/import-workspace-preview", "/api/import-workspace") else 65536
            if not 1 <= length <= limit:
                raise ValueError
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, UnicodeError):
            self.send(400, {"error": "Invalid request."})
            return
        try:
            if extension:
                result = app.browser_focus(body) if path == "/api/browser-focus" else app.editor_focus(body)
            else:
                result = app.dispatch(path[5:], body)
        except SnapshotUnavailable as error:
            self.send(400, {"error": str(error), "code": "snapshot_unavailable", "latest": error.latest}, cors=cors)
        except UserError as error:
            self.send(400, {"error": str(error)}, cors=cors)
        except OSError:
            self.send(500, {"error": "Could not write to ContextOS storage."})
        else:
            self.send(200, result, cors=cors)

    def log_message(self, format, *args):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument("--data", type=Path, default=DATA_ROOT / "local-data" / "workspaces.json")
    parser.add_argument("--open", action="store_true", help="Open the dashboard in the default browser.")
    options = parser.parse_args()
    isolate_provider_key()
    with ThreadingHTTPServer(("127.0.0.1", options.port), Handler) as server:
        origin = f"http://127.0.0.1:{server.server_port}"
        server.app = ContextOS(options.data, origin)
        server.app.begin_session()
        print(f"ContextOS is ready at {origin}. Press Ctrl+C to stop.", flush=True)
        if options.open:
            Timer(0.3, webbrowser.open, args=(origin,)).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            server.app.end_session()


if __name__ == "__main__":
    main()
