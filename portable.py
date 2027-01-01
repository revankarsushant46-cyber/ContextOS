"""Setup diagnostics, isolated demo seeding, and portable workspace transfer."""

from datetime import datetime, timezone
from importlib.util import find_spec
import os
from pathlib import Path
import platform
import shutil
import sys

from backups import FOLDERS, VaultError, safe_relative

BUNDLE_FORMAT = "contextos-workspace"
BUNDLE_VERSION = 1
ORIGIN_TOKEN = "{{CONTEXTOS_ORIGIN}}"
MAX_EXPORT_SNAPSHOTS = 200
MAX_EXPORT_RESOURCES = 1000
LOCAL_KINDS = FOLDERS | {"terminal", "editor-file", "pdf", "document"}
APP_PREFIX = "shell:AppsFolder\\"
EXCLUDED_ITEMS = (
    "Credentials & API keys",
    "Pairing keys",
    "Activity & focus history",
    "Offline vault blobs & local backups",
    "Unselected workspaces",
    "Undo/redo stacks & device viewer paths",
)
VALID_KINDS = LOCAL_KINDS | {"tab", "application"}
VALID_SOURCES = {"Manual", "Automatic", "Imported"}


def _default_pdf_viewer():
    """Read-only check for a default PDF handler without launching any app."""
    if sys.platform == "darwin":
        for app in ("/System/Applications/Preview.app", "/Applications/Preview.app"):
            if Path(app).is_dir():
                return True, Path(app).stem
        return False, "Preview.app not found"
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, ".pdf") as key:
                prog_id = winreg.QueryValue(key, "")
            if prog_id:
                with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, f"{prog_id}\\shell\\open\\command") as cmd:
                    value = winreg.QueryValue(cmd, "")
                if value:
                    return True, prog_id
        except OSError:
            pass
        return False, "No registered default PDF handler detected"
    opener = shutil.which("xdg-open")
    return (bool(opener), "xdg-open" if opener else "xdg-open not found")


def _find_editor():
    if sys.platform == "darwin":
        app = Path("/Applications/Visual Studio Code.app")
        return (app.is_dir(), str(app) if app.is_dir() else "Not found in /Applications")
    if os.name == "nt":
        candidates = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Microsoft VS Code" / "Code.exe",
            Path(os.environ.get("ProgramFiles", "")) / "Microsoft VS Code" / "Code.exe",
            Path(os.environ.get("ProgramFiles(x86)", "")) / "Microsoft VS Code" / "Code.exe",
        ]
        for candidate in candidates:
            if candidate.is_absolute() and candidate.is_file():
                return True, str(candidate)
        for name in ("Code.exe", "code.cmd"):
            found = shutil.which(name)
            if found:
                return True, found
        return False, "Not found in standard locations or PATH"
    found = shutil.which("code")
    return (bool(found), found or "code not found on PATH")


def _find_terminal():
    if sys.platform == "darwin":
        app = Path("/System/Applications/Utilities/Terminal.app")
        return (app.is_dir(), str(app) if app.is_dir() else "Terminal.app not found")
    if os.name == "nt":
        wt = shutil.which("wt.exe")
        if wt:
            return True, wt
        cmd = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "cmd.exe"
        return (cmd.is_file(), str(cmd) if cmd.is_file() else "cmd.exe not found")
    for name in ("x-terminal-emulator", "gnome-terminal", "konsole", "xterm"):
        found = shutil.which(name)
        if found:
            return True, found
    return False, "No terminal emulator found on PATH"


def _find_capture_browser():
    if sys.platform == "darwin":
        paths = (
            "/Applications/Google Chrome.app",
            "/Applications/Microsoft Edge.app",
            "/Applications/Brave Browser.app",
        )
        for path in paths:
            if Path(path).is_dir():
                return True, Path(path).stem
        return False, "Chrome or Edge not found in /Applications"
    if os.name == "nt":
        roots = (
            os.environ.get("ProgramFiles", ""),
            os.environ.get("ProgramFiles(x86)", ""),
            os.environ.get("LOCALAPPDATA", ""),
        )
        rels = (
            Path("Google/Chrome/Application/chrome.exe"),
            Path("Microsoft/Edge/Application/msedge.exe"),
            Path("BraveSoftware/Brave-Browser/Application/brave.exe"),
        )
        for base in roots:
            if not base:
                continue
            for rel in rels:
                candidate = Path(base) / rel
                if candidate.is_file():
                    return True, candidate.stem
        return False, "Chrome, Edge, or Brave not found"
    for name in ("google-chrome", "chromium", "microsoft-edge"):
        found = shutil.which(name)
        if found:
            return True, found
    return False, "Chromium browser not found"


