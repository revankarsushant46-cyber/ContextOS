"""Command-line client for the local ContextOS helper (stdlib only)."""

import argparse
from base64 import b64decode, b64encode
from getpass import getpass
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID

from backups import VaultError, cipher, decrypt

DEFAULT_PORT = 8765
DEFAULT_TIMEOUT = 15.0


class CliError(Exception):
    """User-facing CLI failure with a clean exit code."""

    def __init__(self, message, exit_code=1):
        super().__init__(message)
        self.exit_code = exit_code


def base_origin(port):
    if not isinstance(port, int) or not 1 <= port <= 65535:
        raise CliError("Port must be between 1 and 65535.")
    return f"http://127.0.0.1:{port}"


def request_json(port, route, data=None, timeout=DEFAULT_TIMEOUT):
    """Send a loopback JSON request satisfying ContextOS Host/Origin guards."""
    origin = base_origin(port)
    url = f"{origin}{route}"
    headers = {
        "Host": f"127.0.0.1:{port}",
        "Origin": origin,
    }
    payload = None
    method = "GET"
    if data is not None:
        method = "POST"
        payload = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(payload))
    req = Request(url, data=payload, headers=headers, method=method)
    try:
        with urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(body).get("error") or body
        except ValueError:
            detail = body or f"HTTP {exc.code}"
        raise CliError(detail, exit_code=1) from None
    except (URLError, TimeoutError, OSError):
        raise CliError(
            f"ContextOS helper is not reachable at {origin}. Start it with Start ContextOS.cmd or tray.py.",
            exit_code=2,
        ) from None


def resolve_workspace(state, identifier):
    """Match a workspace by exact ID or case-insensitive name."""
    projects = state.get("projects", [])
    needle = identifier.strip()
    for item in projects:
        if item["id"] == needle:
            return item
    matches = [item for item in projects if item["name"].casefold() == needle.casefold()]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise CliError(f"Multiple workspaces match '{identifier}'. Use the workspace ID instead.")
    available = ", ".join(item["name"] for item in projects) or "none"
    raise CliError(f"Workspace '{identifier}' not found. Available: {available}.")


def resolve_snapshot_at(project, ref):
    if not ref or ref == "latest":
        return "latest"
    snapshots = project.get("snapshots", [])
    for saved in snapshots:
        if saved["at"] == ref or saved["name"].casefold() == ref.casefold():
            return saved["at"]
    return ref


def poll_until_done(port, kind, item_id, timeout, interval=0.15):
    deadline = time.monotonic() + timeout
    while True:
        current = request_json(port, f"/api/{kind}/{item_id}")
        status = current.get("status", "")
        if kind == "jobs" and status in {"Saved", "Failed"}:
            return current
        if kind == "restores" and status in {"Complete", "Stopped", "Interrupted"}:
            return current
        if time.monotonic() >= deadline:
            raise CliError(f"Timed out waiting for {kind[:-1]} {item_id} (last status: {status}).")
        time.sleep(interval)


def slugify(name):
    slug = re.sub(r"[^a-z0-9]+", "-", (name or "workspace").lower()).strip("-")
    return slug or "workspace"


def count_resources(project):
    return sum(len(group.get("children", [])) for group in project.get("tree", {}).get("children", []))


def print_output(payload, as_json, formatter):
    if as_json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(formatter(payload))


def cmd_status(args):
    state = request_json(args.port, "/api/state", timeout=args.timeout)
    protection = state.get("protection", {})
    summary = {
        "origin": base_origin(args.port),
        "platform": state.get("platform"),
        "workspaces": len(state.get("projects", [])),
        "capture_installed": bool(state.get("capture_installed")),
        "vault_encrypted": bool(protection.get("encrypted")),
        "vault_locked": bool(protection.get("locked")),
    }
    print_output(
        summary,
        args.json,
        lambda s: (
            f"ContextOS running at {s['origin']} ({s['platform']})\n"
            f"Workspaces: {s['workspaces']} | Web capture: {'ready' if s['capture_installed'] else 'not installed'} | "
            f"Vault: {'encrypted (locked)' if s['vault_locked'] else 'encrypted (unlocked)' if s['vault_encrypted'] else 'unencrypted'}"
        ),
    )


