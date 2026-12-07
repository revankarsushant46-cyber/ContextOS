"""Windows file selection, protected credentials, and supported Explorer locations."""

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile
from xml.etree import ElementTree


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def protect(data, decrypt=False):
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                   ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    fn.restype = wintypes.BOOL
    buffer = ctypes.create_string_buffer(data)
    input_blob = Blob(len(data), ctypes.addressof(buffer))
    output = Blob()
    try:
        if not fn(ctypes.byref(input_blob), None, None, None, None, 1, ctypes.byref(output)):
            raise ctypes.WinError(ctypes.get_last_error())
        return ctypes.string_at(output.data, output.size)
    finally:
        ctypes.memset(input_blob.data, 0, input_blob.size)
        if output.data:
            if decrypt:
                ctypes.memset(output.data, 0, output.size)
            kernel.LocalFree(output.data)


class CredentialStore:
    def __init__(self, path):
        self.path = path
        self.key = ""
        self.load_failed = False
        if os.name == "nt" and path.is_file():
            try:
                self.key = protect(path.read_bytes(), decrypt=True).decode("utf-8")
            except (OSError, UnicodeError):
                self.load_failed = True

    def replace(self, value):
        contents = protect(value.encode("utf-8"))
        with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as file:
            name = Path(file.name)
            try:
                file.write(contents)
                file.flush()
                os.fsync(file.fileno())
                file.close()
                name.replace(self.path)
            finally:
                file.close()
                name.unlink(missing_ok=True)
        self.key = value
        self.load_failed = False


def pick_document():
    result = subprocess.run([sys.executable, "-B", __file__, "pick-document"], capture_output=True,
                            timeout=180, check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    return json.loads(result.stdout)


def run_file_picker():
    from tkinter import Tk, filedialog

    root = Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        return filedialog.askopenfilename(parent=root, title="Choose a document for ContextOS", filetypes=[
            ("PDF and Word documents", "*.pdf *.docx *.doc"), ("PDF", "*.pdf"), ("Word", "*.docx *.doc"),
        ])
    finally:
        root.destroy()


def explorer_locations():
    if os.name != "nt":
        raise OSError("File Explorer capture is available on Windows.")
    command = """$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$shell = New-Object -ComObject Shell.Application
$entries = @(foreach ($item in $shell.Windows()) {
    try {
        if ($null -ne $item -and $item.FullName -match 'explorer\\.exe$') {
            $folder = $item.Document.Folder.Self.Path
            if ($folder -match '^[A-Za-z]:\\\\') {
                [pscustomobject]@{ name = $item.LocationName; path = $folder; window = [string]$item.HWND }
            }
        }
    } catch {
        continue
    }
})
ConvertTo-Json -InputObject $entries -Compress
"""
    ps = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    flags = subprocess.CREATE_NO_WINDOW
    try:
        output = subprocess.run([str(ps), "-NoProfile", "-NonInteractive", "-Command", command], capture_output=True,
                                timeout=5, check=True, creationflags=flags)
        locations = json.loads(output.stdout.decode("utf-8-sig"))
        if not isinstance(locations, list):
            raise ValueError("Unexpected Explorer response")
        return locations[:80]
    except subprocess.TimeoutExpired as error:
        raise OSError("File Explorer did not respond in time. Open a local folder and refresh.") from error
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        raise OSError("Windows could not list File Explorer folders. Open a local folder on this desktop and refresh.") from error


def word_text(path):
    with ZipFile(path) as package:
        document = package.getinfo("word/document.xml")
        if document.file_size > 2 * 1024 * 1024:
            return ""
        root = ElementTree.fromstring(package.read(document))
    word = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paragraphs = ("".join(part.text or "" for part in paragraph.iter(word + "t")) for paragraph in root.iter(word + "p"))
    return "\n\n".join(paragraphs)[:12000]


def document_viewers(path, windows):
    office = {"winword.exe", "soffice.exe", "wordpad.exe"}
    pdf = {"acrord32.exe", "acrobat.exe", "sumatrapdf.exe", "foxitpdfreader.exe", "msedge.exe", "chrome.exe", "firefox.exe"}
    allowed = pdf if path.suffix.lower() == ".pdf" else office
    candidates = {}
    name = path.stem.casefold()
    for entry in windows:
        exe = Path(entry["path"])
        match = len(name) >= 3 and name in entry["title"].casefold()
        if (match or exe.name.casefold() in allowed) and exe.suffix.lower() == ".exe":
            candidates.setdefault(exe, {"name": entry["app"], "path": str(exe), "open": False})["open"] |= match
    roots = [Path(os.environ.get(key, "")) for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    common_paths = (("Microsoft Office/root/Office16/WINWORD.EXE", "Microsoft Word"),
                    ("LibreOffice/program/soffice.exe", "LibreOffice"),
                    ("Microsoft/Edge/Application/msedge.exe", "Microsoft Edge"),
                    ("Google/Chrome/Application/chrome.exe", "Google Chrome"),
                    ("Adobe/Acrobat DC/Acrobat/Acrobat.exe", "Adobe Acrobat"))
    for root in roots:
        for relative, label in common_paths:
            exe = root / relative
            if exe.is_absolute() and exe.name.casefold() in allowed and exe.is_file():
                candidates.setdefault(exe, {"name": label, "path": str(exe), "open": False})
    return sorted(candidates.values(), key=lambda item: (not item["open"], item["name"].casefold()))


if __name__ == "__main__" and sys.argv[1:] == ["pick-document"]:
    print(json.dumps(run_file_picker()))
