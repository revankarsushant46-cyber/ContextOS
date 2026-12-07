"""Local foreground activity and optional Ollama priority scoring."""

import ctypes
from ctypes import wintypes as w
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


DEFAULTS = {"track": False, "auto": False, "live": False, "minutes": 5, "model": ""}
BROWSERS = {"chrome.exe", "msedge.exe", "brave.exe", "firefox.exe", "opera.exe", "vivaldi.exe"}
LOCAL_MODEL_URL = "http://127.0.0.1:11434/api/generate"
NVIDIA_MODEL_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
NVIDIA_DEFAULT_MODEL = "nvidia/nemotron-3.5-lightning-30b-a3b"


class NvidiaError(Exception):
    pass


def nvidia_key():
    return (os.environ.get("CONTEXTOS_NVIDIA_API_KEY", "").strip()
            or os.environ.get("NVIDIA_API_KEY", "").strip())


def model_provider(settings):
    return settings.get("provider", "ollama" if settings.get("model") else "rules")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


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
            (self.user, "ShowWindowAsync", [w.HWND, ctypes.c_int], w.BOOL),
            (self.user, "SetForegroundWindow", [w.HWND], w.BOOL),
            (self.kernel, "OpenProcess", [w.DWORD, w.BOOL, w.DWORD], w.HANDLE),
            (self.kernel, "QueryFullProcessImageNameW", [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)], w.BOOL),
            (self.kernel, "CloseHandle", [w.HANDLE], w.BOOL),
        )
        for library, name, arguments, result in bindings:
            function = getattr(library, name)
            function.argtypes, function.restype = arguments, result

    def describe(self, window):
        if not window:
            return None
        title = ctypes.create_unicode_buffer(261)
        if not self.user.GetWindowTextW(window, title, len(title)):
            return None
        pid = w.DWORD()
        self.user.GetWindowThreadProcessId(window, ctypes.byref(pid))
        process = self.kernel.OpenProcess(0x1000, False, pid.value)
        if not process:
            return None
        try:
            path = ctypes.create_unicode_buffer(4097)
            length = w.DWORD(len(path))
            if not self.kernel.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(length)):
                return None
            return {"path": path.value, "title": " ".join(title.value.split()), "app": Path(path.value).stem, "window": window}
        finally:
            self.kernel.CloseHandle(process)

    def open_windows(self):
        windows = []
        inaccessible = 0

        @self.callback_type
        def visit(window, _):
            nonlocal inaccessible
            if self.user.IsWindowVisible(window):
                try:
                    item = self.describe(window)
                    if item:
                        path = Path(item["path"])
                        if path.suffix.lower() == ".exe" and not item["path"].startswith("\\\\"):
                            windows.append(item)
                except (OSError, ValueError):
                    inaccessible += 1
            return len(windows) < 50

        if not self.user.EnumWindows(visit, 0) and len(windows) < 50:
            raise OSError("Windows could not enumerate the desktop")
        if inaccessible and not windows:
            raise OSError("Windows could not read the available applications")
        return windows

    def foreground(self):
        class LastInput(ctypes.Structure):
            _fields_ = [("size", w.UINT), ("tick", w.DWORD)]

        last = LastInput(ctypes.sizeof(LastInput), 0)
        if not self.user.GetLastInputInfo(ctypes.byref(last)):
            return None
        now = self.kernel.GetTickCount() & 0xffffffff
        if (now - last.tick) & 0xffffffff > 60000:
            return None
        return self.describe(self.user.GetForegroundWindow())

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
    payload = {"model": model, "messages": [{"role": "user", "content": priority_prompt(metrics)}],
               "temperature": 0.1, "max_tokens": 768, "stream": False}
    if model == NVIDIA_DEFAULT_MODEL:
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    request = Request(NVIDIA_MODEL_URL, json.dumps(payload).encode(), {
        "Content-Type": "application/json", "Accept": "application/json", "Authorization": f"Bearer {key}",
    })
    try:
        with build_opener(NoRedirect()).open(request, timeout=15) as response:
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
        item["priority"] = max(base - 20, min(base + 25, scores[index])) if scores is not None else min(100, base + bonus)
    return method