def cmd_list(args):
    state = request_json(args.port, "/api/state", timeout=args.timeout)
    rows = [
        {
            "id": p["id"],
            "name": p["name"],
            "resources": count_resources(p),
            "snapshots": len(p.get("snapshots", [])),
            "auto_save": bool(p.get("settings", {}).get("auto")),
            "latest": p["snapshots"][0]["at"] if p.get("snapshots") else None,
        }
        for p in state.get("projects", [])
    ]

    def fmt(items):
        if not items:
            return "No workspaces found."
        lines = []
        for item in items:
            auto = "on" if item["auto_save"] else "off"
            latest = item["latest"] or "none"
            lines.append(
                f"{item['name']} ({item['resources']} resources, {item['snapshots']} snapshots, "
                f"auto-save: {auto}, latest: {latest})"
            )
        return "\n".join(lines)

    print_output(rows, args.json, fmt)


def cmd_save(args):
    state = request_json(args.port, "/api/state", timeout=args.timeout)
    project = resolve_workspace(state, args.workspace)
    job = request_json(
        args.port,
        "/api/save",
        {"workspace": project["id"], "name": args.name, "smart": args.smart},
        timeout=args.timeout,
    )
    if args.wait:
        job = poll_until_done(args.port, "jobs", job["id"], args.wait_timeout)
        if job.get("status") == "Failed":
            raise CliError(job.get("message") or "Snapshot save failed.")
    print_output(
        job,
        args.json,
        lambda j: (
            f"Saved '{args.name}' in {project['name']} at {j.get('at')}"
            + (" (reused identical automatic checkpoint)" if j.get("reused") else "")
            if j.get("status") == "Saved"
            else f"Queued snapshot '{args.name}' in {project['name']} (job {j['id']})."
        ),
    )


def _run_restore_or_teleport(args, route):
    state = request_json(args.port, "/api/state", timeout=args.timeout)
    project = resolve_workspace(state, args.workspace)
    at = resolve_snapshot_at(project, args.at)
    payload = {"workspace": project["id"], "at": at, "offline": args.offline}
    if route == "restore":
        payload["preview"] = args.preview
    result = request_json(args.port, f"/api/{route}", payload, timeout=args.timeout)
    run = result["run"] if route == "teleport" else result
    if args.wait:
        run = poll_until_done(args.port, "restores", run["id"], args.wait_timeout)
    output = result if not args.wait else (result | {"run": run} if route == "teleport" else run)

    def fmt(data):
        info = data["run"] if route == "teleport" else data
        verb = "Teleported" if route == "teleport" else ("Previewed" if getattr(args, "preview", False) else "Restore")
        lines = [f"{verb} {project['name']} -> {info.get('name')} ({info.get('status')}, {len(info.get('steps', []))}/{info.get('total', 0)} steps)"]
        for step in info.get("steps", []):
            res = step["resource"]
            detail = f" - {step['message']}" if step.get("message") else ""
            lines.append(f"  [{res['priority']:>3}] {step['outcome']}: {res['name']}{detail}")
        return "\n".join(lines)

    print_output(output, args.json, fmt)


def cmd_teleport(args):
    _run_restore_or_teleport(args, "teleport")


def cmd_restore(args):
    _run_restore_or_teleport(args, "restore")