def setup_report(root, origin, data_path, pairing_exists, capture_groups, vault_status, active_platform):
    """Build a read-only local readiness report without exposing any secrets."""
    py_ok = sys.version_info >= (3, 11)
    editor_ok, editor_detail = _find_editor()
    terminal_ok, terminal_detail = _find_terminal()
    viewer_ok, viewer_detail = _default_pdf_viewer()
    browser_ok, browser_detail = _find_capture_browser()
    playwright_ok = (
        (root / ".capture/playwright/sync_api/__init__.py").is_file()
        or find_spec("playwright") is not None
    )
    demo_dir = root / "demo"
    demo_ok = (
        (demo_dir / "vigilant").is_dir()
        and (demo_dir / "vigilant-brief.pdf").is_file()
        and (demo_dir / "dsa-lab").is_dir()
    )
    browser_connected = sum(1 for group in capture_groups if group["source"] == "Browser")
    vscode_connected = sum(1 for group in capture_groups if group["source"] == "VS Code")

    checks = [
        {
            "id": "helper",
            "label": "Local helper",
            "status": "ready",
            "detail": f"Running on {origin}",
            "required": True,
        },
        {
            "id": "python",
            "label": "Python runtime",
            "status": "ready" if py_ok else "warning",
            "detail": f"Python {platform.python_version()}" + ("" if py_ok else " (3.11+ recommended)"),
            "required": True,
        },
        {
            "id": "storage",
            "label": "Local workspace store",
            "status": "ready" if data_path.is_file() else "warning",
            "detail": data_path.name if data_path.is_file() else "Not initialized yet",
            "required": True,
        },
        {
            "id": "viewer",
            "label": "Default PDF viewer",
            "status": "ready" if viewer_ok else "warning",
            "detail": viewer_detail,
            "required": True,
        },
        {
            "id": "editor",
            "label": "VS Code editor",
            "status": "ready" if editor_ok else "warning",
            "detail": editor_detail,
            "required": False,
        },
        {
            "id": "terminal",
            "label": "Terminal app",
            "status": "ready" if terminal_ok else "warning",
            "detail": terminal_detail,
            "required": False,
        },
        {
            "id": "demo",
            "label": "Bundled Vigilant demo files",
            "status": "ready" if demo_ok else "missing",
            "detail": "Demo folders and PDF present" if demo_ok else "Missing demo/ assets",
            "required": False,
        },
        {
            "id": "browser_capture",
            "label": "Web capture runtime",
            "status": "ready" if (playwright_ok and browser_ok) else "optional",
            "detail": (
                f"Playwright ready · {browser_detail}"
                if (playwright_ok and browser_ok)
                else "Optional: install Playwright and Chrome/Edge for offline page PDFs"
            ),
            "required": False,
        },
        {
            "id": "extensions",
            "label": "Paired capture extensions",
            "status": "ready" if (browser_connected or vscode_connected) else "optional",
            "detail": (
                f"{browser_connected} browser · {vscode_connected} VS Code active"
                if (browser_connected or vscode_connected)
                else (
                    "Pairing key exists; no active extension reporting right now"
                    if pairing_exists
                    else "Optional: generate a pairing key in Smart saves"
                )
            ),
            "required": False,
        },
        {
            "id": "vault_crypto",
            "label": "Vault encryption support",
            "status": "ready" if vault_status.get("installed") else "optional",
            "detail": (
                ("Encrypted · locked" if vault_status.get("locked") else "Encrypted · unlocked")
                if vault_status.get("encrypted")
                else "Available (optional)"
                if vault_status.get("installed")
                else "Optional cryptography package not installed"
            ),
            "required": False,
        },
    ]
    ready_count = sum(1 for item in checks if item["status"] == "ready")
    warnings = sum(1 for item in checks if item["status"] in {"warning", "missing"})
    return {
        "platform": active_platform,
        "checks": checks,
        "summary": {"ready": ready_count, "total": len(checks), "warnings": warnings},
    }


