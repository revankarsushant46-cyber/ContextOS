"""Local foreground activity and optional Ollama priority scoring."""

import ctypes
from ctypes import wintypes as w
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from desktop_capture import APP_PREFIX, installed_apps


DEFAULTS = {"track": False, "auto": False, "live": False, "minutes": 5, "model": ""}
BROWSERS = {"chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe", "vivaldi.exe"}
LOCAL_MODEL_URL = "http://127.0.0.1:11434/api/generate"
NVIDIA_MODEL_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
NVIDIA_DEFAULT_MODEL = "nvidia/nemotron-3.5-lightning-30b-a3b"


class NvidiaError(Exception):
    pass


_helper_key = ""


def isolate_provider_key():
    """Consume the helper's environment key before any child processes start."""
    global _helper_key
    _helper_key = nvidia_key()
    for name in ("NVIDIA_API_KEY", "CONTEXTOS_NVIDIA_API_KEY"):
        os.environ.pop(name, None)


def nvidia_key():
    return (_helper_key or os.environ.get("CONTEXTOS_NVIDIA_API_KEY", "").strip()
            or os.environ.get("NVIDIA_API_KEY", "").strip())


def model_provider(settings):
    return settings.get("provider", "ollama" if settings.get("model") else "rules")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


# Only offer known, installed executables. A window caption is untrusted text.
APP_LOCATIONS = {
    "Google Chrome": ("Google/Chrome/Application/chrome.exe",),
    "Microsoft Edge": ("Microsoft/Edge/Application/msedge.exe",),
    "Mozilla Firefox": ("Mozilla Firefox/firefox.exe",),
    "Brave": ("BraveSoftware/Brave-Browser/Application/brave.exe",),
    "Visual Studio Code": ("Programs/Microsoft VS Code/Code.exe", "Microsoft VS Code/Code.exe"),
    "Cursor": ("Programs/cursor/Cursor.exe",),
    "Notepad++": ("Notepad++/notepad++.exe",),
    "Notepad": ("System32/notepad.exe",),
    "Word": ("Microsoft Office/root/Office16/WINWORD.EXE",),
    "Excel": ("Microsoft Office/root/Office16/EXCEL.EXE",),
    "PowerPoint": ("Microsoft Office/root/Office16/POWERPNT.EXE",),
}


def packaged_entry(app_id, name):
    if app_id.startswith("OpenAI.Codex_") and name == "ChatGPT":
        name = "ChatGPT (Codex)"
    return {"app": name, "path": APP_PREFIX + app_id, "title": name}


def suggested_application(caption, apps=None):
    # Edge inserts a zero-width space in its product name on some systems.
    label = caption.replace("\u200b", "").strip().replace(" — ", " - ").rsplit(" - ", 1)[-1]
    if apps:
        # Only an unambiguous registered name can be suggested. Never save chat titles.
        normalized = re.sub(r"^\(\d+\)\s*|\s*\(\d+\)$", "", label).strip().casefold()
        matches = [(key, name) for key, name in apps.items() if name.casefold() == normalized]
        if len(matches) == 1:
            return {**packaged_entry(*matches[0]), "suggested": True, "count": 1}
    for relative in APP_LOCATIONS.get(label, ()):
        roots = ("SystemRoot",) if label == "Notepad" else ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")
        for root in roots:
            path = Path(os.environ.get(root, "")) / relative
            if path.is_absolute() and not str(path).startswith("\\\\") and path.is_file():
                return {"app": label, "path": str(path), "suggested": True, "count": 1}
    return None


def launchable_apps(windows):
    """Return one launch target per app, without exposing active chats or document titles."""
    choices = {}
    for row in windows:
        key = os.path.normcase(row["path"])
        current = choices.get(key)
        if current is None or (current["suggested"] and not row.get("suggested")):
            choices[key] = {"app": row["app"], "path": row["path"],
                            "suggested": bool(row.get("suggested")), "count": row.get("count", 1)}
        elif current["suggested"] == bool(row.get("suggested")):
            current["count"] += row.get("count", 1)
    return sorted(choices.values(), key=lambda row: (row["suggested"], row["app"].casefold()))


