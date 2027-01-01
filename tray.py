"""Background ContextOS daemon with Windows system tray, global hotkey, and quick switcher."""

import argparse
import ctypes
from ctypes import wintypes
from http.server import ThreadingHTTPServer
import os
from pathlib import Path
import queue
import sys
import threading
import webbrowser

from activity import isolate_provider_key
from cli import CliError, request_json
from contextos import ContextOS, Handler, ROOT

DEFAULT_HOTKEY = "ctrl+alt+k"
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
NAMED_VK = {
    "space": 0x20,
    "enter": 0x0D,
    "tab": 0x09,
    "escape": 0x1B,
    "up": 0x26,
    "down": 0x28,
}


def parse_hotkey(spec):
    """Parse a hotkey string like 'ctrl+alt+k' into (modifiers, vk_code, display_label)."""
    if not isinstance(spec, str) or not spec.strip():
        raise ValueError("Hotkey cannot be empty.")
    parts = [part.strip().lower() for part in spec.split("+") if part.strip()]
    if len(parts) < 2:
        raise ValueError("Use at least one modifier plus a key (for example: ctrl+alt+k).")
    mod_map = {
        "ctrl": (MOD_CONTROL, "Ctrl"),
        "control": (MOD_CONTROL, "Ctrl"),
        "alt": (MOD_ALT, "Alt"),
        "shift": (MOD_SHIFT, "Shift"),
        "win": (MOD_WIN, "Win"),
        "super": (MOD_WIN, "Win"),
    }
    mods = 0
    labels = []
    seen = set()
    key_token = parts[-1]
    for token in parts[:-1]:
        if token not in mod_map:
            raise ValueError(f"Unknown modifier '{token}'. Use ctrl, alt, shift, or win.")
        flag, label = mod_map[token]
        if flag not in seen:
            mods |= flag
            labels.append(label)
            seen.add(flag)
    if mods == 0:
        raise ValueError("Include at least one modifier key.")

    if len(key_token) == 1 and key_token.isascii() and key_token.isalnum():
        vk = ord(key_token.upper())
        key_label = key_token.upper()
    elif key_token in NAMED_VK:
        vk = NAMED_VK[key_token]
        key_label = key_token.title()
    elif key_token.startswith("f") and key_token[1:].isdigit() and 1 <= int(key_token[1:]) <= 12:
        vk = 0x6F + int(key_token[1:])
        key_label = key_token.upper()
    else:
        raise ValueError(f"Unsupported key '{key_token}'. Use A-Z, 0-9, F1-F12, space, or enter.")
    return mods, vk, "+".join([*labels, key_label])


def switcher_items(state):
    """Flatten workspace & snapshot entries for the quick switcher palette."""
    items = []
    for project in state.get("projects", []):
        latest = project["snapshots"][0]["at"] if project.get("snapshots") else None
        count = len(project.get("snapshots", []))
        items.append({
            "workspace_id": project["id"],
            "workspace": project["name"],
            "at": latest or "",
            "label": project["name"],
            "subtitle": f"Latest · {count} snapshot{'s' if count != 1 else ''}" if latest else "No snapshots yet",
            "has_snapshot": bool(latest),
        })
        for saved in project.get("snapshots", [])[:8]:
            items.append({
                "workspace_id": project["id"],
                "workspace": project["name"],
                "at": saved["at"],
                "label": f"{project['name']} — {saved['name']}",
                "subtitle": f"{saved.get('source', 'Manual')} · {saved['at'][:19].replace('T', ' ')}",
                "has_snapshot": True,
            })
    return items


class HelperDaemon:
    """Runs the ContextOS HTTP helper cleanly on a background thread."""

    def __init__(self, port=8765, data_path=None):
        self.port = port
        self.data_path = Path(data_path) if data_path else ROOT / "local-data" / "workspaces.json"
        self.server = None
        self.thread = None
        self.origin = ""
        self._stop_lock = threading.Lock()

    def start(self):
        isolate_provider_key()
        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        self.port = self.server.server_port
        self.origin = f"http://127.0.0.1:{self.port}"
        self.server.app = ContextOS(self.data_path, self.origin)
        self.server.app.begin_session()
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        return self.origin

    def stop(self):
        with self._stop_lock:
            if self.server is None:
                return
            server = self.server
            self.server = None
            try:
                server.app.end_session()
            finally:
                server.shutdown()
                server.server_close()
            if self.thread:
                self.thread.join(timeout=3.0)


