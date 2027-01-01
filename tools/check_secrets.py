"""Lightweight tracked-file check. Never print credential values."""
from pathlib import Path
import re
import subprocess

patterns = re.compile(rb"nvapi-[a-zA-Z0-9_-]{30,}|ctx_[a-zA-Z0-9_-]{43}|gh[pousr]_[a-zA-Z0-9_]{30,}|"
                      rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|postgres(?:ql)?://[^/@\s:]+:[^/@\s]+@")
blocked = []
for name in subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0"):
    if not name:
        continue
    path = Path(name)
    if (set(path.parts) & {"local-data", ".dev-db", "secrets"} or path.suffix in {".key", ".pem", ".dpapi", ".pairing"}
            or path.name == ".env" or (path.name.startswith(".env.") and not path.name.endswith(".example"))
            or patterns.search(path.read_bytes())):
        blocked.append(name)
if blocked:
    raise SystemExit("Review possible secret or private data in: " + ", ".join(blocked))
print("Tracked-file credential patterns and local data paths checked.")
