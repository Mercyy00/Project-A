"""Real-time Desktop, Application, and Browser Tab State Tracker for JARVIS.

Inspects live OS processes and Win32 windows in real time (no stale caches),
tracks open vs. recently closed browser tabs across sessions, and formats
concise live desktop context for JarvisBrain and GeminiLiveEngine.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import logging
import os
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

import psutil

logger = logging.getLogger(__name__)

# Critical OS processes that CloseAppTool must never terminate
_PROTECTED_PROCESSES: frozenset[str] = frozenset({
    "system",
    "registry",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "winlogon.exe",
    "dwm.exe",
    "explorer.exe",
    "python.exe",
    "pythonw.exe",
    "electron.exe",
})

# Browser executable names and window title signatures
_BROWSER_EXES: frozenset[str] = frozenset({
    "chrome.exe",
    "msedge.exe",
    "brave.exe",
    "firefox.exe",
    "opera.exe",
    "vivaldi.exe",
})

_BROWSER_TITLE_TOKENS: Tuple[str, ...] = (
    "google chrome",
    "microsoft edge",
    "brave",
    "mozilla firefox",
    "opera",
    "vivaldi",
)

# Common app name -> candidate process executables and window title tokens
_APP_ALIASES: Dict[str, Tuple[str, ...]] = {
    "antigravity": ("antigravity", "antigravity.exe"),
    "vscode": ("code.exe", "visual studio code"),
    "code": ("code.exe", "visual studio code"),
    "vs code": ("code.exe", "visual studio code"),
    "chrome": ("chrome.exe", "google chrome"),
    "google chrome": ("chrome.exe", "google chrome"),
    "edge": ("msedge.exe", "microsoft edge"),
    "msedge": ("msedge.exe", "microsoft edge"),
    "brave": ("brave.exe", "brave"),
    "firefox": ("firefox.exe", "mozilla firefox"),
    "notepad": ("notepad.exe", "notepad"),
    "calc": ("calculatorapp.exe", "calc.exe", "calculator"),
    "calculator": ("calculatorapp.exe", "calc.exe", "calculator"),
    "spotify": ("spotify.exe", "spotify"),
    "whatsapp": ("whatsapp.exe", "whatsapp.root.exe", "whatsapp"),
    "discord": ("discord.exe", "discord"),
    "steam": ("steam.exe", "steam"),
    "vlc": ("vlc.exe", "vlc media player"),
    "word": ("winword.exe", "word"),
    "excel": ("excel.exe", "excel"),
    "powerpoint": ("powerpnt.exe", "powerpoint"),
    "terminal": ("windowsterminal.exe", "wt.exe", "windows terminal"),
    "powershell": ("powershell.exe", "pwsh.exe", "powershell"),
    "cmd": ("cmd.exe", "command prompt"),
    "taskmgr": ("taskmgr.exe", "task manager"),
    "task manager": ("taskmgr.exe", "task manager"),
    "settings": ("systemsettings.exe", "settings"),
    "paint": ("mspaint.exe", "paint"),
}


def _strip_browser_suffix(title: str) -> str:
    """Remove trailing ' - Google Chrome' / ' - Microsoft Edge' suffix from a window title."""
    cleaned = (title or "").strip()
    for suffix in (
        " - Google Chrome",
        " - Microsoft\u200b Edge",
        " - Microsoft Edge",
        " - Brave",
        " - Mozilla Firefox",
        " - Opera",
        " - Vivaldi",
    ):
        if cleaned.endswith(suffix):
            return cleaned[: -len(suffix)].strip()
    return cleaned


def _get_process_map() -> Dict[int, str]:
    """Return a fresh PID -> lowercase executable name map."""
    pid_map: Dict[int, str] = {}
    try:
        for proc in psutil.process_iter(["pid", "name"]):
            info = proc.info
            pid = info.get("pid")
            name = (info.get("name") or "").lower()
            if pid and name:
                pid_map[int(pid)] = name
    except Exception as exc:
        logger.debug("Process map scan failed: %s", exc)
    return pid_map


def list_live_windows(browser_only: bool = False) -> List[Dict[str, Any]]:
    """Enumerate visible top-level desktop windows with real-time process and focus data."""
    if os.name != "nt":
        return []

    pid_map = _get_process_map()
    windows: List[Dict[str, Any]] = []
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        fg_hwnd = user32.GetForegroundWindow()
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _enum_cb(hwnd: int, _lparam: Any) -> bool:
            try:
                if not user32.IsWindow(hwnd) or not user32.IsWindowVisible(hwnd):
                    return True
                length = user32.GetWindowTextLengthW(hwnd)
                if length <= 0:
                    return True
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = (buf.value or "").strip()
                if not title:
                    return True

                pid_val = wintypes.DWORD(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_val))
                pid = int(pid_val.value)
                exe = pid_map.get(pid, "")
                low_title = title.lower()
                is_browser = exe in _BROWSER_EXES or any(tok in low_title for tok in _BROWSER_TITLE_TOKENS)
                if browser_only and not is_browser:
                    return True

                windows.append({
                    "hwnd": int(hwnd),
                    "pid": pid,
                    "exe": exe,
                    "title": title,
                    "is_active": int(hwnd) == int(fg_hwnd),
                    "is_minimized": bool(user32.IsIconic(hwnd)),
                    "is_browser": is_browser,
                })
            except Exception:
                pass
            return True

        user32.EnumWindows(WNDENUMPROC(_enum_cb), 0)
    except Exception as exc:
        logger.debug("Win32 EnumWindows failed: %s", exc)
    return windows


def _extract_uia_tabs_for_hwnd(hwnd: int) -> List[str]:
    """Attempt best-effort UIAutomation TabItem enumeration for one browser HWND."""
    if os.name != "nt":
        return []
    try:
        import comtypes
        import comtypes.client

        comtypes.CoInitialize()
        try:
            uia = comtypes.client.GetModule("UIAutomationCore.dll")
            eng = comtypes.client.CreateObject(
                "{ff48dba4-60ef-4201-aa87-54103eef594e}",
                interface=uia.IUIAutomation,
            )
            root_el = eng.ElementFromHandle(hwnd)
            if not root_el:
                return []
            # UIA_ControlTypePropertyId = 30003, UIA_TabItemControlTypeId = 50019, TreeScope_Descendants = 4
            cond = eng.CreatePropertyCondition(30003, 50019)
            tab_els = root_el.FindAll(4, cond)
            tabs: List[str] = []
            for idx in range(getattr(tab_els, "Length", 0)):
                item = tab_els.GetElement(idx)
                name = (getattr(item, "CurrentName", "") or "").strip()
                if name and name.lower() not in ("new tab", "search or enter web address") and name not in tabs:
                    tabs.append(name)
                elif name == "New Tab" and name not in tabs:
                    tabs.append(name)
            return tabs
        finally:
            try:
                comtypes.CoUninitialize()
            except Exception:
                pass
    except Exception:
        return []


def _match_tokens(app_name: str) -> Tuple[str, ...]:
    """Build normalized match tokens for an application query."""
    clean = (app_name or "").strip().lower()
    if not clean:
        return ()
    if clean in _APP_ALIASES:
        return _APP_ALIASES[clean]
    no_ext = clean[:-4] if clean.endswith(".exe") else clean
    compact = no_ext.replace(" ", "")
    tokens = [clean, no_ext, f"{no_ext}.exe"]
    if compact and compact != no_ext:
        tokens.extend([compact, f"{compact}.exe"])
    return tuple(dict.fromkeys(tokens))


def is_app_running(app_name: str) -> Dict[str, Any]:
    """Check in real time whether an application has active windows and/or running OS processes."""
    tokens = _match_tokens(app_name)
    if not tokens:
        return {
            "app_name": app_name,
            "running": False,
            "window_open": False,
            "foreground": False,
            "pids": [],
            "windows": [],
            "matched_exe": None,
        }

    live_wins = list_live_windows(browser_only=False)
    matched_wins: List[Dict[str, Any]] = []
    for w in live_wins:
        exe = (w.get("exe") or "").lower()
        title = (w.get("title") or "").lower()
        if any(tok in exe or tok in title for tok in tokens):
            matched_wins.append(w)

    matched_pids: List[int] = sorted({int(w["pid"]) for w in matched_wins if w.get("pid")})
    matched_exe: Optional[str] = next((w["exe"] for w in matched_wins if w.get("exe")), None)

    try:
        for proc in psutil.process_iter(["pid", "name", "exe"]):
            info = proc.info
            pname = (info.get("name") or "").lower()
            pexe = (info.get("exe") or "").lower()
            if any(tok == pname or tok in pname or tok in pexe for tok in tokens):
                pid_int = int(info["pid"])
                if pid_int not in matched_pids:
                    matched_pids.append(pid_int)
                if not matched_exe and pname:
                    matched_exe = pname
    except Exception as exc:
        logger.debug("Process check failed for '%s': %s", app_name, exc)

    return {
        "app_name": app_name,
        "running": bool(matched_wins or matched_pids),
        "window_open": bool(matched_wins),
        "foreground": any(w.get("is_active") for w in matched_wins),
        "pids": matched_pids,
        "windows": [w["title"] for w in matched_wins],
        "hwnds": [w["hwnd"] for w in matched_wins],
        "matched_exe": matched_exe,
    }


def focus_app_windows(app_name: str) -> bool:
    """Restore and focus the first matching open desktop window for app_name."""
    if os.name != "nt":
        return False
    status = is_app_running(app_name)
    hwnds = status.get("hwnds") or []
    if not hwnds:
        return False
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        SW_RESTORE = 9
        for hwnd in hwnds:
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, SW_RESTORE)
            user32.BringWindowToTop(hwnd)
            if user32.SetForegroundWindow(hwnd):
                return True
        return True
    except Exception as exc:
        logger.debug("Failed to focus app '%s': %s", app_name, exc)
        return False


def close_app_windows_or_processes(app_name: str) -> Dict[str, Any]:
    """Safely close open windows / processes matching app_name without touching protected OS processes."""
    tokens = _match_tokens(app_name)
    if not tokens:
        return {"success": False, "closed": False, "message": "Application name is required."}

    if any(tok in _PROTECTED_PROCESSES for tok in tokens):
        return {
            "success": False,
            "closed": False,
            "message": f"Refused to close protected system process '{app_name}'.",
        }

    status_before = is_app_running(app_name)
    if not status_before["running"]:
        return {
            "success": True,
            "closed": False,
            "already_closed": True,
            "message": f"'{app_name}' is not currently running.",
        }

    closed_windows = 0
    if os.name == "nt" and status_before.get("hwnds"):
        try:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            WM_CLOSE = 0x0010
            for hwnd in status_before["hwnds"]:
                user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                closed_windows += 1
            time.sleep(0.35)
        except Exception as exc:
            logger.debug("WM_CLOSE failed for '%s': %s", app_name, exc)

    # Verify if processes still linger (skip protected and current process PID)
    after = is_app_running(app_name)
    terminated_pids: List[int] = []
    if after["running"]:
        my_pid = os.getpid()
        for pid in after.get("pids", []):
            if pid == my_pid:
                continue
            try:
                proc = psutil.Process(pid)
                pname = (proc.name() or "").lower()
                if pname in _PROTECTED_PROCESSES:
                    continue
                proc.terminate()
                terminated_pids.append(pid)
            except Exception:
                pass
        if terminated_pids:
            time.sleep(0.25)

    final_state = is_app_running(app_name)
    return {
        "success": not final_state["window_open"] or not final_state["running"],
        "closed": closed_windows > 0 or len(terminated_pids) > 0,
        "still_running": final_state["running"],
        "message": (
            f"Closed '{app_name}'." if not final_state["running"]
            else f"Sent close signal to '{app_name}' ({closed_windows} window(s))."
        ),
    }


class DesktopStateMonitor:
    """Thread-safe tracker of live open apps, open browser tabs, and closed browser tabs."""

    _instance: Optional[DesktopStateMonitor] = None

    @classmethod
    def get_instance(cls) -> DesktopStateMonitor:
        """Return singleton DesktopStateMonitor instance."""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._open_tabs: List[Dict[str, Any]] = []
        self._closed_tabs: List[Dict[str, Any]] = []
        self._active_tab_title: Optional[str] = None
        self._launched_apps: Dict[str, str] = {}

    def record_app_launched(self, app_name: str) -> None:
        """Record timestamp of an app launch request."""
        with self._lock:
            self._launched_apps[app_name.lower().strip()] = time.strftime("%H:%M:%S")

    def refresh_browser_state(self, scan_uia: bool = True) -> Dict[str, Any]:
        """Inspect real-time browser windows and synchronize open vs. closed tab ledgers."""
        browser_wins = list_live_windows(browser_only=True)
        discovered_tabs: List[Dict[str, Any]] = []
        active_tab: Optional[str] = None
        uia_found_any = False

        for bw in browser_wins:
            win_title = bw["title"]
            clean_win_title = _strip_browser_suffix(win_title)
            if bw.get("is_active") and clean_win_title:
                active_tab = clean_win_title

            tab_names: List[str] = []
            if scan_uia:
                tab_names = _extract_uia_tabs_for_hwnd(bw["hwnd"])

            if tab_names:
                uia_found_any = True
                for tname in tab_names:
                    discovered_tabs.append({
                        "title": tname,
                        "browser": bw.get("exe") or "browser",
                        "hwnd": bw["hwnd"],
                        "active": (clean_win_title == tname),
                    })
            elif clean_win_title:
                discovered_tabs.append({
                    "title": clean_win_title,
                    "browser": bw.get("exe") or "browser",
                    "hwnd": bw["hwnd"],
                    "active": bool(bw.get("is_active")),
                })

        with self._lock:
            if not browser_wins:
                # All browser windows closed -> archive remaining open tabs as closed
                for old in self._open_tabs:
                    self._push_closed_locked(old)
                self._open_tabs = []
                self._active_tab_title = None
            elif uia_found_any:
                # Exact UIA tab list overrides ledger and detects user-closed tabs automatically
                new_titles = {t["title"] for t in discovered_tabs}
                for old in self._open_tabs:
                    if old.get("title") and old["title"] not in new_titles:
                        self._push_closed_locked(old)
                # Preserve known URLs from prior ledger entries
                url_by_title = {t.get("title"): t.get("url") for t in self._open_tabs if t.get("url")}
                for dt in discovered_tabs:
                    if dt["title"] in url_by_title:
                        dt["url"] = url_by_title[dt["title"]]
                self._open_tabs = discovered_tabs
                self._active_tab_title = active_tab or (discovered_tabs[0]["title"] if discovered_tabs else None)
            else:
                # Merge active window titles into tracked open tabs without erasing background tracked tabs
                existing_titles = {t.get("title") for t in self._open_tabs}
                for dt in discovered_tabs:
                    if dt["title"] not in existing_titles:
                        self._open_tabs.append(dt)
                if active_tab:
                    self._active_tab_title = active_tab
                elif discovered_tabs:
                    self._active_tab_title = discovered_tabs[0]["title"]

            return {
                "browser_open": bool(browser_wins),
                "browser_windows": [
                    {"title": w["title"], "exe": w["exe"], "hwnd": w["hwnd"], "is_active": w["is_active"]}
                    for w in browser_wins
                ],
                "open_tabs": list(self._open_tabs),
                "closed_tabs": list(self._closed_tabs),
                "active_tab": self._active_tab_title,
                "open_count": len(self._open_tabs),
                "closed_count": len(self._closed_tabs),
            }

    def _push_closed_locked(self, entry: Dict[str, Any]) -> None:
        title = (entry.get("title") or "").strip()
        if not title:
            return
        if self._closed_tabs and self._closed_tabs[0].get("title") == title:
            return
        closed_item = {
            "title": title,
            "url": entry.get("url"),
            "closed_at": time.strftime("%H:%M:%S"),
        }
        self._closed_tabs.insert(0, closed_item)
        if len(self._closed_tabs) > 25:
            self._closed_tabs = self._closed_tabs[:25]

    def record_tab_opened(self, title: str, url: Optional[str] = None, browser: Optional[str] = None) -> None:
        """Record a newly opened tab/URL and set it as active."""
        clean = _strip_browser_suffix(title) or (url or "New Tab")
        with self._lock:
            entry = {
                "title": clean,
                "url": url,
                "browser": browser or "browser",
                "opened_at": time.strftime("%H:%M:%S"),
            }
            if not any(t.get("title") == clean for t in self._open_tabs):
                self._open_tabs.append(entry)
            self._active_tab_title = clean

    def record_tab_closed(self, title: Optional[str] = None) -> Optional[Dict[str, Any]]:
        """Move the active or specified open tab into closed_tabs history."""
        with self._lock:
            target_idx = -1
            if title:
                low = title.lower().strip()
                for i, t in enumerate(self._open_tabs):
                    if low in (t.get("title") or "").lower():
                        target_idx = i
                        break
            if target_idx == -1 and self._active_tab_title:
                for i, t in enumerate(self._open_tabs):
                    if t.get("title") == self._active_tab_title:
                        target_idx = i
                        break
            if target_idx == -1 and self._open_tabs:
                target_idx = len(self._open_tabs) - 1

            removed: Optional[Dict[str, Any]] = None
            if 0 <= target_idx < len(self._open_tabs):
                removed = self._open_tabs.pop(target_idx)
                self._push_closed_locked(removed)
            elif title:
                removed = {"title": _strip_browser_suffix(title)}
                self._push_closed_locked(removed)

            self._active_tab_title = self._open_tabs[-1]["title"] if self._open_tabs else None
            return removed

    def record_tab_reopened(self) -> Optional[Dict[str, Any]]:
        """Pop the most recently closed tab back into open_tabs."""
        with self._lock:
            if not self._closed_tabs:
                return None
            restored = self._closed_tabs.pop(0)
            entry = {
                "title": restored["title"],
                "url": restored.get("url"),
                "browser": "browser",
            }
            self._open_tabs.append(entry)
            self._active_tab_title = entry["title"]
            return restored

    def record_browser_closed(self) -> None:
        """Archive all tracked open tabs into closed_tabs when the browser closes."""
        with self._lock:
            for t in reversed(self._open_tabs):
                self._push_closed_locked(t)
            self._open_tabs = []
            self._active_tab_title = None

    def format_live_context_prompt(self, scan_uia: bool = False) -> str:
        """Build a concise real-time desktop & browser state block for AI context injection."""
        try:
            wins = list_live_windows(browser_only=False)
            if not wins:
                return ""
            fg = next((w["title"] for w in wins if w.get("is_active")), None)
            open_apps = []
            for w in wins:
                exe_label = (w.get("exe") or "").replace(".exe", "") or w["title"][:32]
                entry = f"{exe_label} ({w['title'][:45]})"
                if entry not in open_apps:
                    open_apps.append(entry)
                if len(open_apps) >= 10:
                    break

            bstate = self.refresh_browser_state(scan_uia=scan_uia)
            lines = ["[LIVE DESKTOP STATE - REAL TIME]"]
            if fg:
                lines.append(f"- Foreground Window: {fg[:80]}")
            if open_apps:
                lines.append(f"- Currently Open Windows: {'; '.join(open_apps)}")
            lines.append(f"- Browser Open: {'Yes' if bstate['browser_open'] else 'No'}")
            if bstate["open_tabs"]:
                tab_names = [t["title"][:45] for t in bstate["open_tabs"][:8]]
                lines.append(f"- Open Tabs ({len(bstate['open_tabs'])}): {', '.join(tab_names)}")
            if bstate["closed_tabs"]:
                closed_names = [t["title"][:40] for t in bstate["closed_tabs"][:5]]
                lines.append(f"- Recently Closed Tabs: {', '.join(closed_names)}")
            return "\n".join(lines)
        except Exception:
            return ""