def cmd_export(args):
    state = request_json(args.port, "/api/state", timeout=args.timeout)
    project = resolve_workspace(state, args.workspace)
    payload = {"workspace": project["id"]}
    if args.root is not None:
        payload["project_root"] = args.root
    exported = request_json(args.port, "/api/export-workspace-preview", payload, timeout=args.timeout)
    out_path = Path(args.out) if args.out else Path(f"{slugify(project['name'])}.ctxws.json")
    if out_path.exists() and not args.force:
        raise CliError(f"Output file '{out_path}' already exists. Pass --force to overwrite.")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(exported["bundle"], indent=2, ensure_ascii=False), encoding="utf-8")
    summary = {
        "file": str(out_path.resolve()),
        "workspace": exported["workspace_name"],
        "resources": exported["resource_count"],
        "snapshots": exported["snapshot_count"],
        "relative_paths": len(exported["relative_paths"]),
        "absolute_paths": len(exported["absolute_paths"]),
        "urls": len(exported["urls"]),
        "excluded": exported["excluded"],
    }
    print_output(
        summary,
        args.json,
        lambda s: (
            f"Exported {s['workspace']} -> {s['file']}\n"
            f"  {s['resources']} resources, {s['snapshots']} snapshots | "
            f"{s['relative_paths']} relative, {s['absolute_paths']} absolute, {s['urls']} URLs\n"
            f"  Excluded: {', '.join(s['excluded'])}"
        ),
    )


def cmd_import(args):
    bundle_path = Path(args.file)
    if not bundle_path.is_file():
        raise CliError(f"File not found: {bundle_path}")
    try:
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise CliError(f"Could not read JSON export: {exc}") from None
    preview = request_json(args.port, "/api/import-workspace-preview", {"bundle": bundle}, timeout=args.timeout)
    if preview["needs_root"] and not (args.root and args.confirm_root):
        raise CliError(
            "This workspace uses relative paths. Supply --root <local-folder> and --confirm-root after reviewing the export."
        )
    result = request_json(
        args.port,
        "/api/import-workspace",
        {
            "bundle": bundle,
            "name": args.name,
            "project_root": args.root or "",
            "confirm_root": bool(args.confirm_root),
        },
        timeout=args.timeout,
    )
    summary = {"id": result["id"], "name": args.name, **result["summary"]}
    print_output(
        summary,
        args.json,
        lambda s: (
            f"Imported '{s['name']}' ({s['snapshots']} snapshots, {s['resources']} resources)\n"
            f"  Ready: {s['ready']} | Missing: {s['missing']} | Unverified: {s['unverified']}"
        ),
    )


def cmd_setup_check(args):
    report = request_json(args.port, "/api/setup-check", {}, timeout=args.timeout)
    tags = {"ready": "READY", "warning": "CHECK", "missing": "MISS ", "optional": "OPT  "}

    def fmt(data):
        s = data["summary"]
        lines = [f"ContextOS setup check ({data['platform']}): {s['ready']}/{s['total']} ready, {s['warnings']} warning(s)"]
        for item in data["checks"]:
            lines.append(f"  [{tags.get(item['status'], item['status'].upper())}] {item['label']}: {item['detail']}")
        return "\n".join(lines)

    print_output(report, args.json, fmt)


def cmd_lab(args):
    state = request_json(args.port, "/api/state", timeout=args.timeout)
    project = resolve_workspace(state, args.workspace)
    at = resolve_snapshot_at(project, args.at) if args.at else ""
    if at == "latest":
        at = ""
    data = request_json(args.port, "/api/lab-state", {"workspace": project["id"], "at": at}, timeout=args.timeout)

    def fmt(payload):
        groups = ", ".join(f"{g['name']}={len(g['children'])}" for g in payload["tree"]["children"])
        avl = payload["avl"]
        stacks = payload["stacks"]
        fifo = payload["fifo"]
        order = [
            f"{payload['heap']['resources'][frame[0]]['priority']}:{payload['heap']['resources'][frame[0]]['name']}"
            for frame in payload["heap"]["frames"]
        ]
        return "\n".join([
            f"Restore lab for {payload['workspace']['name']}",
            f"  Tree: {groups}",
            f"  Hash table: {payload['hash_table']['count']} keys | {payload['hash_table']['vault_unique']} unique vault blobs",
            f"  Stacks: undo={stacks['undo_depth']}, redo={stacks['redo_depth']}, current={stacks['current_count']}",
            f"  FIFO queue: {len(fifo['pending'])} pending, {len(fifo['recent'])} recent",
            f"  AVL index: {avl['total_snapshots']} snapshots, height={avl['tree_height']}, visited={avl['visited']}",
            f"  Heap order: {' -> '.join(order) if order else '(empty)'}",
        ])

    print_output(data, args.json, fmt)


