"""Domain/application tool executor for Project JARVIS (VAJRA).

Handles tool discovery, intent-based tool selection, and confirmation-gated
tool dispatch without coupling the orchestrator to individual tool names.
"""

from __future__ import annotations

import inspect
import logging
import sys
from typing import Any, Callable, Dict, List, Optional

from core.confirmation_manager import ConfirmationManager
from core.interfaces import ConfirmationPolicyPort

logger = logging.getLogger(__name__)


class ToolExecutor:
    """Discovers, selects, and executes registered tools with confirmation checks."""

    def __init__(
        self,
        enable_tools: bool = True,
        confirmation_policy: Optional[ConfirmationPolicyPort] = None,
    ) -> None:
        """Initialize ToolExecutor and discover callable tool wrappers."""
        self.enable_tools: bool = enable_tools
        self.confirmation_policy: ConfirmationPolicyPort = (
            confirmation_policy or ConfirmationManager()
        )
        self.last_tool_steps: List[str] = []
        self.tools: List[Callable[..., Any]] = self.discover_tools() if enable_tools else []

    def execute_registered_tool(
        self,
        name: str,
        args: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """Dispatch a registered tool, delegating confirmation policy evaluation."""
        from tools.registry import execute_tool

        call_args = args or {}
        decision = self.confirmation_policy.evaluate(name, call_args)
        if decision.required and decision.reason:
            from tools.base import ToolResult

            prompt = self.confirmation_policy.request_confirmation(
                tool_name=name,
                reason=decision.reason,
                callback=execute_tool,
                args=call_args,
            )
            return ToolResult(
                success=False,
                data={"confirmation_required": True},
                message=prompt,
            )

        res = execute_tool(name, call_args)
        from core.prompt_security import EXTERNAL_CONTENT_TOOLS, sanitize_untrusted_content

        if name in EXTERNAL_CONTENT_TOOLS and getattr(res, "success", False) and getattr(res, "data", None):
            if isinstance(res.data, str):
                res = res.model_copy(
                    update={"data": sanitize_untrusted_content(res.data, source=name)}
                )
        return res

    def discover_tools(self) -> List[Callable[..., Any]]:
        """Discover and wrap available tools for Gemini automatic function calling.

        Returns:
            List of callable tool functions.
        """
        discovered: List[Callable[..., Any]] = []

        def get_system_stats() -> str:
            """Retrieves current laptop telemetry including CPU usage percentage, RAM usage, and battery status."""
            self.last_tool_steps.append("get_system_stats")
            try:
                from tools.registry import execute_tool
                result = execute_tool("get_system_stats")
                return result.to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to get system stats: {exc}"

        discovered.append(get_system_stats)

        def open_app(app_name: str) -> str:
            """Launches an installed desktop application or utility on the host machine.

            Args:
                app_name: Name of the application to open (e.g. 'notepad', 'calculator', 'paint', 'cmd', 'explorer', 'task manager').
            """
            self.last_tool_steps.append(f"open_app({app_name})")
            try:
                from tools.registry import execute_tool
                result = execute_tool("open_app", {"app_name": app_name})
                return result.to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to open app '{app_name}': {exc}"

        discovered.append(open_app)

        def check_app_status(app_name: str) -> str:
            """Checks in real time whether an application is currently open or running on Windows.

            Args:
                app_name: Name of the application to check (e.g. 'antigravity', 'chrome', 'vscode').
            """
            self.last_tool_steps.append(f"check_app_status({app_name})")
            try:
                from tools.registry import execute_tool
                result = execute_tool("check_app_status", {"app_name": app_name})
                return result.to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to check app status for '{app_name}': {exc}"

        discovered.append(check_app_status)

        def close_app(app_name: str) -> str:
            """Safely closes a currently open desktop application.

            Args:
                app_name: Name of the application to close (e.g. 'chrome', 'antigravity', 'notepad').
            """
            self.last_tool_steps.append(f"close_app({app_name})")
            try:
                from tools.registry import execute_tool
                result = execute_tool("close_app", {"app_name": app_name})
                return result.to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to close '{app_name}': {exc}"

        discovered.append(close_app)

        def list_directory(directory_path: str = ".") -> str:
            """Lists files and folders inside the specified directory path.

            Args:
                directory_path: Path of the directory to list (defaults to current directory '.').
            """
            self.last_tool_steps.append(f"list_directory({directory_path})")
            try:
                from tools.registry import execute_tool
                result = execute_tool("list_directory", {"directory_path": directory_path})
                return result.to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to list directory '{directory_path}': {exc}"

        discovered.append(list_directory)

        def open_website(site: str) -> str:
            """Opens a website shortcut (e.g. 'youtube', 'google', 'gmail', 'github') or full HTTP/HTTPS URL in the default browser.

            Args:
                site: Shortcut name or full URL to open.
            """
            self.last_tool_steps.append(f"open_website({site})")
            try:
                from tools.registry import execute_tool
                result = execute_tool("open_website", {"site": site})
                return result.to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to open website '{site}': {exc}"

        discovered.append(open_website)

        def search_web(query: str, site: str = "google") -> str:
            """Searches the web or YouTube for a query using the default web browser.

            Args:
                query: Search keyword or query string.
                site: Target search engine ('google' or 'youtube'). Defaults to 'google'.
            """
            self.last_tool_steps.append(f"search_web({query}, site={site})")
            try:
                from tools.registry import execute_tool
                result = execute_tool("search_web", {"query": query, "site": site})
                return result.to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to search web for '{query}': {exc}"

        discovered.append(search_web)

        def read_file(file_path: str) -> str:
            """Reads the contents of a text file inside workspace/ or temp_ directories.

            Args:
                file_path: Relative or absolute path to the file to read.
            """
            self.last_tool_steps.append(f"read_file({file_path})")
            try:
                from tools.registry import execute_tool
                result = execute_tool("read_file", {"file_path": file_path})
                return result.to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to read file '{file_path}': {exc}"

        discovered.append(read_file)

        def write_file(file_path: str, content: str, overwrite: bool = False) -> str:
            """Writes text content to a file inside Desktop, Documents, Downloads, workspace/, or temp_ directories.

            Args:
                file_path: Target file path to write to (e.g. 'Desktop/note.txt', 'workspace/file.txt').
                content: Text content to write into the file.
                overwrite: If True, overwrite an existing file (triggers confirmation gate).
            """
            self.last_tool_steps.append(f"write_file({file_path})")
            try:
                result = self.execute_registered_tool(
                    "write_file", {"file_path": file_path, "content": content, "overwrite": overwrite}
                )
                return result.to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to write file '{file_path}': {exc}"

        discovered.append(write_file)

        def type_text(text: str, press_enter: bool = False) -> str:
            """Types text using keyboard automation.

            Args:
                text: The text string to type.
                press_enter: Whether to press Enter after typing.
            """
            self.last_tool_steps.append(f"type_text('{text}')")
            try:
                from tools.registry import execute_tool
                result = execute_tool("type_text", {"text": text, "press_enter": press_enter})
                return result.to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to type text: {exc}"

        discovered.append(type_text)

        def press_keys(keys: str) -> str:
            """Simulates pressing a key or key combination (e.g. 'ctrl+s', 'enter').

            Args:
                keys: Key or key combination string.
            """
            self.last_tool_steps.append(f"press_keys('{keys}')")
            try:
                from tools.registry import execute_tool
                result = execute_tool("press_keys", {"keys": keys})
                return result.to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to press keys '{keys}': {exc}"

        discovered.append(press_keys)

        def click(x: Optional[int] = None, y: Optional[int] = None) -> str:
            """Clicks mouse at coordinates (x, y) or at current cursor position if omitted."""
            self.last_tool_steps.append(f"click({x}, {y})")
            try:
                from tools.registry import execute_tool
                args = {}
                if x is not None:
                    args["x"] = x
                if y is not None:
                    args["y"] = y
                return execute_tool("click", args).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to click: {exc}"

        discovered.append(click)

        def scroll(clicks: int = 3) -> str:
            """Scrolls mouse wheel up (positive integer) or down (negative integer)."""
            self.last_tool_steps.append(f"scroll({clicks})")
            try:
                from tools.registry import execute_tool
                return execute_tool("scroll", {"clicks": clicks}).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to scroll: {exc}"

        discovered.append(scroll)

        def run_command(command: str, cwd: Optional[str] = None) -> str:
            """Executes a shell command (such as npm, pip, python, node, git, build commands) inside safe project directory."""
            self.last_tool_steps.append(f"run_command('{command}')")
            try:
                args = {"command": command}
                if cwd:
                    args["cwd"] = cwd
                return self.execute_registered_tool("run_command", args).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to run command: {exc}"

        discovered.append(run_command)

        def edit_file(file_path: str, target_text: str, replacement_text: str) -> str:
            """Edits a file by replacing target_text with replacement_text."""
            self.last_tool_steps.append(f"edit_file('{file_path}')")
            try:
                from tools.registry import execute_tool
                return execute_tool("edit_file", {
                    "file_path": file_path,
                    "target_text": target_text,
                    "replacement_text": replacement_text,
                }).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to edit file: {exc}"

        discovered.append(edit_file)

        def run_python(code: Optional[str] = None, file_path: Optional[str] = None) -> str:
            """Executes inline Python code or runs a Python script file."""
            self.last_tool_steps.append("run_python")
            try:
                args = {}
                if code:
                    args["code"] = code
                if file_path:
                    args["file_path"] = file_path
                return self.execute_registered_tool("run_python", args).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to run python: {exc}"

        discovered.append(run_python)

        def take_screenshot() -> str:
            """Captures a full screenshot of the active desktop screen."""
            self.last_tool_steps.append("take_screenshot")
            try:
                from tools.registry import execute_tool
                return execute_tool("take_screenshot").to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to take screenshot: {exc}"

        discovered.append(take_screenshot)

        def describe_screen(question: str) -> str:
            """Analyzes the computer screen and answers a question about what is currently visible."""
            self.last_tool_steps.append(f"describe_screen('{question}')")
            try:
                from tools.registry import execute_tool
                return execute_tool("describe_screen", {"question": question}).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to describe screen: {exc}"

        discovered.append(describe_screen)

        def save_note(title: str, content: str) -> str:
            """Saves an important note, reminder, or piece of information into persistent memory."""
            self.last_tool_steps.append(f"save_note('{title}')")
            try:
                from tools.registry import execute_tool
                return execute_tool("save_note", {"title": title, "content": content}).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to save note: {exc}"

        discovered.append(save_note)

        def search_notes(query: str) -> str:
            """Searches previously saved notes and memory for a keyword or topic."""
            self.last_tool_steps.append(f"search_notes('{query}')")
            try:
                from tools.registry import execute_tool
                return execute_tool("search_notes", {"query": query}).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to search notes: {exc}"

        discovered.append(search_notes)

        def set_volume(level: int) -> str:
            """Sets the Windows master audio volume to a specified percentage between 0 and 100.

            Args:
                level: Volume percentage from 0 (mute) to 100 (maximum).
            """
            self.last_tool_steps.append(f"set_volume({level})")
            try:
                from tools.registry import execute_tool
                return execute_tool("set_volume", {"level": level}).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to set volume: {exc}"

        discovered.append(set_volume)

        def set_brightness(level: int) -> str:
            """Sets the display screen brightness to a percentage between 0 and 100.

            Args:
                level: Brightness percentage from 0 to 100.
            """
            self.last_tool_steps.append(f"set_brightness({level})")
            try:
                from tools.registry import execute_tool
                return execute_tool("set_brightness", {"level": level}).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to set brightness: {exc}"

        discovered.append(set_brightness)

        def lock_screen() -> str:
            """Immediately locks the Windows workstation screen."""
            self.last_tool_steps.append("lock_screen")
            try:
                from tools.registry import execute_tool
                return execute_tool("lock_screen").to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to lock screen: {exc}"

        discovered.append(lock_screen)

        def battery() -> str:
            """Retrieves battery charge percentage, charging status, and remaining power time."""
            self.last_tool_steps.append("battery")
            try:
                from tools.registry import execute_tool
                return execute_tool("battery").to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to inspect battery: {exc}"

        discovered.append(battery)

        def list_windows(include_empty: bool = False) -> str:
            """Lists all visible and active application windows on the desktop.

            Args:
                include_empty: Whether to include windows without titles.
            """
            self.last_tool_steps.append("list_windows")
            try:
                from tools.registry import execute_tool
                return execute_tool("list_windows", {"include_empty": include_empty}).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to list windows: {exc}"

        discovered.append(list_windows)

        def focus_window(title: str) -> str:
            """Brings an open application window matching the title to the foreground.

            Args:
                title: Window title or substring to search for.
            """
            self.last_tool_steps.append(f"focus_window('{title}')")
            try:
                from tools.registry import execute_tool
                return execute_tool("focus_window", {"title": title}).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to focus window: {exc}"

        discovered.append(focus_window)

        def minimize_window(title: str) -> str:
            """Minimizes an open application window matching the given title substring.

            Args:
                title: Window title or substring to search for.
            """
            self.last_tool_steps.append(f"minimize_window('{title}')")
            try:
                from tools.registry import execute_tool
                return execute_tool("minimize_window", {"title": title}).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to minimize window: {exc}"

        discovered.append(minimize_window)

        def clipboard_read() -> str:
            """Reads and returns the current text content stored in the system clipboard."""
            self.last_tool_steps.append("clipboard_read")
            try:
                from tools.registry import execute_tool
                return execute_tool("clipboard_read").to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to read clipboard: {exc}"

        discovered.append(clipboard_read)

        def clipboard_write(text: str) -> str:
            """Copies the given text into the system clipboard.

            Args:
                text: Text string to copy to the clipboard.
            """
            self.last_tool_steps.append(f"clipboard_write('{text}')")
            try:
                from tools.registry import execute_tool
                return execute_tool("clipboard_write", {"text": text}).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to write clipboard: {exc}"

        discovered.append(clipboard_write)

        def explain_screen_error(question: Optional[str] = None) -> str:
            """Analyzes the screen specifically for error messages, stack traces, or dialogs."""
            self.last_tool_steps.append("explain_screen_error")
            try:
                from tools.registry import execute_tool
                args = {"question": question} if question else {}
                return execute_tool("explain_screen_error", args).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to explain screen error: {exc}"

        discovered.append(explain_screen_error)

        def click_element(description: str) -> str:
            """Visually locates a UI element on screen by natural language description and clicks it.

            Args:
                description: Visual description of the target UI button, icon, or text to click.
            """
            self.last_tool_steps.append(f"click_element('{description}')")
            try:
                from tools.registry import execute_tool
                return execute_tool("click_element", {"description": description}).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to click element: {exc}"

        discovered.append(click_element)

        def open_file(file_path: str) -> str:
            """Opens a document, image, or file using its default associated desktop application.

            Args:
                file_path: Path to the file to open (e.g. 'workspace/report.pdf'). Must be inside workspace/ or allowed safe directories.
            """
            self.last_tool_steps.append(f"open_file('{file_path}')")
            try:
                from tools.registry import execute_tool
                return execute_tool("open_file", {"file_path": file_path}).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to open file '{file_path}': {exc}"

        discovered.append(open_file)

        def open_settings_page(page: str) -> str:
            """Opens a specific Windows Settings page (e.g. 'display', 'sound', 'bluetooth', 'wifi', 'network', 'battery', 'apps').

            Args:
                page: Name of the settings page to open.
            """
            self.last_tool_steps.append(f"open_settings_page('{page}')")
            try:
                from tools.registry import execute_tool
                return execute_tool("open_settings_page", {"page": page}).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to open settings page '{page}': {exc}"

        discovered.append(open_settings_page)

        def do_on_screen(goal: str, max_steps: int = 5) -> str:
            """Autonomously performs a multi-step task on the desktop screen using the Look-Decide-Act agent loop.

            Args:
                goal: The goal or task to achieve on screen (e.g. 'open the File menu in Notepad', 'scroll down').
                max_steps: Maximum number of visual action steps to attempt (default: 5).
            """
            self.last_tool_steps.append(f"do_on_screen('{goal}')")
            try:
                from tools.registry import execute_tool
                return execute_tool("do_on_screen", {"goal": goal, "max_steps": max_steps}).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to execute task on screen: {exc}"

        discovered.append(do_on_screen)

        def explain_code_on_screen(task: str = "explain", active_window: bool = True) -> str:
            """Analyzes source code or terminal output visible on the screen, providing explanations or bug fixes.

            Args:
                task: Action type: 'explain' to explain the code, or 'fix' to diagnose and provide corrected code.
                active_window: Whether to crop capture to the active editor window (default: True).
            """
            self.last_tool_steps.append(f"explain_code_on_screen(task='{task}')")
            try:
                from tools.registry import execute_tool
                return execute_tool("explain_code_on_screen", {"task": task, "active_window": active_window}).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to explain code on screen: {exc}"

        discovered.append(explain_code_on_screen)

        def create_pdf(
            title: str,
            sections: List[Dict[str, Any]],
            theme: str = "clean_light",
            auto_open: bool = True,
            out_dir: str = "workspace",
            **kwargs: Any,
        ) -> str:
            """Generates a professionally styled PDF document with cover page, bento grids, and typography.

            Args:
                title: Title of the PDF document.
                sections: List of sections, each a dict with 'heading' and optional 'text', 'bullets', 'metrics', or 'table'.
                theme: Visual theme: 'clean_light', 'dark_pro', or 'colourful'.
                auto_open: Whether to automatically launch the generated PDF in the default viewer.
                out_dir: Output directory (e.g. 'Desktop' to save directly to user's desktop, or 'workspace').
            """
            self.last_tool_steps.append(f"create_pdf('{title}')")
            try:
                from tools.registry import execute_tool
                args = {
                    "title": title,
                    "sections": sections,
                    "theme": theme,
                    "auto_open": auto_open,
                    "out_dir": out_dir,
                }
                args.update(kwargs)
                return execute_tool("create_pdf", args).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to create PDF '{title}': {exc}"

        discovered.append(create_pdf)

        def create_docx(
            title: str,
            sections: List[Dict[str, Any]],
            theme: str = "clean_light",
            auto_open: bool = True,
            out_dir: str = "workspace",
            **kwargs: Any,
        ) -> str:
            """Generates an executive Word document (.docx) with structured tables, callouts, and typography.

            Args:
                title: Title of the Word document.
                sections: List of sections with 'heading' and optional 'text', 'bullets', 'metrics', or 'table'.
                theme: Visual theme: 'clean_light', 'dark_pro', or 'colourful'.
                auto_open: Whether to automatically open the generated document in Microsoft Word.
                out_dir: Output directory (e.g. 'Desktop' to save directly to user's desktop, or 'workspace').
            """
            self.last_tool_steps.append(f"create_docx('{title}')")
            try:
                from tools.registry import execute_tool
                args = {
                    "title": title,
                    "sections": sections,
                    "theme": theme,
                    "auto_open": auto_open,
                    "out_dir": out_dir,
                }
                args.update(kwargs)
                return execute_tool("create_docx", args).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to create Word document '{title}': {exc}"

        discovered.append(create_docx)

        def create_pptx(
            title: str,
            sections: List[Dict[str, Any]],
            theme: str = "clean_light",
            auto_open: bool = True,
            out_dir: str = "workspace",
            **kwargs: Any,
        ) -> str:
            """Generates a high-impact PowerPoint presentation deck (.pptx) with modern layout and slides.

            Args:
                title: Title of the presentation.
                sections: List of slide sections with 'heading' and optional 'text', 'bullets', 'metrics', or 'table'.
                theme: Visual theme: 'clean_light', 'dark_pro', or 'colourful'.
                auto_open: Whether to automatically open the generated deck in PowerPoint.
                out_dir: Output directory (e.g. 'Desktop' to save directly to user's desktop, or 'workspace').
            """
            self.last_tool_steps.append(f"create_pptx('{title}')")
            try:
                from tools.registry import execute_tool
                args = {
                    "title": title,
                    "sections": sections,
                    "theme": theme,
                    "auto_open": auto_open,
                    "out_dir": out_dir,
                }
                args.update(kwargs)
                return execute_tool("create_pptx", args).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to create PowerPoint presentation '{title}': {exc}"

        discovered.append(create_pptx)

        def create_document(
            topic: str = "",
            kind: str = "pdf",
            language: str = "en",
            theme: str = "clean_light",
            auto_open: bool = True,
            out_dir: str = "workspace",
            **kwargs: Any,
        ) -> str:
            """Generates a complete, multi-section document (PDF, DOCX, PPTX, or Web) from a high-level topic or prompt.

            Args:
                topic: Topic or theme of the document (e.g. 'Core Java Important Concepts', 'AI in Education').
                kind: Document format to generate: 'pdf', 'docx', 'pptx', or 'web'.
                language: Language code: 'en' (English), 'hi' (Hindi), or 'mr' (Marathi).
                theme: Visual theme: 'clean_light', 'dark_pro', or 'colourful'.
                auto_open: Whether to automatically open the document upon creation.
                out_dir: Output directory (e.g. 'Desktop' to save directly to user's desktop, or 'workspace').
            """
            clean_t = (topic or kwargs.get("title") or kwargs.get("prompt") or "").strip()
            self.last_tool_steps.append(f"create_document('{clean_t}', kind='{kind}')")
            try:
                from tools.registry import execute_tool
                args = {
                    "topic": clean_t,
                    "kind": kind,
                    "language": language,
                    "theme": theme,
                    "auto_open": auto_open,
                    "out_dir": out_dir,
                }
                args.update(kwargs)
                return execute_tool("create_document", args).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to create document for '{clean_t}': {exc}"

        discovered.append(create_document)

        def send_telegram(text: str, file_path: str = "") -> str:
            """Sends an instant message notification or status alert to the owner's phone via Telegram.

            Args:
                text: The message content to send to the owner.
            """
            self.last_tool_steps.append("send_telegram")
            try:
                args: Dict[str, Any] = {"text": text}
                if file_path:
                    args["file_path"] = file_path
                return self.execute_registered_tool("send_telegram", args).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to send Telegram message: {exc}"

        discovered.append(send_telegram)

        def whatsapp_control(
            action: str = "open",
            contact: Optional[str] = None,
            message: Optional[str] = None,
        ) -> str:
            """Automates WhatsApp interactions on Windows: open WhatsApp ('open'), search a contact ('search'), or send a message ('send').

            Args:
                action: Action to perform: 'open', 'search', or 'send'.
                contact: Name or phone number of the target contact or group.
                message: The text message content to send.
            """
            self.last_tool_steps.append(f"whatsapp_control(action='{action}', contact={contact!r})")
            try:
                args = {"action": action, "contact": contact, "message": message}
                return self.execute_registered_tool("whatsapp_control", args).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to control WhatsApp: {exc}"

        discovered.append(whatsapp_control)

        def youtube_control(
            action: str = "play",
            query: Optional[str] = None,
            url: Optional[str] = None,
            index: int = 1,
            scroll_amount: int = 6,
        ) -> str:
            """Controls YouTube video playback and navigation: play videos, pause/resume, fullscreen/exit fullscreen, scroll down/up, click and open video, mute, volume, seek, next/prev video, captions, and speed.

            Args:
                action: Action to perform ('play', 'pause', 'resume', 'toggle_play', 'fullscreen', 'exit_fullscreen', 'scroll_down', 'scroll_up', 'click_video', 'mute', 'volume_up', 'volume_down', 'skip_forward', 'skip_backward', 'next', 'prev', 'captions', 'speed_up', 'slow_down', 'restart', 'theater_mode', 'miniplayer', or 'search').
                query: Video search query or song title when playing or searching.
                url: Optional direct YouTube video URL to open and play.
                index: Video result number (1 for first video, 2 for second) when clicking/opening a video.
                scroll_amount: Number of scroll notches when scrolling up or down.
            """
            self.last_tool_steps.append(f"youtube_control(action='{action}', query={query!r})")
            try:
                from tools.registry import execute_tool
                args = {
                    "action": action,
                    "query": query,
                    "url": url,
                    "index": index,
                    "scroll_amount": scroll_amount,
                }
                return execute_tool("youtube_control", args).to_llm_string()
            except Exception as exc:
                return f"[FAILED] Failed to control YouTube: {exc}"

        discovered.append(youtube_control)

        # Keep Gemini capabilities aligned with the registry and preserve each
        # tool's real JSON schema for function calling.
        try:
            from tools.registry import (
                auto_load_module_tools,
                get_registered_tools,
                get_tools_schema,
            )

            auto_load_module_tools()
            schema_by_name: Dict[str, Dict[str, Any]] = {}
            for schema in get_tools_schema():
                if not isinstance(schema, dict):
                    continue
                if "name" in schema:
                    schema_by_name[schema["name"]] = schema
                elif "function" in schema and isinstance(schema["function"], dict):
                    fn = schema["function"]
                    if "name" in fn:
                        schema_by_name[fn["name"]] = fn

            for registered_tool in get_registered_tools():
                if registered_tool.name in {tool.__name__ for tool in discovered}:
                    continue

                def invoke_registered_tool(
                    _tool_name: str = registered_tool.name,
                    **kwargs: Any,
                ) -> str:
                    """Invoke a registered JARVIS capability by its canonical name."""
                    self.last_tool_steps.append(f"{_tool_name}({kwargs})")
                    try:
                        return self.execute_registered_tool(
                            _tool_name, kwargs
                        ).to_llm_string()
                    except Exception as exc:
                        return f"[FAILED] Failed to execute {_tool_name}: {exc}"

                invoke_registered_tool.__name__ = registered_tool.name
                tool_schema = schema_by_name.get(registered_tool.name, {})
                properties = tool_schema.get("parameters", {}).get("properties", {})
                required = set(tool_schema.get("parameters", {}).get("required", []))
                parameter_docs = []
                schema_parameters: List[inspect.Parameter] = []
                python_types = {
                    "string": str,
                    "integer": int,
                    "number": float,
                    "boolean": bool,
                    "array": List[Any],
                    "object": Dict[str, Any],
                }
                for parameter_name, parameter_schema in properties.items():
                    description = parameter_schema.get("description", "").strip()
                    if description:
                        parameter_docs.append(f"{parameter_name}: {description}")
                    raw_type = parameter_schema.get("type", "string")
                    t = (raw_type[0] if raw_type else "string") if isinstance(raw_type, list) else raw_type
                    parameter_type = python_types.get(t, Any)
                    default_value = (
                        inspect.Parameter.empty
                        if parameter_name in required
                        else parameter_schema.get("default", None)
                    )
                    schema_parameters.append(
                        inspect.Parameter(
                            parameter_name,
                            inspect.Parameter.KEYWORD_ONLY,
                            default=default_value,
                            annotation=parameter_type,
                        )
                    )
                invoke_registered_tool.__signature__ = inspect.Signature(
                    schema_parameters
                )
                invoke_registered_tool.__doc__ = registered_tool.description
                if parameter_docs:
                    invoke_registered_tool.__doc__ += "\nParameters:\n" + "\n".join(
                        parameter_docs
                    )
                discovered.append(invoke_registered_tool)
        except Exception as exc:
            print(f"[WARN] Failed to expose all registered tools to Gemini: {exc}", file=sys.stderr)

        return discovered

    def select_tools_for_request(self, user_message: str) -> List[Callable[..., Any]]:
        """Select only tools relevant to a request to reduce Gemini prompt tokens.

        Args:
            user_message: Current user request.

        Returns:
            Relevant Gemini-callable tools, or an empty list for ordinary chat.
        """
        if not self.enable_tools:
            return []

        text = user_message.casefold()
        groups: Dict[str, tuple[str, ...]] = {
            "screen": (
                "screen", "screenshot", "visible", "what do you see", "on my monitor",
                "on my display", "screen error", "code on screen", "click the button",
            ),
            "documents": (
                "pdf", "docx", "word document", "powerpoint", "pptx", "presentation",
                "create a document", "make a document", "generate a report", "resume", "cv",
                "create a chart", "create a website",
            ),
            "messaging": (
                "telegram", "whatsapp", "send ", "message ", "message to", "text ", "text my",
                "draft ", "compose ", "write a message", "write message", "write an email",
                "write email", "polish ", "reply ", "send it", "notify ", "send an alert",
                "share file", "send file", "share document", "share image",
            ),
            "memory": (
                "remember", "save a note", "save note", "search my notes", "my notes",
                "what did i tell you", "what do you remember", "what do you know about me",
                "learn", "learned", "teach", "skill", "custom skill", "call me", "my favorite",
                "where did i write", "semantic memory", "index folder", "semantic search", "rag",
            ),
            "calendar": (
                "calendar", "tomorrow", "what's on tomorrow", "whats on tomorrow", "schedule",
                "meeting", "agenda", "upcoming meetings", "events today",
            ),
            "email": (
                "email", "gmail", "inbox", "unread emails", "draft a reply", "reply to this",
                "send email", "draft email", "check my emails",
            ),
            "research": (
                "research ", "research and make", "with sources", "research report",
                "scrape", "extract table", "scrape webpage", "make a report with sources",
            ),
            "gui_agent": (
                "look-decide-act", "look decide act", "gui agent", "autonomous click",
                "control screen", "do on screen",
            ),
            "watchdog": (
                "watchdog", "hardware watchdog", "battery 15%", "disk almost full",
                "disk full", "hardware health", "proactive alert", "meeting in 10 minutes",
            ),
            "learning": (
                "learn", "learned", "teach", "skill", "skills", "custom skill",
                "remember that", "remember my", "remember this", "recall", "what do you remember",
                "what do you know", "what have you learned", "call me", "speaking style",
                "custom command", "procedure", "forget skill", "forget fact",
            ),
            "weather": ("weather", "forecast", "temperature in", "humidity in"),
            "web": (
                "search ", "search the web", "search online", "look up", "latest", "current news",
                "research ", "fact check", "fact-check", "today's news", "recent news",
            ),
            "files": (
                "file", "folder", "folders", "directory", "directories", "drive", "drives",
                "c drive", "d drive", "explorer", "file manager", "search folder",
                "search folders", "open drive", "look at folder", "inspect folder",
                "downloads", "desktop", "documents folder", "read the", "write to",
                "edit the", "organize my",
            ),
            "browser": (
                "browser", "chrome", "edge", "brave", "firefox", "tab", "tabs",
                "next tab", "previous tab", "tab ahead", "tab behind", "switch tab",
                "reopen tab", "close tab", "close all tabs", "open tabs", "closed tabs",
                "reload tab", "reload browser", "scroll page",
                "zoom in", "zoom out", "zoom reset", "click link", "find in page",
                "close browser",
            ),
            "youtube": (
                "youtube", "video", "play ", "pause", "resume", "fullscreen",
                "full screen", "out full screen", "exit fullscreen", "scroll youtube",
                "scroll down", "scroll up", "click video", "open video", "mute",
                "unmute", "skip ", "rewind", "captions", "subtitles", "playback",
            ),
            "youtube_music": (
                "youtube music", "yt music", "music.youtube", "song", "songs",
                "next song", "previous song", "lyrics", "lyrics section",
                "reload tab", "play song", "music", "listen to", "shuffle", "repeat",
            ),
            "apps": (
                "open ", "launch ", "start the app", "open an app", "close ", "quit ",
                "still open", "already open", "is ", "running", "browser", "chrome",
                "tab", "website", "url", "window", "antigravity",
            ),
            "system": (
                "system status", "system specs", "cpu", "ram", "battery", "volume",
                "brightness", "lock my computer", "open settings", "computer settings",
                "settings page", "windows settings", "wifi settings",
            ),
            "computer_control": (
                "type this", "type into", "press the", "press key", "click at", "move the mouse",
                "scroll ", "clipboard", "focus the window", "minimize the window",
            ),
            "code": (
                "run command", "run this code", "execute command", "execute this code",
                "run python", "edit this code", "developer agent", "dev agent", "terminal command",
                "vscode", "vs code", "code for me", "scaffold", "antigravity", "prompt antigravity",
            ),
            "protocol": (
                "present yourself", "stark protocol", "stark protocols", "vajra protocol",
                "presentation mode", "showcase mode", "show your pdfs", "greet the class",
                "next slide", "previous slide", "exit protocol", "stop presentation",
            ),
            "vision_mode": (
                "vision mode", "live vision", "open camera", "start camera",
                "access my camera", "in my hand", "look at my hand",
            ),
            "missions": (
                "mission section", "mission list", "missions section", "do this mission",
                "start mission", "background mission", "put this into our mission",
            ),
        }

        group_tools: Dict[str, set[str]] = {
            "screen": {
                "capture_screen", "describe_screen", "take_screenshot", "explain_screen_error",
                "click_element", "do_on_screen", "explain_code_on_screen",
            },
            "documents": {
                "create_pdf", "create_docx", "create_pptx", "create_website", "create_chart",
                "create_document", "generate_report", "create_template_document",
            },
            "messaging": {"send_telegram", "whatsapp_control", "compose_and_send_message", "gmail_tool"},
            "memory": {"save_note", "search_notes", "skill_learner", "semantic_memory"},
            "calendar": {"google_calendar", "hardware_watchdog"},
            "email": {"gmail_tool", "compose_and_send_message"},
            "research": {"research_and_report", "scrape_webpage", "search_web", "create_pdf"},
            "gui_agent": {"gui_agent", "do_on_screen", "click_element", "capture_screen"},
            "watchdog": {"hardware_watchdog", "get_system_stats", "battery"},
            "learning": {"skill_learner", "save_note", "search_notes"},
            "weather": {"weather_report"},
            "web": {"search_web", "open_website"},
            "files": {
                "open_file", "list_directory", "read_file", "write_file", "organize_desktop",
                "set_wallpaper", "file_manager_control",
            },
            "browser": {"browser_control", "click", "scroll", "press_keys", "open_website"},
            "apps": {"open_app", "check_app_status", "close_app", "open_website", "browser_control", "youtube_control", "youtube_music_control", "file_manager_control", "list_windows", "focus_window"},
            "youtube": {"youtube_control", "browser_control", "click", "scroll", "press_keys"},
            "youtube_music": {"youtube_music_control", "youtube_control", "browser_control"},
            "system": {
                "get_system_stats", "battery", "set_volume", "set_brightness", "lock_screen",
                "open_settings_page", "computer_settings",
            },
            "computer_control": {
                "type_text", "press_keys", "click", "scroll", "clipboard_read", "clipboard_write",
                "focus_window", "minimize_window",
            },
            "code": {"run_command", "edit_file", "run_python", "dev_agent", "antigravity_control", "antigravity_prompt"},
            "protocol": {"vajra_protocol"},
            "vision_mode": {"open_vision_mode"},
            "missions": {"start_mission"},
        }
        selected_names = {
            tool_name
            for group_name, phrases in groups.items()
            if any(phrase in text for phrase in phrases)
            for tool_name in group_tools[group_name]
        }

        # Deterministic fallback strategy: if the request uses an explicit action
        # verb without matching a narrow category, expose a safe core action set
        # instead of returning [] (pure Q&A / explanations still return []).
        if not selected_names:
            import re as _re

            action_verb_pattern = _re.compile(
                r"\b(?:open|launch|start|check|find|show|create|make|send|run|set|list|search|read|write|play|close|focus|minimize|lock)\b"
            )
            if action_verb_pattern.search(text):
                selected_names = {
                    "open_app",
                    "search_web",
                    "get_system_stats",
                    "list_directory",
                    "list_windows",
                    "save_note",
                    "search_notes",
                }

        return [tool for tool in self.tools if tool.__name__ in selected_names]
