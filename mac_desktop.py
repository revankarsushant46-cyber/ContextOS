"""macOS desktop integration. Never interpolate user data into scripts."""
import json
from pathlib import Path
import subprocess


def bundle(path):
    return path.suffix.lower() == ".app" and (path / "Contents/Info.plist").is_file()


def launch(kind, path, viewer=None):
    args = ["/usr/bin/open"]
    if kind == "application":
        if not bundle(path):
            raise OSError("Missing application")
    elif kind in {"pdf", "document"}:
        if not path.is_file() or path.suffix.lower() not in {".pdf", ".doc", ".docx"}:
            raise OSError("Missing document")
        if viewer:
            if not bundle(viewer):
                raise OSError("Missing viewer")
            args.extend(["-a", str(viewer)])
    elif kind in {"editor", "editor-file", "terminal", "explorer"}:
        if not (path.is_file() if kind == "editor-file" else path.is_dir()):
            raise OSError("Missing resource")
        if kind != "explorer":
            args.extend(["-a", "Terminal" if kind == "terminal" else "Visual Studio Code"])
    else:
        raise OSError("Unsupported target")
    try:
        subprocess.run([*args, str(path)], check=True, capture_output=True, timeout=15)
    except subprocess.SubprocessError as error:
        raise OSError("macOS could not open the item. Check the app and path.") from error


def goto_file(path, cursor):
    command = Path("/Applications/Visual Studio Code.app/Contents/Resources/app/bin/code")
    if not command.is_file():
        return launch("editor-file", path)
    if not path.is_file():
        raise OSError("Missing editor file")
    subprocess.Popen([str(command), "--reuse-window", "--goto", f"{path}:{cursor[0]}:{cursor[1]}"])


def pick(route):
    expression = {
        "pick-application": 'choose application with prompt "Choose an app for ContextOS" as alias',
        "pick-editor-file": 'choose file with prompt "Choose a file for VS Code"',
        "pick-folder": 'choose folder with prompt "Choose a project folder"',
        "pick-document": 'choose file of type {"pdf", "doc", "docx"}',
    }[route]
    result = subprocess.run(["/usr/bin/osascript", "-e", "activate",
                             "-e", f"POSIX path of ({expression})"],
                            capture_output=True, text=True, timeout=180)
    if result.returncode and "-128" not in result.stderr:
        raise OSError("Could not open picker")
    return result.stdout.rstrip("\n") if not result.returncode else ""


def viewers(path):
    apps = ["/Applications/Microsoft Word.app", "/Applications/Pages.app",
            "/System/Applications/TextEdit.app"]
    if path.suffix.lower() == ".pdf":
        apps = ["/System/Applications/Preview.app", "/Applications/Preview.app",
                "/Applications/Google Chrome.app", "/Applications/Microsoft Edge.app"]
    return [{"name": Path(p).stem, "path": p, "open": False} for p in apps if bundle(Path(p))]


def query(script):
    try:
        result = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", "-e", script],
                                capture_output=True, text=True, timeout=6, check=True)
        return json.loads(result.stdout)
    except (subprocess.SubprocessError, ValueError) as error:
        raise OSError("Could not read the Mac desktop. Choose an app or folder manually.") from error


def folders():
    return query("""
        var rows = [];
        Application("Finder").windows().forEach(function(w) {
            try {
                var url = w.target().url();
                if (url.indexOf("file:///") === 0)
                    rows.push({path: decodeURIComponent(url.slice(7)), window: String(w.id())});
            } catch (e) {}
        });
        JSON.stringify(rows);
    """)


class MacDesktop:
    # NSWorkspace identifies applications without reading chat or document titles.
    SCRIPT = """
        ObjC.import("AppKit");
        var ws = $.NSWorkspace.sharedWorkspace;
        var rows = [];
        function add(app) {
            try {
                var path = ObjC.unwrap(app.bundleURL.path);
                if (app.activationPolicy == 0 && path && /[.]app$/i.test(path))
                    rows.push({app: ObjC.unwrap(app.localizedName), path: path, title: ""});
            } catch (e) {}
        }
    """

    def open_windows(self, suggest_apps=False):
        return query(self.SCRIPT + """
            var apps = ws.runningApplications;
            for (var i = 0; i < apps.count; i++) add(apps.objectAtIndex(i));
            JSON.stringify(rows);
        """)

    def foreground(self, include_packages=False):
        try:
            rows = query(self.SCRIPT + "add(ws.frontmostApplication); JSON.stringify(rows);")
            return rows[0] if rows else None
        except OSError:
            return None