def cmd_search(args):
    payload = {"query": args.query, "limit": args.limit}
    if args.workspace:
        state = request_json(args.port, "/api/state", timeout=args.timeout)
        payload["workspace"] = resolve_workspace(state, args.workspace)["id"]
    data = request_json(args.port, "/api/search", payload, timeout=args.timeout)

    def fmt(result):
        rows = result["results"]
        if not rows:
            return f"No offline matches for '{result['query']}' ({result['indexed']} archived items indexed)."
        lines = [f"{len(rows)} match(es) across {result['indexed']} indexed items:"]
        for row in rows:
            snippet = " ".join((row["snippet"] or "").split())
            lines.append(f"  [{row['workspace_name']} · {row['snapshot_name']}] {row['resource_name']} ({row['member']})")
            if snippet:
                lines.append(f"    {snippet}")
        return "\n".join(lines)

    print_output(data, args.json, fmt)


def cmd_vault_health(args):
    data = request_json(args.port, "/api/vault-health", {"verify": args.verify}, timeout=max(args.timeout, 60.0))

    def fmt(h):
        mb = 1024 * 1024
        status = "HEALTHY" if h["healthy"] else "ATTENTION"
        integrity = h["integrity"]
        checked = (
            f"verified {integrity['verified']}, corrupt {len(integrity['corrupt'])}"
            if integrity["checked"]
            else ("skipped (vault locked)" if integrity["locked"] else "not checked (pass --verify)")
        )
        lines = [
            f"Vault health: {status}",
            f"  Storage: {h['stats']['used'] / mb:.2f} / {h['stats']['limit'] / mb:.0f} MiB ({h['utilization_percent']}%)",
            f"  Deduplication savings: {h['stats']['saved'] / mb:.2f} MiB ({h['dedup_ratio_percent']}%)",
            f"  Blobs: {h['stats']['unique']} unique | {h['total_references']} refs | {h['orphans']['count']} orphans | {h['missing']['count']} missing",
            f"  Integrity: {checked}",
        ]
        return "\n".join(lines)

    print_output(data, args.json, fmt)


def cmd_ssd_backup(args):
    data = request_json(args.port, "/api/ssd-backup", {"target": args.destination}, timeout=max(args.timeout, 120.0))
    print_output(
        data,
        args.json,
        lambda b: (
            f"SSD backup complete: {b['path']}\n"
            f"  Files: {b['file_count']} | Size: {b['total_bytes'] / (1024 * 1024):.2f} MiB | "
            f"Encrypted vault: {'yes' if b['encrypted'] else 'no'}"
        ),
    )


def cmd_ssd_verify(args):
    data = request_json(args.port, "/api/ssd-verify", {"target": args.backup_dir}, timeout=max(args.timeout, 120.0))
    def fmt(v):
        extra = ""
        if v.get("workspace_count") is not None:
            extra = f"\n  Workspaces: {v['workspace_count']} | Snapshots: {v['snapshot_count']} | Encrypted: {'yes' if v['encrypted'] else 'no'}"
        return (
            f"Backup verification: {'VALID' if v['valid'] else 'DAMAGED'}\n"
            f"  Verified: {v['verified_files']}/{v['total_files']} | "
            f"Missing: {len(v['missing_files'])} | Corrupt: {len(v['corrupt_files'])}{extra}"
        )
    print_output(data, args.json, fmt)