class QuickSwitcher:
    """Lightweight tkinter command palette for instant Teleport and snapshot saves."""

    def __init__(self, port, origin, hotkey_label):
        self.port = port
        self.origin = origin
        self.hotkey_label = hotkey_label
        self._lock = threading.Lock()
        self._open = False

    def show(self):
        with self._lock:
            if self._open:
                return
            self._open = True
        threading.Thread(target=self._run_window, daemon=True).start()

    def _run_window(self):
        try:
            import tkinter as tk
            state = request_json(self.port, "/api/state", timeout=3.0)
            all_items = switcher_items(state)

            root = tk.Tk()
            root.title("ContextOS Quick Switcher")
            root.attributes("-topmost", True)
            root.overrideredirect(True)
            root.configure(bg="#141414")
            width, height = 580, 340
            x = (root.winfo_screenwidth() - width) // 2
            y = max(60, root.winfo_screenheight() // 5)
            root.geometry(f"{width}x{height}+{x}+{y}")

            frame = tk.Frame(root, bg="#141414", highlightbackground="#333333", highlightthickness=1)
            frame.pack(fill="both", expand=True)

            query_var = tk.StringVar()
            entry = tk.Entry(
                frame,
                textvariable=query_var,
                bg="#1e1e1e",
                fg="#f5f5f5",
                insertbackground="#f5f5f5",
                relief="flat",
                font=("Segoe UI", 12),
            )
            entry.pack(fill="x", padx=12, pady=(12, 8), ipady=6)

            listbox = tk.Listbox(
                frame,
                bg="#141414",
                fg="#e6e6e6",
                selectbackground="#234f3a",
                selectforeground="#ffffff",
                activestyle="none",
                relief="flat",
                borderwidth=0,
                font=("Segoe UI", 10),
            )
            listbox.pack(fill="both", expand=True, padx=12, pady=(0, 6))

            status_var = tk.StringVar(
                value=f"Enter: Teleport · Ctrl+Enter: Offline · Ctrl+S: Save · Ctrl+O: Dashboard · {self.hotkey_label}"
            )
            status = tk.Label(frame, textvariable=status_var, bg="#141414", fg="#9a9a9a", font=("Segoe UI", 8), anchor="w")
            status.pack(fill="x", padx=12, pady=(0, 10))

            filtered = []

            def refresh(*_):
                needle = query_var.get().strip().lower()
                filtered[:] = [
                    item for item in all_items
                    if not needle or needle in item["label"].lower() or needle in item["subtitle"].lower()
                ]
                listbox.delete(0, tk.END)
                for item in filtered:
                    listbox.insert(tk.END, f"  {item['label']}   —   {item['subtitle']}")
                if filtered:
                    listbox.selection_set(0)

            def current():
                sel = listbox.curselection()
                return filtered[sel[0]] if sel and sel[0] < len(filtered) else None

            def close(_=None):
                root.destroy()

            def move(delta):
                if not filtered:
                    return "break"
                sel = listbox.curselection()
                idx = (sel[0] + delta) % len(filtered) if sel else 0
                listbox.selection_clear(0, tk.END)
                listbox.selection_set(idx)
                listbox.see(idx)
                return "break"

            def teleport(offline=False):
                item = current()
                if not item:
                    return "break"
                if not item["has_snapshot"]:
                    status_var.set("No snapshots yet. Press Ctrl+S to save one first.")
                    return "break"
                try:
                    request_json(
                        self.port,
                        "/api/teleport",
                        {"workspace": item["workspace_id"], "at": item["at"], "offline": offline},
                        timeout=5.0,
                    )
                    close()
                except CliError as exc:
                    status_var.set(str(exc))
                return "break"

            def quick_save(_=None):
                item = current()
                if not item:
                    return "break"
                try:
                    request_json(
                        self.port,
                        "/api/save",
                        {"workspace": item["workspace_id"], "name": "Quick snapshot"},
                        timeout=5.0,
                    )
                    status_var.set(f"Queued snapshot for {item['workspace']}.")
                except CliError as exc:
                    status_var.set(str(exc))
                return "break"

            entry.bind("<Escape>", close)
            entry.bind("<Down>", lambda _: move(1))
            entry.bind("<Up>", lambda _: move(-1))
            entry.bind("<Return>", lambda _: teleport(False))
            entry.bind("<Control-Return>", lambda _: teleport(True))
            entry.bind("<Control-s>", quick_save)
            entry.bind("<Control-o>", lambda _: (webbrowser.open(self.origin), close())[1])
            listbox.bind("<Double-Button-1>", lambda _: teleport(False))
            root.bind("<FocusOut>", lambda e: close() if e.widget is root else None)

            query_var.trace_add("write", refresh)
            refresh()
            entry.focus_force()
            root.mainloop()
        except Exception:
            # Never crash the background daemon if Tk cannot display a window.
            webbrowser.open(self.origin)
        finally:
            with self._lock:
                self._open = False


def run_windows_tray(daemon, hotkey_spec, open_on_start=False):
    """Run the native Win32 system tray icon and global hotkey loop."""
    mods, vk, hotkey_label = parse_hotkey(hotkey_spec)
    switcher = QuickSwitcher(daemon.port, daemon.origin, hotkey_label)
    actions = queue.Queue()

    user32 = ctypes.windll.user32
    shell32 = ctypes.windll.shell32
    kernel32 = ctypes.windll.kernel32
    LRESULT = ctypes.c_ssize_t

    WM_DESTROY = 0x0002
    WM_COMMAND = 0x0111
    WM_HOTKEY = 0x0312
    WM_USER = 0x0400
    WM_TRAYICON = WM_USER + 20
    WM_LBUTTONUP = 0x0202
    WM_LBUTTONDBLCLK = 0x0203
    WM_RBUTTONUP = 0x0205
    NIM_ADD = 0x00000000
    NIM_DELETE = 0x00000002
    NIF_MESSAGE = 0x00000001
    NIF_ICON = 0x00000002
    NIF_TIP = 0x00000004
    IDI_APPLICATION = 32512
    MF_STRING = 0x0000
    MF_SEPARATOR = 0x0800
    TPM_RIGHTBUTTON = 0x0002
    TPM_NONOTIFY = 0x0080
    TPM_RETURNCMD = 0x0100
    HOTKEY_ID = 1

    CMD_SWITCHER = 1001
    CMD_DASHBOARD = 1002
    CMD_SAVE = 1003
    CMD_QUIT = 1004

    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.UINT),
            ("style", wintypes.UINT),
            ("lpfnWndProc", WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
            ("hIconSm", wintypes.HICON),
        ]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", wintypes.HWND),
            ("uID", wintypes.UINT),
            ("uFlags", wintypes.UINT),
            ("uCallbackMessage", wintypes.UINT),
            ("hIcon", wintypes.HICON),
            ("szTip", wintypes.WCHAR * 128),
        ]

    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = LRESULT
    user32.LoadIconW.argtypes = [wintypes.HINSTANCE, wintypes.LPCWSTR]
    user32.LoadIconW.restype = wintypes.HICON
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.CreatePopupMenu.argtypes = []
    user32.CreatePopupMenu.restype = wintypes.HMENU
    user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
    user32.AppendMenuW.restype = wintypes.BOOL
    user32.TrackPopupMenu.argtypes = [
        wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, wintypes.HWND, wintypes.LPVOID,
    ]
    user32.TrackPopupMenu.restype = wintypes.BOOL
    user32.DestroyMenu.argtypes = [wintypes.HMENU]
    user32.DestroyMenu.restype = wintypes.BOOL
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
    user32.RegisterHotKey.restype = wintypes.BOOL
    user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.UnregisterHotKey.restype = wintypes.BOOL
    user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    user32.RegisterClassExW.restype = wintypes.ATOM
    user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
    user32.UnregisterClassW.restype = wintypes.BOOL
    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
    shell32.Shell_NotifyIconW.restype = wintypes.BOOL
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE

    def save_active():
        try:
            state = request_json(daemon.port, "/api/state", timeout=3.0)
            projects = state.get("projects", [])
            if projects:
                request_json(daemon.port, "/api/save", {"workspace": projects[0]["id"], "name": "Tray snapshot"}, timeout=3.0)
        except CliError:
            pass

    def handle_command(cmd):
        if cmd == CMD_SWITCHER:
            switcher.show()
        elif cmd == CMD_DASHBOARD:
            webbrowser.open(daemon.origin)
        elif cmd == CMD_SAVE:
            threading.Thread(target=save_active, daemon=True).start()
        elif cmd == CMD_QUIT:
            actions.put("quit")

    def show_menu(hwnd):
        menu = user32.CreatePopupMenu()
        try:
            user32.AppendMenuW(menu, MF_STRING, CMD_SWITCHER, f"Quick Switcher ({hotkey_label})")
            user32.AppendMenuW(menu, MF_STRING, CMD_DASHBOARD, "Open Dashboard")
            user32.AppendMenuW(menu, MF_STRING, CMD_SAVE, "Save Snapshot")
            user32.AppendMenuW(menu, MF_SEPARATOR, 0, None)
            user32.AppendMenuW(menu, MF_STRING, CMD_QUIT, "Quit ContextOS")
            point = wintypes.POINT()
            user32.GetCursorPos(ctypes.byref(point))
            user32.SetForegroundWindow(hwnd)
            chosen = user32.TrackPopupMenu(
                menu, TPM_RIGHTBUTTON | TPM_NONOTIFY | TPM_RETURNCMD, point.x, point.y, 0, hwnd, None
            )
            if chosen:
                handle_command(chosen)
        finally:
            user32.DestroyMenu(menu)

    def wnd_proc(hwnd, msg, wparam, lparam):
        if msg == WM_HOTKEY and wparam == HOTKEY_ID:
            switcher.show()
            return 0
        if msg == WM_TRAYICON:
            if lparam in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                switcher.show()
            elif lparam == WM_RBUTTONUP:
                show_menu(hwnd)
            return 0
        if msg == WM_COMMAND:
            handle_command(wparam & 0xFFFF)
            return 0
        if msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    proc = WNDPROC(wnd_proc)
    hinst = kernel32.GetModuleHandleW(None)
    class_name = "ContextOSTrayWindow"
    icon = user32.LoadIconW(None, ctypes.cast(IDI_APPLICATION, wintypes.LPCWSTR))
    wc = WNDCLASSEXW(
        cbSize=ctypes.sizeof(WNDCLASSEXW),
        lpfnWndProc=proc,
        hInstance=hinst,
        hIcon=icon,
        lpszClassName=class_name,
    )
    user32.RegisterClassExW(ctypes.byref(wc))
    hwnd = user32.CreateWindowExW(0, class_name, "ContextOS", 0, 0, 0, 0, 0, None, None, hinst, None)
    if not hwnd:
        raise RuntimeError("Could not create tray message window.")

    nid = NOTIFYICONDATAW(
        cbSize=ctypes.sizeof(NOTIFYICONDATAW),
        hWnd=hwnd,
        uID=1,
        uFlags=NIF_MESSAGE | NIF_ICON | NIF_TIP,
        uCallbackMessage=WM_TRAYICON,
        hIcon=icon,
        szTip=f"ContextOS ({hotkey_label})"[:127],
    )
    shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
    hotkey_ok = bool(user32.RegisterHotKey(hwnd, HOTKEY_ID, mods | MOD_NOREPEAT, vk))
    if not hotkey_ok and sys.stderr:
        print(f"Warning: Global hotkey {hotkey_label} is already in use by another app.", file=sys.stderr)
    if open_on_start:
        webbrowser.open(daemon.origin)

    msg = wintypes.MSG()
    try:
        while True:
            while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                if msg.message == 0x0012:  # WM_QUIT
                    return
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            try:
                if actions.get(timeout=0.1) == "quit":
                    user32.DestroyWindow(hwnd)
                    return
            except queue.Empty:
                continue
    finally:
        if hotkey_ok:
            user32.UnregisterHotKey(hwnd, HOTKEY_ID)
        shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
        user32.UnregisterClassW(class_name, hinst)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default=8765, type=int)
    parser.add_argument("--data", type=Path, default=ROOT / "local-data" / "workspaces.json")
    parser.add_argument("--hotkey", default=DEFAULT_HOTKEY, help=f"Global switcher hotkey (default: {DEFAULT_HOTKEY}).")
    parser.add_argument("--open", action="store_true", help="Open the dashboard on startup.")
    parser.add_argument("--headless", action="store_true", help="Run the helper daemon without a tray icon.")
    options = parser.parse_args(argv)

    parse_hotkey(options.hotkey)
    daemon = HelperDaemon(options.port, options.data)
    try:
        origin = daemon.start()
    except OSError as exc:
        print(f"Could not start ContextOS on port {options.port}: {exc}", file=sys.stderr)
        return 1

    try:
        if options.headless or os.name != "nt":
            if not options.headless and sys.stderr:
                print(f"ContextOS daemon running at {origin} (native tray is currently Windows-only).", flush=True)
            if options.open:
                webbrowser.open(origin)
            threading.Event().wait()
        else:
            run_windows_tray(daemon, options.hotkey, open_on_start=options.open)
    except KeyboardInterrupt:
        pass
    finally:
        daemon.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