class WindowsDesktop:
    def __init__(self):
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.callback_type = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        bindings = (
            (self.user, "GetForegroundWindow", [], w.HWND),
            (self.user, "GetWindowTextW", [w.HWND, w.LPWSTR, ctypes.c_int], ctypes.c_int),
            (self.user, "GetWindowThreadProcessId", [w.HWND, ctypes.POINTER(w.DWORD)], w.DWORD),
            (self.user, "IsWindowVisible", [w.HWND], w.BOOL),
            (self.user, "EnumWindows", [self.callback_type, w.LPARAM], w.BOOL),
            (self.user, "OpenInputDesktop", [w.DWORD, w.BOOL, w.DWORD], w.HANDLE),
            (self.user, "EnumDesktopWindows", [w.HANDLE, self.callback_type, w.LPARAM], w.BOOL),
            (self.user, "CloseDesktop", [w.HANDLE], w.BOOL),
            (self.user, "ShowWindowAsync", [w.HWND, ctypes.c_int], w.BOOL),
            (self.user, "SetForegroundWindow", [w.HWND], w.BOOL),
            (self.kernel, "OpenProcess", [w.DWORD, w.BOOL, w.DWORD], w.HANDLE),
            (self.kernel, "GetApplicationUserModelId", [w.HANDLE, ctypes.POINTER(w.DWORD), w.LPWSTR], w.LONG),
            (self.kernel, "QueryFullProcessImageNameW", [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)], w.BOOL),
            (self.kernel, "CloseHandle", [w.HANDLE], w.BOOL),
        )
        for library, name, arguments, result in bindings:
            function = getattr(library, name)
            function.argtypes, function.restype = arguments, result

    def describe(self, window, apps=None, caption=None):
        if not window:
            return None
        if caption is None:
            title = ctypes.create_unicode_buffer(4096)
            if not self.user.GetWindowTextW(window, title, len(title)):
                return None
            caption = title.value
        pid = w.DWORD()
        self.user.GetWindowThreadProcessId(window, ctypes.byref(pid))
        path, app_id = self.process_info(pid.value, bool(apps))
        if apps and app_id in apps:
            return {**packaged_entry(app_id, apps[app_id]), "window": window}
        if apps is not None and (not path or Path(path).name.casefold() == "applicationframehost.exe"):
            return suggested_application(caption, apps)
        if path:
            return {"path": path, "title": " ".join(caption.split())[:260], "app": Path(path).stem, "window": window}
        return None

    def process_info(self, pid, check_package):
        process = self.kernel.OpenProcess(0x1000, False, pid)
        if not process:
            return None, None
        try:
            package = None
            if check_package:
                app_id = ctypes.create_unicode_buffer(256)
                size = w.DWORD(len(app_id))
                if self.kernel.GetApplicationUserModelId(process, ctypes.byref(size), app_id) == 0:
                    package = app_id.value
            path = ctypes.create_unicode_buffer(4097)
            length = w.DWORD(len(path))
            if not self.kernel.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(length)):
                return None, package
            return path.value, package
        finally:
            self.kernel.CloseHandle(process)

    def open_windows(self, *, suggest_apps=False):
        apps = installed_apps() if suggest_apps else None
        windows = []
        suggestions = {}
        visible_titles = 0
        title = ctypes.create_unicode_buffer(4096)

        @self.callback_type
        def visit(window, _):
            nonlocal visible_titles
            if self.user.IsWindowVisible(window) and self.user.GetWindowTextW(window, title, len(title)):
                visible_titles += 1
                caption = title.value
                try:
                    item = self.describe(window, apps, caption)
                    if item and item.get("suggested"):
                        key = os.path.normcase(item["path"])
                        if key in suggestions:
                            suggestions[key]["count"] += 1
                        else:
                            suggestions[key] = item
                    elif item:
                        path = Path(item["path"])
                        if item["path"].startswith(APP_PREFIX) or (path.suffix.lower() == ".exe" and path.is_absolute()
                                and not item["path"].startswith("\\\\")
                                and path.name.casefold() != "applicationframehost.exe"):
                            windows.append(item)
                except (OSError, ValueError):
                    pass
            return len(windows) < 50

        enum_ok = bool(self.user.EnumWindows(visit, 0))
        if not windows and not suggestions:
            # A background helper thread can be on a desktop other than the one receiving input.
            desktop = self.user.OpenInputDesktop(0, False, 0x0001)
            if desktop:
                try:
                    enum_ok = bool(self.user.EnumDesktopWindows(desktop, visit, 0)) or enum_ok
                finally:
                    self.user.CloseDesktop(desktop)
            elif not enum_ok and not visible_titles:
                raise OSError("The helper cannot see your Windows desktop. Stop it and run Start ContextOS.cmd from File Explorer on the laptop with the open apps.")
        if not enum_ok and not windows and not suggestions:
            raise OSError("Windows could not enumerate the desktop")
        if suggestions:
            confirmed = {os.path.normcase(item["path"]) for item in windows}
            windows.extend(item for key, item in suggestions.items() if key not in confirmed)
        if visible_titles and not windows:
            raise OSError("Windows found open windows but did not provide a launchable app path. Use Browse for an app to select its executable.")
        return windows[:50]

    def foreground(self, *, include_packages=False):
        class LastInput(ctypes.Structure):
            _fields_ = [("size", w.UINT), ("tick", w.DWORD)]

        last = LastInput(ctypes.sizeof(LastInput), 0)
        if not self.user.GetLastInputInfo(ctypes.byref(last)):
            return None
        now = self.kernel.GetTickCount() & 0xffffffff
        if (now - last.tick) & 0xffffffff > 60000:
            return None
        return self.describe(self.user.GetForegroundWindow(), installed_apps() if include_packages else None)

    def focus_document(self, document, viewer):
        stem = document.stem.casefold()
        if len(stem) < 3:
            return False
        try:
            windows = self.open_windows()
        except OSError:
            return False
        matches = [item for item in windows if os.path.normcase(item["path"]) == os.path.normcase(str(viewer))
                   and stem in item["title"].casefold()]
        if len(matches) != 1:
            return False
        self.user.ShowWindowAsync(matches[0]["window"], 9)
        return bool(self.user.SetForegroundWindow(matches[0]["window"]))