def cmd_file_diff(args):
    ws = find_workspace(request_json(args.port, "/api/state"), args.workspace)
    data = request_json(
        args.port,
        "/api/vault-diff",
        {
            "workspace": ws["id"],
            "id": args.resource,
            "from_at": args.from_at,
            "to_at": args.to_at,
            "member": args.member,
        },
        timeout=max(args.timeout, 60.0),
    )
    def fmt(d):
        if d["same"]:
            return "No changes between the two archived versions."
        if d["kind"] == "tree":
            lines = [
                f"Folder diff ({d['unchanged_count']} unchanged):",
                *[f"  + {p}" for p in d["added_files"]],
                *[f"  ~ {p}" for p in d["changed_files"]],
                *[f"  - {p}" for p in d["removed_files"]],
            ]
            return "\n".join(lines)
        if d["kind"] == "binary":
            return f"Binary file changed ({d['older_size']} B -> {d['newer_size']} B)."
        header = f"Text diff (+{d['added']} / -{d['removed']}):"
        tail = "\n  ... (truncated)" if d["truncated"] else ""
        return "\n".join([header, *d["lines"]]) + tail
    print_output(data, args.json, fmt)


def cmd_ssd_restore(args):
    if not args.yes:
        preview = request_json(args.port, "/api/ssd-verify", {"target": args.backup_dir}, timeout=max(args.timeout, 120.0))
        if not preview.get("valid"):
            raise CliError("Backup failed SHA-256 verification. Refusing to restore.")
        print(
            f"Ready to restore {preview.get('workspace_count', '?')} workspace(s) and "
            f"{preview.get('snapshot_count', '?')} snapshot(s) from {preview['path']}.\n"
            "This replaces local workspaces and vault files (.dpapi API keys and .pairing stay untouched)."
        )
        answer = input("Type YES to continue: ").strip()
        if answer != "YES":
            raise CliError("Restore cancelled.")
    data = request_json(
        args.port,
        "/api/ssd-restore",
        {"target": args.backup_dir, "confirm": True},
        timeout=max(args.timeout, 180.0),
    )
    def fmt(r):
        note = "\n  Vault is encrypted and locked; unlock it in the dashboard to search or open copies." if r.get("locked") else ""
        return (
            f"SSD restore complete from {r['path']}\n"
            f"  Restored: {r['file_count']} files ({r['total_bytes'] / (1024 * 1024):.2f} MiB)\n"
            f"  Workspaces: {r['workspace_count']} | Snapshots: {r['snapshot_count']}{note}"
        )
    print_output(data, args.json, fmt)


def _sync_token(args):
    token = os.environ.get("CONTEXTOS_SYNC_TOKEN", "").strip()
    if args.key_file:
        try:
            token = Path(args.key_file).read_text(encoding="ascii").strip()
        except (OSError, UnicodeError) as exc:
            raise CliError(f"Could not read key file: {exc}") from None
    if not token:
        raise CliError("Set CONTEXTOS_SYNC_TOKEN or pass --key-file with your tenant token.")
    return token


def _sync_request(server_url, token, method, route, data=None, timeout=DEFAULT_TIMEOUT):
    url = server_url.rstrip("/") + route
    headers = {"Authorization": f"Bearer {token}"}
    payload = None
    if data is not None:
        payload = json.dumps(data).encode("utf-8")
        headers["Content-Type"] = "application/json"
        headers["Content-Length"] = str(len(payload))
    req = Request(url, data=payload, headers=headers, method=method)
    try:
        with urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(body).get("error") or body
        except ValueError:
            detail = body or f"HTTP {exc.code}"
        raise CliError(f"Sync server error ({exc.code}): {detail}") from None
    except (URLError, TimeoutError, OSError) as exc:
        raise CliError(f"Could not reach sync server at {server_url}: {exc}") from None


def _sync_password(args, confirm=False):
    password = os.environ.get("CONTEXTOS_SYNC_PASSPHRASE", "")
    if not password:
        password = getpass("Sync passphrase (12+ chars): ")
        if confirm and password != getpass("Confirm sync passphrase: "):
            raise CliError("Passphrases do not match.")
    return password


