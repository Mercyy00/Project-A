"""Universal Windows application, file, and folder discovery/launch service."""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys
import webbrowser
from typing import Any, List, Optional

from ui.services.intent_parsers import detect_user_intro, parse_note_or_reminder
from ui.services.response_formatter import normalize_command


def _server_mod() -> Any:
    return sys.modules.get("ui.server")


def _os_mod() -> Any:
    srv = _server_mod()
    return getattr(srv, "os", os) if srv is not None else os


def _subprocess_mod() -> Any:
    srv = _server_mod()
    return getattr(srv, "subprocess", subprocess) if srv is not None else subprocess


class AppLaunchResult(tuple):
    """A tuple subclass (label, detail) whose str() representation is label.
    Guarantees 100% compatibility with string formatting and tuple unpacking.
    """
    def __new__(cls, label: str, detail: Optional[str] = None):
        return super().__new__(cls, (label, detail))

    @property
    def label(self) -> str:
        return self[0]

    @property
    def detail(self) -> Optional[str]:
        return self[1]

    def __str__(self) -> str:
        return self[0]


def find_dynamic_app_in_system(app_name: str) -> Optional[Tuple[str, str]]:
    """Scan Windows Start Menu shortcuts and Program Files to dynamically locate installed software."""
    if platform.system().lower() != "windows":
        return None

    app_clean = app_name.lower().strip()
    search_dirs = [
        os.path.expandvars(r"%APPDATA%\Microsoft\Windows\Start Menu\Programs"),
        os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs"),
    ]

    for s_dir in search_dirs:
        p = Path(s_dir)
        if not p.exists():
            continue
        try:
            for item in p.rglob("*.lnk"):
                stem_lower = item.stem.lower()
                if app_clean in stem_lower or stem_lower.startswith(app_clean):
                    return (str(item.resolve()), item.stem)
        except Exception:
            pass

    return None


def find_user_file_or_folder(query: str) -> Optional[Tuple[Path, str]]:
    """Locate a requested file or folder on user's system (workspace, desktop, downloads, documents).
    Returns (Path, display_label) if found.
    """
    cleaned = query.strip().strip("'\"")
    if not cleaned:
        return None

    direct_path = Path(cleaned)
    if direct_path.exists():
        kind = "Folder" if direct_path.is_dir() else "File"
        return (direct_path.resolve(), f"{kind}: {direct_path.name}")

    search_roots = [
        Path(__file__).resolve().parent.parent,
        Path(os.path.expandvars(r"%USERPROFILE%\Desktop")),
        Path(os.path.expandvars(r"%USERPROFILE%\Downloads")),
        Path(os.path.expandvars(r"%USERPROFILE%\Documents")),
    ]

    query_lower = cleaned.lower()
    query_tokens = [t for t in query_lower.split() if len(t) > 2]

    for root in search_roots:
        if not root.exists():
            continue
        try:
            for item in root.iterdir():
                item_name_lower = item.name.lower()
                norm_name = item_name_lower.replace("_", " ").replace("-", " ")
                # 1. Exact name or stem match
                if query_lower == item_name_lower or query_lower == item.stem.lower():
                    kind = "Folder" if item.is_dir() else "File"
                    return (item.resolve(), f"{kind}: {item.name}")
                # 2. Substring match
                if len(query_lower) >= 4 and (query_lower in item_name_lower or query_lower in norm_name):
                    kind = "Folder" if item.is_dir() else "File"
                    return (item.resolve(), f"{kind}: {item.name}")
                # 3. Token match
                if query_tokens and all(t in norm_name for t in query_tokens):
                    kind = "Folder" if item.is_dir() else "File"
                    return (item.resolve(), f"{kind}: {item.name}")
        except Exception:
            continue

    return None