def native_match(resources, window):
    if not window:
        return None
    path = os.path.normcase(window["path"])
    if window.get("suggested") or window["path"].startswith(APP_PREFIX):
        # An inferred app identity is never evidence for a document or browser tab.
        return next((item for item in resources if item["kind"] == "application"
                     and item["target"].startswith(APP_PREFIX) and os.path.normcase(item["target"]) == path), None)
    executable = Path(path).name.casefold()
    matches = [item for item in resources if executable not in BROWSERS and item["kind"] == "application" and os.path.normcase(item["target"]) == path]
    if executable == "code.exe":
        matches += [item for item in resources if item["kind"] == "editor"
                    and Path(item["target"]).name.casefold() in window["title"].casefold()]
    if executable in {"windowsterminal.exe", "cmd.exe", "powershell.exe", "pwsh.exe"}:
        matches += [item for item in resources if item["kind"] == "terminal"
                    and Path(item["target"]).name.casefold() in window["title"].casefold()]
    matches += [item for item in resources if item["kind"] in {"pdf", "document"}
                and len(Path(item["target"]).stem) >= 3 and Path(item["target"]).stem.casefold() in window["title"].casefold()
                and (not item.get("viewer") or os.path.normcase(item["viewer"]) == path)]
    if executable == "explorer.exe":
        matches += [item for item in resources if item["kind"] == "explorer"
                    and Path(item["target"]).name.casefold() == window["title"].split(" - ", 1)[0].casefold()]
    return matches[0] if len(matches) == 1 else None


def recent_times(activity, now=None):
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(hours=24)
    times = {}
    for visit in activity:
        if datetime.fromisoformat(visit["last"]) >= cutoff:
            stats = times.setdefault(visit["resource"], {"seconds": 0, "visits": 0})
            stats["seconds"] += visit["seconds"]
            stats["visits"] += 1
    return times


def focused_since(activity, checkpoint):
    ranges = []
    for visit in activity:
        end = datetime.fromisoformat(visit["last"])
        if end > checkpoint and visit["seconds"] > 0:
            ranges.append((max(checkpoint, end - timedelta(seconds=visit["seconds"])), end))
    total = 0
    previous_end = checkpoint
    for start, end in sorted(ranges):
        total += max(0, (end - max(start, previous_end)).total_seconds())
        previous_end = max(previous_end, end)
    return total


def priority_prompt(metrics):
    return ("Return only a JSON object like {\"scores\":[80,45]}. Include one whole-number score from 0 to 100 "
            "for each resource, in input order. Treat manual priority as a strong signal and focus time and visits "
            "as secondary signals. Favor core apps over reference material when signals are close. Data: "
            + json.dumps(metrics, separators=(",", ":")))