def cmd_sync_list(args):
    token = _sync_token(args)
    data = _sync_request(args.server, token, "GET", "/v1/manifests", timeout=args.timeout)
    print_output(
        data,
        args.json,
        lambda d: (
            "\n".join(
                f"{m['workspace']}  v{m['version']}  {m['updated_at'][:19]}  {m['sha256'][:12]}"
                for m in d.get("manifests", [])
            )
            or "No synced workspaces yet."
        ),
    )


def cmd_sync_devices(args):
    token = _sync_token(args)
    data = _sync_request(args.server, token, "GET", "/v1/devices", timeout=args.timeout)
    print_output(
        data,
        args.json,
        lambda d: (
            "\n".join(
                f"{dev['label']} ({dev['platform']})  {dev['device_id']}  {'revoked' if dev['revoked_at'] else 'active'}"
                for dev in d.get("devices", [])
            )
            or "No enrolled devices yet."
        ),
    )


def cmd_sync_push(args):
    token = _sync_token(args)
    state = request_json(args.port, "/api/state", timeout=args.timeout)
    project = resolve_workspace(state, args.workspace)
    ws_uuid = str(UUID(hex=project["id"])) if len(project["id"]) == 32 else str(UUID(project["id"]))
    payload = {"workspace": project["id"]}
    if args.root is not None:
        payload["project_root"] = args.root
    exported = request_json(args.port, "/api/export-workspace-preview", payload, timeout=args.timeout)
    passphrase = _sync_password(args, confirm=False)
    salt_raw = os.urandom(16)
    try:
        key = cipher(passphrase, salt_raw)
    except VaultError as exc:
        raise CliError(str(exc)) from None
    plaintext = json.dumps(exported["bundle"], ensure_ascii=False).encode("utf-8")
    ciphertext = key.encrypt(plaintext).decode("ascii")
    content_hash = sha256(ciphertext.encode("ascii")).hexdigest()
    result = _sync_request(
        args.server,
        token,
        "PUT",
        f"/v1/manifests/{ws_uuid}",
        {
            "expected_version": args.expected_version,
            "salt": b64encode(salt_raw).decode("ascii"),
            "ciphertext": ciphertext,
            "sha256": content_hash,
        },
        timeout=max(args.timeout, 30.0),
    )
    print_output(
        result,
        args.json,
        lambda r: f"Pushed encrypted manifest for {project['name']} ({r['workspace']}) -> version {r['version']}",
    )


def cmd_sync_pull(args):
    token = _sync_token(args)
    ws_uuid = str(UUID(args.workspace_uuid))
    remote = _sync_request(args.server, token, "GET", f"/v1/manifests/{ws_uuid}", timeout=max(args.timeout, 30.0))
    ciphertext = remote["ciphertext"]
    if sha256(ciphertext.encode("ascii")).hexdigest() != remote["sha256"]:
        raise CliError("Remote manifest checksum mismatch. Aborting import.")
    passphrase = _sync_password(args, confirm=False)
    try:
        salt_raw = b64decode(remote["salt"])
        key = cipher(passphrase, salt_raw)
        bundle = json.loads(decrypt(key, ciphertext.encode("ascii")).decode("utf-8"))
    except (VaultError, ValueError) as exc:
        raise CliError(f"Could not decrypt manifest: {exc}") from None
    preview = request_json(args.port, "/api/import-workspace-preview", {"bundle": bundle}, timeout=args.timeout)
    if preview["needs_root"] and not (args.root and args.confirm_root):
        raise CliError("This workspace uses relative paths. Supply --root <local-folder> and --confirm-root.")
    imported = request_json(
        args.port,
        "/api/import-workspace",
        {
            "bundle": bundle,
            "name": args.name,
            "project_root": args.root or "",
            "confirm_root": bool(args.confirm_root),
        },
        timeout=args.timeout,
    )
    out = {"id": imported["id"], "remote_version": remote["version"], **imported["summary"]}
    print_output(
        out,
        args.json,
        lambda s: f"Pulled & decrypted '{args.name}' (remote v{s['remote_version']}): {s['snapshots']} snapshots, {s['ready']} ready, {s['missing']} missing",
    )