def detect_project_root(resources, snapshots=()):
    """Infer a common parent directory for local file/folder resources."""
    paths = []
    all_items = [*resources, *(item for snap in snapshots for item in snap.get("resources", []))]
    for item in all_items:
        if item.get("kind") not in LOCAL_KINDS:
            continue
        target = item.get("target", "")
        if not target or target.startswith(APP_PREFIX):
            continue
        path = Path(target)
        if path.is_absolute():
            paths.append(path if item["kind"] in FOLDERS | {"terminal"} else path.parent)
    if not paths:
        return ""
    try:
        common = Path(os.path.commonpath([str(p) for p in paths]))
    except ValueError:
        return ""
    if common.parent == common:
        return ""
    try:
        if common.resolve() == Path.home().resolve():
            return ""
    except OSError:
        pass
    return str(common)


def _relative_posix(target, root_path):
    """Return a validated POSIX relative path if target sits inside root_path."""
    if not root_path:
        return None
    try:
        rel = Path(target).relative_to(root_path)
    except ValueError:
        try:
            rel = Path(target).resolve().relative_to(Path(root_path).resolve())
        except (OSError, ValueError):
            return None
    posix = rel.as_posix()
    if posix == ".":
        return "."
    try:
        safe_relative(posix)
    except VaultError:
        return None
    return posix


def _encode_target(item, origin, root_path):
    kind, target = item["kind"], item["target"]
    if kind == "tab":
        demo_prefix = f"{origin}/demo/"
        if target.startswith(demo_prefix):
            return {"target": ORIGIN_TOKEN + "/demo/" + target[len(demo_prefix):], "relative": False, "demo": True}
        return {"target": target, "relative": False, "demo": False}
    if kind in LOCAL_KINDS and not target.startswith(APP_PREFIX):
        rel = _relative_posix(target, root_path)
        if rel is not None:
            return {"target": rel, "relative": True, "demo": False}
    return {"target": target, "relative": False, "demo": False}


def _export_resource(item, origin, root_path):
    encoded = _encode_target(item, origin, root_path)
    row = {
        "kind": item["kind"],
        "name": item["name"],
        "target": encoded["target"],
        "relative": encoded["relative"],
        "priority": int(item.get("priority", 50)),
    }
    if "base_priority" in item:
        row["base_priority"] = int(item["base_priority"])
    if item.get("priority_locked"):
        row["priority_locked"] = True
    return row, encoded


def build_workspace_export(workspace, origin, requested_root=None):
    """Create a sanitized portable bundle plus a review report of URLs and paths."""
    root_text = (
        requested_root
        if requested_root is not None
        else detect_project_root(workspace["resources"], workspace["snapshots"])
    ).strip()
    root_path = Path(root_text) if root_text else None
    if root_path is not None and not root_path.is_absolute():
        raise ValueError("Project root must be an absolute path or blank.")

    relative_paths, absolute_paths, urls = [], [], []
    seen_rel, seen_abs, seen_url = set(), set(), set()

    def record(item, encoded):
        if item["kind"] == "tab":
            key = (item["name"], encoded["target"])
            if key not in seen_url:
                seen_url.add(key)
                urls.append({"name": item["name"], "target": item["target"], "demo": encoded["demo"]})
        elif encoded["relative"]:
            key = (item["name"], encoded["target"])
            if key not in seen_rel:
                seen_rel.add(key)
                relative_paths.append({
                    "name": item["name"],
                    "kind": item["kind"],
                    "original": item["target"],
                    "relative": encoded["target"],
                })
        else:
            key = (item["name"], encoded["target"])
            if key not in seen_abs:
                seen_abs.add(key)
                absolute_paths.append({
                    "name": item["name"],
                    "kind": item["kind"],
                    "target": item["target"],
                })

    exported_resources = []
    for item in workspace["resources"]:
        row, encoded = _export_resource(item, origin, root_path)
        exported_resources.append(row)
        record(item, encoded)

    exported_snapshots = []
    for saved in sorted(workspace["snapshots"], key=lambda s: s["at"]):
        snap_rows = []
        for item in saved["resources"]:
            row, encoded = _export_resource(item, origin, root_path)
            snap_rows.append(row)
            record(item, encoded)
        exported_snapshots.append({
            "name": saved["name"],
            "at": saved["at"],
            "source": saved.get("source", "Manual") if saved.get("source") in VALID_SOURCES else "Manual",
            "ranking": str(saved.get("ranking", "Manual"))[:80],
            "reason": str(saved.get("reason") or "Manual checkpoint")[:120],
            "resources": snap_rows,
        })

    bundle = {
        "format": BUNDLE_FORMAT,
        "version": BUNDLE_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "workspace": {
            "name": workspace["name"],
            "description": workspace.get("description", ""),
            "source_root_name": root_path.name if root_path else "",
            "resources": exported_resources,
            "snapshots": exported_snapshots,
        },
    }
    return {
        "format": BUNDLE_FORMAT,
        "workspace_name": workspace["name"],
        "snapshot_count": len(exported_snapshots),
        "resource_count": len(exported_resources),
        "project_root": root_text,
        "relative_paths": relative_paths,
        "absolute_paths": absolute_paths,
        "urls": urls,
        "excluded": list(EXCLUDED_ITEMS),
        "bundle": bundle,
    }