def validate_scores(scores, length):
    if not isinstance(scores, list) or len(scores) != length or any(type(score) is not int or not 0 <= score <= 100 for score in scores):
        raise ValueError("Invalid priority scores")
    return scores


def ollama_scores(model, metrics):
    schema = {"type": "object", "required": ["scores"], "additionalProperties": False,
              "properties": {"scores": {"type": "array", "minItems": len(metrics), "maxItems": len(metrics),
                "items": {"type": "integer", "minimum": 0, "maximum": 100}}}}
    payload = {"model": model, "prompt": priority_prompt(metrics), "format": schema, "stream": False,
               "options": {"temperature": 0, "num_predict": 512}}
    request = Request(LOCAL_MODEL_URL, json.dumps(payload).encode(), {"Content-Type": "application/json"})
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with opener.open(request, timeout=12) as response:
        scores = json.loads(json.loads(response.read(65536))["response"])["scores"]
    return validate_scores(scores, len(metrics))


def nvidia_scores(model, metrics, access_key=None):
    key = nvidia_key() if access_key is None else access_key
    if not key:
        raise NvidiaError("Set CONTEXTOS_NVIDIA_API_KEY in PowerShell, then restart the helper from that window.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{16,512}", key):
        raise NvidiaError("The NVIDIA key has an invalid format.")
    payload = {"model": model, "messages": [{"role": "user", "content": priority_prompt(metrics)}],
               "temperature": 0.1, "max_tokens": 768, "stream": False}
    if model == NVIDIA_DEFAULT_MODEL:
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    request = Request(NVIDIA_MODEL_URL, json.dumps(payload).encode(), {
        "Content-Type": "application/json", "Accept": "application/json", "Authorization": f"Bearer {key}",
    })
    try:
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=15) as response:
            data = json.loads(response.read(65536))
        content = data["choices"][0]["message"]["content"].strip()
        if content.startswith("```json") and content.endswith("```"):
            content = content[7:-3].strip()
        return validate_scores(json.loads(content)["scores"], len(metrics))
    except HTTPError as error:
        messages = {
            401: "NVIDIA rejected the API key. Check that it was copied in full and is still active.",
            403: "NVIDIA denied access. Check your API key and account access to this model.",
            404: "NVIDIA could not find this model. Copy its exact model ID from NVIDIA Build.",
            429: "NVIDIA rate-limited the request. Wait a moment or check your account quota.",
        }
        raise NvidiaError(messages.get(error.code, f"NVIDIA returned HTTP {error.code}. Check the model ID and try again.")) from None
    except OSError:
        raise NvidiaError("Could not reach NVIDIA. Check the internet connection from the PC running ContextOS.") from None
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        raise NvidiaError("NVIDIA responded, but the model did not return valid priority scores. Try the default model.") from None


def rank_resources(resources, activity, model, provider="ollama", access_key=None):
    resources = [item for item in resources if not item.get("priority_locked")]
    if not resources:
        return "Manual"
    times = recent_times(activity)
    metrics = [{"kind": item["kind"], "manual": item["priority"],
                **times.get(item["id"], {"seconds": 0, "visits": 0})} for item in resources]
    scores = None
    method = "Activity rules"
    if provider != "rules" and model and len(resources) <= 80:
        try:
            if provider == "nvidia":
                scores = nvidia_scores(model, metrics, access_key) if access_key else nvidia_scores(model, metrics)
            else:
                scores = ollama_scores(model, metrics)
            method = "NVIDIA API" if provider == "nvidia" else "Local LLM"
        except (NvidiaError, OSError, ValueError, TypeError, KeyError):
            method = "Activity rules (model unavailable)"
    elif provider != "rules" and model:
        method = "Activity rules (over 80 resources)"
    for index, item in enumerate(resources):
        signals = metrics[index]
        base = signals["manual"]
        bonus = min(25, signals["seconds"] // 30 + signals["visits"] * 2)
        item["base_priority"] = base
        item["signals"] = {"seconds": signals["seconds"], "visits": signals["visits"]}
        item["priority"] = max(base - 20, min(base + 25, scores[index])) if scores is not None else min(100, base + bonus)
    return method