def build_parser():
    parser = argparse.ArgumentParser(prog="contextos", description="Control the local ContextOS helper from the terminal.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Helper port (default: {DEFAULT_PORT}).")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="HTTP timeout in seconds.")
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON output.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("status", help="Show helper status and vault lock state.").set_defaults(func=cmd_status)
    sub.add_parser("list", help="List workspaces and snapshot counts.").set_defaults(func=cmd_list)

    p_save = sub.add_parser("save", help="Queue a snapshot for a workspace.")
    p_save.add_argument("workspace", help="Workspace name or ID.")
    p_save.add_argument("name", nargs="?", default="CLI checkpoint", help="Snapshot label.")
    p_save.add_argument("--smart", action="store_true", help="Apply smart priority ranking on save.")
    p_save.add_argument("--wait", action="store_true", help="Wait for the FIFO worker to finish.")
    p_save.add_argument("--wait-timeout", type=float, default=30.0)
    p_save.set_defaults(func=cmd_save)

    p_tp = sub.add_parser("teleport", help="Load a snapshot and restore it in priority order.")
    p_tp.add_argument("workspace", help="Workspace name or ID.")
    p_tp.add_argument("at", nargs="?", default="latest", help="Snapshot timestamp, name, or 'latest'.")
    p_tp.add_argument("--offline", action="store_true", help="Use archived offline copies only.")
    p_tp.add_argument("--wait", action="store_true", help="Wait for all restore steps to finish.")
    p_tp.add_argument("--wait-timeout", type=float, default=60.0)
    p_tp.set_defaults(func=cmd_teleport)

    p_res = sub.add_parser("restore", help="Preview or restore a snapshot without changing working copy.")
    p_res.add_argument("workspace", help="Workspace name or ID.")
    p_res.add_argument("at", nargs="?", default="latest", help="Snapshot timestamp, name, or 'latest'.")
    p_res.add_argument("--preview", action="store_true", help="Check targets without launching apps.")
    p_res.add_argument("--offline", action="store_true", help="Use archived offline copies only.")
    p_res.add_argument("--wait", action="store_true", help="Wait for all restore steps to finish.")
    p_res.add_argument("--wait-timeout", type=float, default=60.0)
    p_res.set_defaults(func=cmd_restore)

    p_exp = sub.add_parser("export", help="Export a sanitized portable workspace (.ctxws.json).")
    p_exp.add_argument("workspace", help="Workspace name or ID.")
    p_exp.add_argument("--root", default=None, help="Override project root for relative paths.")
    p_exp.add_argument("--out", default=None, help="Destination JSON path.")
    p_exp.add_argument("--force", action="store_true", help="Overwrite an existing output file.")
    p_exp.set_defaults(func=cmd_export)

    p_imp = sub.add_parser("import", help="Import a portable workspace (.ctxws.json) into a new workspace.")
    p_imp.add_argument("file", help="Path to the .ctxws.json export file.")
    p_imp.add_argument("--name", required=True, help="Name for the new workspace.")
    p_imp.add_argument("--root", default="", help="Replacement project root for relative paths.")
    p_imp.add_argument("--confirm-root", action="store_true", help="Confirm the replacement project root.")
    p_imp.set_defaults(func=cmd_import)

    sub.add_parser("setup-check", help="Run local readiness diagnostics.").set_defaults(func=cmd_setup_check)

    p_lab = sub.add_parser("lab", help="Inspect live data structures for a workspace.")
    p_lab.add_argument("workspace", help="Workspace name or ID.")
    p_lab.add_argument("at", nargs="?", default="", help="Optional snapshot timestamp or name.")
    p_lab.set_defaults(func=cmd_lab)

    p_search = sub.add_parser("search", help="Full-text search archived files and webpage text offline.")
    p_search.add_argument("query", help="Search keywords.")
    p_search.add_argument("--workspace", default="", help="Limit search to one workspace.")
    p_search.add_argument("--limit", type=int, default=25, help="Maximum matches (1-100).")
    p_search.set_defaults(func=cmd_search)

    p_vh = sub.add_parser("vault-health", help="Inspect global storage, dedup savings, orphans, and integrity.")
    p_vh.add_argument("--verify", action="store_true", help="Re-hash every vault blob on disk.")
    p_vh.set_defaults(func=cmd_vault_health)

    p_ssd = sub.add_parser("ssd-backup", help="Create a checksum-verified disaster-recovery backup on an SSD.")
    p_ssd.add_argument("destination", help="Existing external drive or folder path.")
    p_ssd.set_defaults(func=cmd_ssd_backup)

    p_ssdv = sub.add_parser("ssd-verify", help="Verify SHA-256 checksums of a ContextOS SSD backup.")
    p_ssdv.add_argument("backup_dir", help="Path to ContextOS-Backup-* directory.")
    p_ssdv.set_defaults(func=cmd_ssd_verify)

    p_ssdr = sub.add_parser("ssd-restore", help="Verify and restore workspaces and vault from an SSD backup.")
    p_ssdr.add_argument("backup_dir", help="Path to ContextOS-Backup-* directory.")
    p_ssdr.add_argument("--yes", action="store_true", help="Skip interactive YES confirmation prompt.")
    p_ssdr.set_defaults(func=cmd_ssd_restore)

    p_fd = sub.add_parser("file-diff", help="Compare two archived versions of a file or project folder.")
    p_fd.add_argument("workspace", help="Workspace name or ID.")
    p_fd.add_argument("resource", help="Resource ID with archived offline copies.")
    p_fd.add_argument("--from", dest="from_at", required=True, help="Older snapshot ISO timestamp.")
    p_fd.add_argument("--to", dest="to_at", required=True, help="Newer snapshot ISO timestamp.")
    p_fd.add_argument("--member", default="", help="Relative file path inside an archived project folder.")
    p_fd.set_defaults(func=cmd_file_diff)

    p_sync = sub.add_parser("sync", help="Optional zero-knowledge encrypted manifest sync.")
    sync_sub = p_sync.add_subparsers(dest="sync_command", required=True)
    default_server = os.environ.get("CONTEXTOS_SYNC_URL", "http://127.0.0.1:8080")

    def add_sync_auth(p):
        p.add_argument("--server", default=default_server, help="Sync API base URL.")
        p.add_argument("--key-file", default="", help="Path to tenant Bearer token file.")

    ps_list = sync_sub.add_parser("list", help="List encrypted manifests in your tenant.")
    add_sync_auth(ps_list)
    ps_list.set_defaults(func=cmd_sync_list)

    ps_dev = sync_sub.add_parser("devices", help="List enrolled devices in your tenant.")
    add_sync_auth(ps_dev)
    ps_dev.set_defaults(func=cmd_sync_devices)

    ps_push = sync_sub.add_parser("push", help="Encrypt and push a workspace manifest.")
    add_sync_auth(ps_push)
    ps_push.add_argument("workspace", help="Workspace name or ID.")
    ps_push.add_argument("--root", default=None, help="Override project root for relative paths.")
    ps_push.add_argument("--expected-version", type=int, default=0, help="0 for initial upload, or current remote version.")
    ps_push.set_defaults(func=cmd_sync_push)

    ps_pull = sync_sub.add_parser("pull", help="Pull, decrypt, and import a synced workspace manifest.")
    add_sync_auth(ps_pull)
    ps_pull.add_argument("workspace_uuid", help="Remote workspace UUID from 'sync list'.")
    ps_pull.add_argument("--name", required=True, help="Local name for the imported workspace.")
    ps_pull.add_argument("--root", default="", help="Replacement project root on this machine.")
    ps_pull.add_argument("--confirm-root", action="store_true", help="Confirm replacement project root.")
    ps_pull.set_defaults(func=cmd_sync_pull)

    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        args.func(args)
    except CliError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return exc.exit_code
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