def _check_bundle_row(row):
    if not isinstance(row, dict):
        raise ValueError("Each resource entry must be an object.")
    kind = row.get("kind")
    if kind not in VALID_KINDS:
        raise ValueError("Unsupported resource kind in transfer file.")
    name = row.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
        raise ValueError("Resource names must be 1 to 80 characters.")
    target = row.get("target")
    if not isinstance(target, str) or not 1 <= len(target) <= 4096 or any(ord(c) < 32 for c in target):
        raise ValueError("Invalid resource target in transfer file.")
    relative = row.get("relative", False)
    if not isinstance(relative, bool):
        raise ValueError("Invalid relative path flag in transfer file.")
    if relative:
        if kind not in LOCAL_KINDS:
            raise ValueError("Only local files and folders can use relative paths.")
        if target != ".":
            try:
                safe_relative(target)
            except VaultError as exc:
                raise ValueError(str(exc)) from exc
    priority = row.get("priority")
    if type(priority) is not int or not 0 <= priority <= 100:
        raise ValueError("Priorities must be integers between 0 and 100.")
    cleaned = {
        "kind": kind,
        "name": name.strip(),
        "target": target,
        "relative": relative,
        "priority": priority,
    }
    if "base_priority" in row:
        base = row["base_priority"]
        if type(base) is not int or not 0 <= base <= 100:
            raise ValueError("Base priorities must be integers between 0 and 100.")
        cleaned["base_priority"] = base
    if row.get("priority_locked") is True:
        cleaned["priority_locked"] = True
    return cleaned


