"""Start a user-owned dev cluster. All paths and credentials are local to this checkout."""
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import psycopg

ROOT = Path(__file__).resolve().parent
BASE = ROOT / ".dev-db"
DATA = BASE / "data"
PORT = 55432


def binary(name):
    exe = shutil.which(name, path=os.environ.get("PG_BIN"))
    if not exe:
        raise SystemExit("Set PG_BIN to the PostgreSQL 17 bin directory.")
    return exe


def run(*args, **kwargs):
    return subprocess.run([binary(args[0]), *args[1:]], check=True, timeout=75, **kwargs)


def configure():
    if os.environ.get("CONTEXTOS_ENV") not in (None, "dev"):
        raise SystemExit("This launcher only supports development.")
    BASE.mkdir(mode=0o700, exist_ok=True)
    config = BASE / "credentials.json"
    if not config.exists():
        if DATA.exists():
            raise SystemExit("Missing development credentials. Preserve the existing data directory.")
        with os.fdopen(os.open(config, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            json.dump({n: secrets.token_urlsafe(36) for n in ("DB_PASSWORD", "DB_ADMIN_PASSWORD")}, f)
    keys = json.loads(config.read_text())
    os.environ.update(CONTEXTOS_ENV="dev", DB_HOST="127.0.0.1", DB_PORT=str(PORT),
                      DB_ADMIN_USER="postgres", DB_ADMIN_PASSWORD=keys["DB_ADMIN_PASSWORD"],
                      DB_PASSWORD=keys["DB_PASSWORD"])


def start():
    child = {k: v for k, v in os.environ.items()
             if not k.upper().startswith(("DB_", "PG", "NVIDIA_", "CONTEXTOS_"))}
    if not (DATA / "PG_VERSION").is_file():
        with tempfile.TemporaryDirectory(dir=BASE) as tmp:
            password = Path(tmp) / "bootstrap"
            password.write_text(os.environ["DB_ADMIN_PASSWORD"] + "\n", encoding="ascii")
            run("initdb", "-D", DATA, "--locale=C", "-E", "UTF8", "-U", "postgres",
                "--auth=scram-sha-256", "--pwfile", password, env=child, stdout=subprocess.DEVNULL)
    status = subprocess.run([binary("pg_ctl"), "-D", DATA, "status"], env=child, capture_output=True)
    if status.returncode == 3:
        run("pg_ctl", "-D", DATA, "-l", BASE / "postgres.log", "-o",
            f"-h 127.0.0.1 -p {PORT} -c password_encryption=scram-sha-256", "-w", "start", env=child)
    elif status.returncode != 0:
        raise SystemExit("Cannot check the local PostgreSQL instance.")
    with psycopg.connect(host="127.0.0.1", port=PORT, user="postgres", dbname="postgres",
                         password=os.environ["DB_ADMIN_PASSWORD"], autocommit=True) as db:
        if Path(db.execute("SHOW data_directory").fetchone()[0]).resolve() != DATA.resolve():
            raise SystemExit("Unexpected database on the dev port.")
        if not db.execute("SELECT 1 FROM pg_database WHERE datname='contextos_dev'").fetchone():
            db.execute("CREATE DATABASE contextos_dev")
    from manage import migrate
    migrate()
    print("contextos_dev ready on 127.0.0.1:55432")


if __name__ == "__main__":
    configure()
    cmd = sys.argv[1] if len(sys.argv) > 1 else "start"
    if cmd == "stop":
        run("pg_ctl", "-D", DATA, "-m", "fast", "-w", "stop")
    elif cmd in ("start", "test", "serve", "issue"):
        start()
        if cmd == "test":
            from verify import verify
            verify()
        elif cmd == "serve":
            os.environ.pop("DB_ADMIN_PASSWORD")
            from api import serve
            serve()
        elif cmd == "issue":
            subprocess.run([sys.executable, str(ROOT / "manage.py"), "issue",
                            "--out", str(BASE / "dev.key")], check=True)
    else:
        raise SystemExit("Choose start, stop, test, issue or serve.")