def deep_search_user_files(query: str, max_results: int = 5) -> List[Dict[str, str]]:
    """Deep search for files across user's primary folders."""
    clean_q = query.lower().strip()
    if not clean_q:
        return []

    results: List[Dict[str, str]] = []
    roots = [
        ("Workspace", str(Path(__file__).resolve().parent.parent)),
        ("Desktop", os.path.expandvars(r"%USERPROFILE%\Desktop")),
        ("Downloads", os.path.expandvars(r"%USERPROFILE%\Downloads")),
        ("Documents", os.path.expandvars(r"%USERPROFILE%\Documents")),
    ]

    for loc_name, path_str in roots:
        p = Path(path_str)
        if not p.exists():
            continue
        try:
            for item in p.rglob("*"):
                if item.is_file():
                    item_name_lower = item.name.lower()
                    norm_name = item_name_lower.replace("_", " ").replace("-", " ")
                    if clean_q in item_name_lower or clean_q in norm_name or all(w in norm_name for w in clean_q.split()):
                        results.append({
                            "name": item.name,
                            "path": str(item.resolve()),
                            "location": loc_name,
                            "size_kb": f"{round(item.stat().st_size / 1024, 1)} KB",
                        })
                        if len(results) >= max_results:
                            return results
        except Exception:
            pass

    return results


def get_running_user_processes(limit: int = 8) -> List[Dict[str, Any]]:
    """Inspect active host applications currently running with window handles or significant RAM."""
    procs: List[Dict[str, Any]] = []
    try:
        for p in psutil.process_iter(['pid', 'name', 'memory_info', 'cpu_percent']):
            try:
                name = p.info['name'] or ""
                if name.lower().endswith((".exe")):
                    clean_name = name[:-4]
                else:
                    clean_name = name

                ignored = (
                    "svchost", "system", "registry", "smss", "csrss", "wininit",
                    "services", "lsass", "winlogon", "fontdrvhost", "dwm",
                    "conhost", "sihost", "taskhostw", "explorer", "shellexperiencehost",
                    "searchhost", "startmenuexperiencehost", "textinputhost"
                )
                if clean_name.lower() in ignored:
                    continue

                mem_mb = round(p.info['memory_info'].rss / (1024 * 1024), 1) if p.info.get('memory_info') else 0
                if mem_mb > 40:
                    procs.append({
                        "pid": p.info['pid'],
                        "name": clean_name,
                        "ram_mb": mem_mb,
                    })
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
    except Exception:
        pass

    procs.sort(key=lambda x: x['ram_mb'], reverse=True)
    return procs[:limit]