def validate_workspace_bundle(bundle):
    """Validate an imported workspace JSON bundle and summarize what needs review."""
    if not isinstance(bundle, dict):
        raise ValueError("Provide a valid ContextOS workspace JSON object.")
    if bundle.get("format") != BUNDLE_FORMAT or bundle.get("version") != BUNDLE_VERSION:
        raise ValueError("This file is not a supported ContextOS workspace export (v1).")
    ws = bundle.get("workspace")
    if not isinstance(ws, dict):
        raise ValueError("Missing workspace payload in export file.")
    ws_name = ws.get("name")
    if not isinstance(ws_name, str) or not 1 <= len(ws_name.strip()) <= 60:
        raise ValueError("Exported workspace name must be 1 to 60 characters.")
    desc = ws.get("description", "")
    if not isinstance(desc, str) or len(desc) > 140:
        raise ValueError("Exported workspace description is too long.")
    raw_resources = ws.get("resources")
    raw_snapshots = ws.get("snapshots")
    if not isinstance(raw_resources, list) or len(raw_resources) > MAX_EXPORT_RESOURCES:
        raise ValueError("Workspace export contains an invalid resource list.")
    if not isinstance(raw_snapshots, list) or len(raw_snapshots) > MAX_EXPORT_SNAPSHOTS:
        raise ValueError("Workspace export contains too many snapshots.")

    resources = [_check_bundle_row(r) for r in raw_resources]
    snapshots = []
    seen_ts = set()
    for snap in raw_snapshots:
        if not isinstance(snap, dict):
            raise ValueError("Each snapshot entry must be an object.")
        s_name = snap.get("name")
        s_at = snap.get("at")
        if not isinstance(s_name, str) or not 1 <= len(s_name.strip()) <= 80:
            raise ValueError("Snapshot names must be 1 to 80 characters.")
        if not isinstance(s_at, str) or len(s_at) > 40:
            raise ValueError("Snapshot timestamp is invalid.")
        try:
            datetime.fromisoformat(s_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("Snapshot timestamp is invalid.") from exc
        if s_at in seen_ts:
            raise ValueError("Duplicate snapshot timestamp in export file.")
        seen_ts.add(s_at)
        s_rows = snap.get("resources")
        if not isinstance(s_rows, list) or len(s_rows) > MAX_EXPORT_RESOURCES:
            raise ValueError("Snapshot resource list is invalid.")
        source = snap.get("source", "Manual")
        snapshots.append({
            "name": s_name.strip(),
            "at": s_at,
            "source": source if source in VALID_SOURCES else "Manual",
            "ranking": str(snap.get("ranking", "Manual"))[:80],
            "reason": str(snap.get("reason") or "Imported snapshot")[:120],
            "resources": [_check_bundle_row(r) for r in s_rows],
        })

    all_rows = [*resources, *(r for s in snapshots for r in s["resources"])]
    relative_samples, absolute_paths, urls = [], [], []
    seen_rel, seen_abs, seen_url = set(), set(), set()
    for row in all_rows:
        if row["kind"] == "tab":
            key = (row["name"], row["target"])
            if key not in seen_url:
                seen_url.add(key)
                urls.append({
                    "name": row["name"],
                    "target": row["target"],
                    "demo": row["target"].startswith(ORIGIN_TOKEN + "/demo/"),
                })
        elif row["relative"]:
            key = (row["name"], row["target"])
            if key not in seen_rel:
                seen_rel.add(key)
                relative_samples.append({"name": row["name"], "kind": row["kind"], "path": row["target"]})
        else:
            key = (row["name"], row["target"])
            if key not in seen_abs:
                seen_abs.add(key)
                absolute_paths.append({"name": row["name"], "kind": row["kind"], "target": row["target"]})

    source_root_name = ws.get("source_root_name", "")
    if not isinstance(source_root_name, str):
        source_root_name = ""

    return {
        "workspace": {
            "name": ws_name.strip(),
            "description": desc.strip(),
            "source_root_name": source_root_name[:120],
            "resources": resources,
            "snapshots": snapshots,
        },
        "preview": {
            "suggested_name": ws_name.strip(),
            "description": desc.strip(),
            "source_root_name": source_root_name[:120],
            "snapshot_count": len(snapshots),
            "resource_count": len(resources),
            "needs_root": bool(relative_samples),
            "relative_samples": relative_samples,
            "absolute_paths": absolute_paths,
            "urls": urls,
        },
    }


def resolve_imported_target(row, origin, project_root):
    """Map an exported resource target to this device using project_root and origin."""
    target = row["target"]
    if row["kind"] == "tab":
        prefix = ORIGIN_TOKEN + "/demo/"
        if target.startswith(prefix):
            return f"{origin}/demo/{target[len(prefix):]}"
        return target
    if row["relative"]:
        if project_root is None:
            raise ValueError("Choose a replacement project root before importing relative paths.")
        if target == ".":
            return str(project_root)
        try:
            rel = safe_relative(target)
        except VaultError as exc:
            raise ValueError(str(exc)) from exc
        return str((project_root / rel).resolve())
    return target


def lab_payload(workspace, tree, keys_info, vault_stats, jobs_snapshot, avl_info, heap_trace, duplicate_check=None):
    """Assemble the unified live Restore lab payload from real helper structures."""
    undo_frames = [
        {"depth": len(workspace["undo"]) - i, "count": len(frame)}
        for i, frame in enumerate(reversed(workspace["undo"][-5:]))
    ]
    redo_frames = [
        {"depth": len(workspace["redo"]) - i, "count": len(frame)}
        for i, frame in enumerate(reversed(workspace["redo"][-5:]))
    ]
    return {
        "workspace": {"id": workspace["id"], "name": workspace["name"]},
        "tree": tree,
        "hash_table": {
            "entries": keys_info,
            "count": len(keys_info),
            "vault_unique": vault_stats["unique"],
            "vault_saved": vault_stats["saved"],
            "check": duplicate_check,
        },
        "stacks": {
            "undo_depth": len(workspace["undo"]),
            "redo_depth": len(workspace["redo"]),
            "current_count": len(workspace["resources"]),
            "undo": undo_frames,
            "redo": redo_frames,
        },
        "fifo": jobs_snapshot,
        "avl": avl_info,
        "heap": heap_trace,
    }


def safe_tree_height(node):
    return node.height if node else 0


def normalize_demo_workspace_name(existing_projects, preferred="Vigilant Demo"):
    """Pick the isolated demo workspace name without touching personal workspaces."""
    for project in existing_projects:
        if project.get("demo") is True:
            return project["name"], project
    names = {p["name"].casefold() for p in existing_projects}
    if preferred.casefold() not in names:
        return preferred, None
    counter = 2
    while f"{preferred} {counter}".casefold() in names:
        counter += 1
    return f"{preferred} {counter}", None