def try_launch_system_app(user_text: str) -> Optional[AppLaunchResult]:
    """Universal desktop application, folder, file, and compound task launcher.
    Returns AppLaunchResult(label, detail) or None if text is not a launch intent.
    """
    norm = normalize_command(user_text)
    if not norm:
        return None

    # Treat common possessive wording as the same local folder request. Without
    # this normalization, "open my Downloads folder" falls through to the LLM
    # and may open a web search instead of Windows Explorer.
    norm = re.sub(
        r"\bmy\s+(?=(?:downloads?|documents?|desktop|pictures?|photos?|videos?|music)\b)",
        "",
        norm,
    )

    # Guard: Never treat conversational queries as launch requests
    non_app_triggers = (
        "who are you", "what are you", "who r u", "tell me about yourself",
        "introduce yourself", "tu kon ahes", "what can you do", "what are your capabilities",
        "who am i", "what is my name", "do you know my name", "whats my name", "what s my name",
        "current time", "what time", "what is the time", "tell me the time", "clock",
        "what date", "todays date", "system info", "check system specs",
        "system stats", "laptop specs", "my specs", "how much ram", "storage space",
        "what are my notes", "show my notes", "list notes", "my notes",
        "what are my reminders", "show reminders", "check reminders", "my reminders",
        "what are my tasks", "show my tasks", "list tasks", "my tasks",
        "show active tasks", "running apps", "what processes", "active tasks",
        "search file", "search files", "find file", "find files", "search pc",
        "weather", "havaman"
    )
    if any(norm == g or norm.startswith(g) for g in non_app_triggers):
        return None

    if detect_user_intro(user_text):
        return None

    # Leave ordered multi-tab searches to the core compound-action planner.
    # The single-search Chrome shortcut below would otherwise absorb the whole
    # sentence and search for every requested action as one query.
    if "search" in norm and re.search(r"\b(?:another|new) tab\b", norm):
        return None

    kind_check, _ = parse_note_or_reminder(user_text)
    if kind_check:
        return None

    greetings = (
        "heyy vajra", "hey vajra", "hi vajra", "hello vajra", "vajra",
        "heyy jarvis", "hey jarvis", "hi jarvis", "hello jarvis", "hi", "hello",
        "hey", "jarvis", "are you there", "good morning", "good evening", "good afternoon",
        "namaste", "namaskar"
    )
    if norm in greetings:
        return None

    # 1. System Folders & Drives Mapping
    system_folders = {
        "file manager": ("explorer.exe", "File Manager / Explorer"),
        "file explorer": ("explorer.exe", "File Manager / Explorer"),
        "files": ("explorer.exe", "File Manager / Explorer"),
        "my files": ("explorer.exe", "File Manager / Explorer"),
        "this pc": ("explorer.exe", "This PC / Explorer"),
        "my computer": ("explorer.exe", "My Computer / Explorer"),
        "downloads folder": (os.path.expandvars(r"%USERPROFILE%\Downloads"), "Downloads Folder"),
        "downloads": (os.path.expandvars(r"%USERPROFILE%\Downloads"), "Downloads Folder"),
        "download": (os.path.expandvars(r"%USERPROFILE%\Downloads"), "Downloads Folder"),
        "documents folder": (os.path.expandvars(r"%USERPROFILE%\Documents"), "Documents Folder"),
        "documents": (os.path.expandvars(r"%USERPROFILE%\Documents"), "Documents Folder"),
        "my documents": (os.path.expandvars(r"%USERPROFILE%\Documents"), "Documents Folder"),
        "desktop folder": (os.path.expandvars(r"%USERPROFILE%\Desktop"), "Desktop Folder"),
        "desktop": (os.path.expandvars(r"%USERPROFILE%\Desktop"), "Desktop Folder"),
        "pictures folder": (os.path.expandvars(r"%USERPROFILE%\Pictures"), "Pictures Folder"),
        "pictures": (os.path.expandvars(r"%USERPROFILE%\Pictures"), "Pictures Folder"),
        "photos": (os.path.expandvars(r"%USERPROFILE%\Pictures"), "Pictures Folder"),
        "my pictures": (os.path.expandvars(r"%USERPROFILE%\Pictures"), "Pictures Folder"),
        "videos folder": (os.path.expandvars(r"%USERPROFILE%\Videos"), "Videos Folder"),
        "videos": (os.path.expandvars(r"%USERPROFILE%\Videos"), "Videos Folder"),
        "my videos": (os.path.expandvars(r"%USERPROFILE%\Videos"), "Videos Folder"),
        "music folder": (os.path.expandvars(r"%USERPROFILE%\Music"), "Music Folder"),
        "music": (os.path.expandvars(r"%USERPROFILE%\Music"), "Music Folder"),
        "c drive": ("C:\\", "Local Disk (C:)"),
        "d drive": ("D:\\", "Local Disk (D:)"),
        "e drive": ("E:\\", "Local Disk (E:)"),
    }

    for folder_key, (target_path, label) in system_folders.items():
        if (
            norm == folder_key
            or norm == f"open {folder_key}"
            or norm == f"launch {folder_key}"
            or norm == f"start {folder_key}"
            or norm == f"show {folder_key}"
            or norm == f"khol {folder_key}"
            or norm == f"ugad {folder_key}"
            or norm.endswith(f"open {folder_key}")
            or norm.endswith(f"open {folder_key}.")
        ):
            try:
                if target_path == "explorer.exe":
                    _subprocess_mod().Popen(["explorer.exe", os.path.expandvars(r"%USERPROFILE%")])
                else:
                    if _os_mod().path.exists(target_path):
                        _subprocess_mod().Popen(["explorer.exe", target_path])
                    else:
                        _subprocess_mod().Popen(["explorer.exe", os.path.expandvars(r"%USERPROFILE%")])
                return AppLaunchResult(label, None)
            except Exception as exc:
                print(f"[WARN] Failed to open folder {label}: {exc}")

    # 2. Compound Task Handling
    if "whatsapp" in norm and ("send" in norm or "message" in norm):
        recipient = "contact"
        msg_text = ""
        m = re.search(r"(?:to|for)\s+([a-zA-Z0-9_]+)\s*(?:saying|message|that|say)?\s*(.*)$", user_text, re.IGNORECASE)
        if m:
            recipient = m.group(1).strip()
            msg_text = m.group(2).strip()
        if not msg_text:
            m_hi = re.search(r"send\s+([a-zA-Z0-9_\s]+?)\s+to\s+([a-zA-Z0-9_]+)", user_text, re.IGNORECASE)
            if m_hi:
                msg_text = m_hi.group(1).strip()
                recipient = m_hi.group(2).strip()

        try:
            from tools.whatsapp_tool import WhatsAppTool
            tool = WhatsAppTool()
            if msg_text:
                res = tool.send_message(msg_text, contact=recipient)
            else:
                res = tool.search_contact(recipient)
            if res.success:
                detail_msg = res.message
            else:
                detail_msg = f"{res.message} Target: {recipient}, Message: '{msg_text}'."
        except Exception as exc:
            detail_msg = f"Failed to automate WhatsApp: {exc}"
        return AppLaunchResult("WhatsApp", detail_msg)

    if ("chrome" in norm or "google" in norm or "browser" in norm) and ("search" in norm or "find" in norm or "look for" in norm):
        query = ""
        m_q = re.search(r"(?:search|find|for)\s+(?:about\s+)?(.*)$", user_text, re.IGNORECASE)
        if m_q:
            query = m_q.group(1).strip()
        detail_msg = f"Executing web search: '{query}'" if query else "Opening web browser for search"
        import urllib.parse
        search_url = f"https://www.google.com/search?q={urllib.parse.quote_plus(query)}" if query else "https://www.google.com"
        try:
            _subprocess_mod().Popen(["cmd.exe", "/c", f"start {search_url}"], shell=True)
        except Exception:
            webbrowser.open(search_url)
        return AppLaunchResult("Google Chrome", detail_msg)

    if "youtube" in norm and ("play" in norm or "song" in norm or "search" in norm or "video" in norm):
        query = ""
        m_yt = re.search(r"(?:play|search|for)\s+(.*)$", user_text, re.IGNORECASE)
        if m_yt:
            query = m_yt.group(1).strip()
            query = re.sub(r"\b(?:on\s+youtube|in\s+youtube|from\s+youtube)\b", "", query, flags=re.I).strip()
        from tools.youtube_tool import YouTubeControlTool
        yt_tool = YouTubeControlTool()
        if "search" in norm and not ("play" in norm or "song" in norm):
            res = yt_tool.run(action="search", query=query)
        else:
            res = yt_tool.run(action="play", query=query)
        detail_msg = res.message
        return AppLaunchResult("YouTube", detail_msg)

    if "notepad" in norm and ("write" in norm or "note" in norm or "meeting" in norm):
        m_np = re.search(r"(?:write|note|about)\s+(.*)$", user_text, re.IGNORECASE)
        note_content = m_np.group(1).strip() if m_np else ""
        _subprocess_mod().Popen(["notepad.exe"])
        detail_msg = f"Drafting note: '{note_content}'" if note_content else "Opening fresh document"
        return AppLaunchResult("Notepad", detail_msg)

    # 3. Direct Application Launching (with absolute paths & --new-window flag)
    direct_apps = [
        ("google chrome", [
            os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        ], "Google Chrome", "chrome"),
        ("chrome", [
            os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        ], "Google Chrome", "chrome"),
        ("brave", [
            os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
            os.path.expandvars(r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe"),
        ], "Brave Browser", "brave"),
        ("brave browser", [
            os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
            os.path.expandvars(r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe"),
        ], "Brave Browser", "brave"),
        ("whatsapp", [], "WhatsApp", "whatsapp:"),
        ("telegram", [
            os.path.expandvars(r"%APPDATA%\Telegram Desktop\Telegram.exe"),
        ], "Telegram Desktop", "telegram"),
        ("notepad", ["notepad.exe"], "Notepad", "notepad"),
        ("calc", ["calc.exe"], "Calculator", "calc"),
        ("calculator", ["calc.exe"], "Calculator", "calc"),
        ("command prompt", ["cmd.exe"], "Command Prompt", "cmd"),
        ("cmd", ["cmd.exe"], "Command Prompt", "cmd"),
        ("terminal", ["wt.exe", "powershell.exe", "cmd.exe"], "Terminal", "powershell"),
        ("powershell", ["powershell.exe"], "Windows PowerShell", "powershell"),
        ("task manager", ["taskmgr.exe"], "Task Manager", "taskmgr"),
        ("taskmgr", ["taskmgr.exe"], "Task Manager", "taskmgr"),
        ("vs code", ["code"], "Visual Studio Code", "code"),
        ("vscode", ["code"], "Visual Studio Code", "code"),
        ("code", ["code"], "Visual Studio Code", "code"),
        ("edge", ["msedge.exe"], "Microsoft Edge", "msedge"),
        ("microsoft edge", ["msedge.exe"], "Microsoft Edge", "msedge"),
        ("spotify", ["spotify.exe"], "Spotify", "spotify:"),
        ("snipping tool", ["snippingtool.exe"], "Snipping Tool", "snippingtool"),
        ("screenshot", ["snippingtool.exe"], "Snipping Tool", "snippingtool"),
        ("paint", ["mspaint.exe"], "MS Paint", "mspaint"),
    ]

    for key, paths, label, cmd_fallback in direct_apps:
        is_match = (
            norm == key
            or norm == f"open {key}"
            or norm == f"launch {key}"
            or norm == f"start {key}"
            or norm == f"run {key}"
            or norm == f"khol {key}"
            or norm == f"ugad {key}"
            or norm.endswith(f"open {key}")
            or norm.endswith(f"open {key}.")
        )
        if is_match:
            if key == "whatsapp":
                from tools.whatsapp_tool import WhatsAppTool
                res = WhatsAppTool().open_whatsapp()
                return AppLaunchResult("WhatsApp", res.message)
            launched = False
            for p in paths:
                if os.path.isfile(p):
                    try:
                        if "chrome.exe" in p.lower() or "brave.exe" in p.lower() or "msedge.exe" in p.lower():
                            _subprocess_mod().Popen([p, "--new-window"])
                        else:
                            _subprocess_mod().Popen([p])
                        launched = True
                        break
                    except Exception:
                        pass
            if not launched:
                try:
                    if ":" in cmd_fallback:
                        _subprocess_mod().Popen(f"cmd.exe /c start {cmd_fallback}", shell=True)
                    else:
                        _subprocess_mod().Popen(f"cmd.exe /c start {cmd_fallback}", shell=True)
                except Exception as exc:
                    print(f"[WARN] Failed to launch {label}: {exc}")
            return AppLaunchResult(label, None)

    # 4. Check for existing file or folder by name
    file_match = find_user_file_or_folder(norm.replace("open", "").strip())
    if file_match:
        f_path, f_label = file_match
        try:
            os.startfile(str(f_path))
            return AppLaunchResult(f_label, None)
        except Exception:
            return AppLaunchResult(f_label, None)

    # 5. Dynamic Start Menu discovery
    words = norm.split()
    target_candidate = ""
    if len(words) >= 2 and words[0] in ("open", "launch", "start", "run", "khol", "ugad"):
        target_candidate = " ".join(words[1:])
    elif len(words) == 1:
        target_candidate = words[0]

    if target_candidate:
        dyn = find_dynamic_app_in_system(target_candidate)
        if dyn:
            lnk_path, friendly_name = dyn
            try:
                os.startfile(lnk_path)
                return AppLaunchResult(friendly_name, None)
            except Exception as exc:
                print(f"[WARN] Dynamic launch failed for {friendly_name}: {exc}")

    return None
