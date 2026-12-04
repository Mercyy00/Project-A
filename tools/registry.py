"""

Jarvis Tool Registry.



Registers all available system tools and provides safe execution dispatching.

Supports dynamic auto-loading of plugin modules from other team members.

"""



import importlib
import logging
import pkgutil
import threading
from typing import Any, Callable, Dict, List, Optional

from tools.base import BaseTool, ToolResult

from tools.system_tools import (

    GetSystemStatsTool,

    OpenAppTool,

    OpenFileTool,

    ListDirectoryTool,

    OpenWebsiteTool,

    SearchWebTool,
    OpenSettingsPageTool,

    ClipboardReadTool,

    ClipboardWriteTool,

    SetVolumeTool,

    SetBrightnessTool,

    LockScreenTool,

    BatteryTool,

    CheckAppStatusTool,

    CloseAppTool,

)

from tools.window_tools import (

    ListWindowsTool,

    FocusWindowTool,

    MinimizeWindowTool,

)

from tools.file_tools import ReadFileTool, WriteFileTool

from tools.control_tools import (

    TypeTextTool,

    PressKeysTool,

    ClickTool,

    ScrollTool,

)

from tools.browser_tools import BrowserControlTool
from tools.screen_tools import CaptureScreenTool, DescribeScreenTool
from tools.desktop_tools import OrganizeDesktopTool, SetWallpaperTool, ComputerSettingsTool
from tools.dev_tools import DevAgentTool
from tools.weather_tool import WeatherReportTool
from tools.whatsapp_tool import WhatsAppTool
from tools.youtube_tool import YouTubeControlTool
from tools.youtube_music_tool import YouTubeMusicTool
from tools.file_manager_tool import FileManagerTool
from tools.skill_tool import SkillLearnerTool
from tools.antigravity_tools import AntigravityPromptTool, AntigravityControlTool
from tools.semantic_memory_tool import SemanticMemoryTool
from tools.guardian_tool import HardwareWatchdogTool
from vision.loop import GuiAgentTool
from tools.web_tools import WebResearchReportTool, WebScrapeTool
from tools.google_workspace_tool import GoogleCalendarTool, GmailTool
from tools.code_tools import (

    RunCommandTool,

    EditFileTool,

    RunPythonTool,

)



logger = logging.getLogger(__name__)





class ToolRegistry(dict):

    """Dictionary holding registered tools with case-insensitive, alias, and class-name lookup."""

    _ALIASES: Dict[str, str] = {
        "coding_agent": "dev_agent",
        "antigravity": "antigravity_control",
        "whatsapp": "whatsapp_control",
        "youtube": "youtube_control",
        "youtube_music": "youtube_music_control",
        "file_manager": "file_manager_control",
        "learn_skill": "skill_learner",
        "guardian": "hardware_watchdog",
        "look_decide_act": "gui_agent",
        "research_and_report": "web_research_report",
        "calendar": "google_calendar",
        "gmail": "gmail_tool",
        "is_app_open": "check_app_status",
        "app_status": "check_app_status",
    }

    def __getitem__(self, key: str) -> BaseTool:

        if super().__contains__(key):

            return super().__getitem__(key)

        norm_key = key.lower()

        if super().__contains__(norm_key):

            return super().__getitem__(norm_key)

        canonical = self._ALIASES.get(norm_key)
        if canonical and super().__contains__(canonical):
            return super().__getitem__(canonical)

        for k, v in self.items():

            if k.lower() == norm_key or v.__class__.__name__.lower() == norm_key:

                return v

        return super().__getitem__(key)

    def get(self, key: str, default: Any = None) -> Any:

        """Retrieves a tool by name or class name with a default fallback."""

        try:

            return self[key]

        except KeyError:

            return default

    def __contains__(self, key: object) -> bool:

        if not isinstance(key, str):

            return False

        if super().__contains__(key):

            return True

        norm_key = key.lower()

        if super().__contains__(norm_key):

            return True

        canonical = self._ALIASES.get(norm_key)
        if canonical and super().__contains__(canonical):
            return True

        for k, v in self.items():

            if k.lower() == norm_key or v.__class__.__name__.lower() == norm_key:

                return True

        return False





# Register primary tool instances by their canonical names

TOOL_REGISTRY: Dict[str, BaseTool] = ToolRegistry({

    "get_system_stats": GetSystemStatsTool(),

    "open_app": OpenAppTool(),

    "open_file": OpenFileTool(),

    "list_directory": ListDirectoryTool(),

    "open_website": OpenWebsiteTool(),

    "search_web": SearchWebTool(),

    "read_file": ReadFileTool(),

    "write_file": WriteFileTool(),

    "type_text": TypeTextTool(),

    "press_keys": PressKeysTool(),

    "click": ClickTool(),

    "scroll": ScrollTool(),

    "run_command": RunCommandTool(),

    "edit_file": EditFileTool(),

    "run_python": RunPythonTool(),

    "list_windows": ListWindowsTool(),

    "focus_window": FocusWindowTool(),

    "minimize_window": MinimizeWindowTool(),

    "clipboard_read": ClipboardReadTool(),

    "clipboard_write": ClipboardWriteTool(),

    "set_volume": SetVolumeTool(),

    "set_brightness": SetBrightnessTool(),

    "lock_screen": LockScreenTool(),

    "battery": BatteryTool(),
    "check_app_status": CheckAppStatusTool(),
    "close_app": CloseAppTool(),
    "open_settings_page": OpenSettingsPageTool(),
    "browser_control": BrowserControlTool(),
    "capture_screen": CaptureScreenTool(),
    "describe_screen": DescribeScreenTool(),
    "organize_desktop": OrganizeDesktopTool(),
    "set_wallpaper": SetWallpaperTool(),
    "computer_settings": ComputerSettingsTool(),
    "dev_agent": DevAgentTool(),
    "weather_report": WeatherReportTool(),
    "antigravity_control": AntigravityControlTool(),
    "antigravity_prompt": AntigravityPromptTool(),
    "whatsapp_control": WhatsAppTool(),
    "youtube_control": YouTubeControlTool(),
    "youtube_music_control": YouTubeMusicTool(),
    "file_manager_control": FileManagerTool(),
    "skill_learner": SkillLearnerTool(),
    "semantic_memory": SemanticMemoryTool(),
    "hardware_watchdog": HardwareWatchdogTool(),
    "gui_agent": GuiAgentTool(),
    "web_research_report": WebResearchReportTool(),
    "scrape_webpage": WebScrapeTool(),
    "google_calendar": GoogleCalendarTool(),
    "gmail_tool": GmailTool(),
})



# Registry aliases

REGISTRY: Dict[str, BaseTool] = TOOL_REGISTRY

registry: Dict[str, BaseTool] = TOOL_REGISTRY

TOOLS: Dict[str, BaseTool] = TOOL_REGISTRY

tools: Dict[str, BaseTool] = TOOL_REGISTRY





PLUGIN_DISCOVERY_ERRORS: List[Dict[str, str]] = []


def validate_tool(tool: Any) -> BaseTool:
    """Validate that a plugin tool conforms to the BaseTool interface contract.

    Args:
        tool: Candidate tool object to validate.

    Returns:
        The validated BaseTool instance.

    Raises:
        TypeError: If tool is not a BaseTool instance.
        ValueError: If tool.name, run(), or get_schema() is invalid.
    """
    if not isinstance(tool, BaseTool):
        raise TypeError(f"Expected BaseTool instance, got {type(tool).__name__}")

    if not getattr(tool, "name", None) or not isinstance(tool.name, str) or not tool.name.strip():
        raise ValueError("Tool name must be a non-empty string.")

    if not callable(getattr(tool, "run", None)):
        raise ValueError(f"Tool '{tool.name}' must define a callable run() method.")

    schema = tool.get_schema()
    if not isinstance(schema, dict) or not schema.get("name"):
        raise ValueError(f"Tool '{tool.name}' must return a valid schema dict from get_schema().")

    if not getattr(tool, "description", None) or not isinstance(tool.description, str) or not tool.description.strip():
        logger.warning("Tool '%s' has an empty description; LLM tool selection may degrade.", tool.name)

    return tool


def register_tool(tool: BaseTool) -> None:
    """Registers a validated BaseTool instance in the registry by name.

    Args:
        tool: An instance of BaseTool to register.

    Raises:
        TypeError: If tool is not an instance of BaseTool.
        ValueError: If tool.name or contract methods are invalid.
    """
    validated = validate_tool(tool)
    TOOL_REGISTRY[validated.name] = validated





def get_registered_tools() -> List[BaseTool]:

    """Returns a list of all unique registered tool instances.



    Returns:

        List[BaseTool]: Registered tool instances.

    """

    seen: set[int] = set()

    registered: List[BaseTool] = []

    for tool in TOOL_REGISTRY.values():

        if isinstance(tool, BaseTool) and id(tool) not in seen:

            seen.add(id(tool))

            registered.append(tool)

    return registered





def get_tools_schema() -> List[Dict[str, Any]]:
    """Returns JSON schemas for all registered tools for LLM tool calling.

    Returns:
        List[Dict[str, Any]]: List of schema definitions.
    """
    schemas: List[Dict[str, Any]] = []
    for tool in get_registered_tools():
        s = tool.get_schema()
        if isinstance(s, dict) and "function" in s and isinstance(s["function"], dict) and "name" not in s:
            s = s["function"]
        schemas.append(s)
    return schemas





_TOOL_PROGRESS_LISTENER: Optional[Callable[[str, Dict[str, Any], bool], None]] = None
_TOOL_PROGRESS_LOCK = threading.Lock()


def set_tool_progress_listener(
    callback: Optional[Callable[[str, Dict[str, Any], bool], None]],
) -> None:
    """Register or clear a real-time callback notified before/after tool execution."""
    global _TOOL_PROGRESS_LISTENER
    with _TOOL_PROGRESS_LOCK:
        _TOOL_PROGRESS_LISTENER = callback


def describe_tool_action(
    name: str,
    args: Optional[Dict[str, Any]] = None,
    completed: bool = False,
) -> str:
    """Return a clear, specific human-readable description of what a tool is doing."""
    tool = (name or "").strip().lower()
    a = args if isinstance(args, dict) else {}

    def _verb(doing: str, done: str) -> str:
        return done if completed else f"{doing}..."

    if tool == "open_app":
        app = str(a.get("app_name") or "application").strip()
        return _verb(f"Opening {app}", f"Opened {app}")
    if tool == "check_app_status":
        app = str(a.get("app_name") or "app").strip()
        return _verb(f"Checking if {app} is open", f"Checked {app} status")
    if tool == "close_app":
        app = str(a.get("app_name") or "application").strip()
        return _verb(f"Closing {app}", f"Closed {app}")
    if tool == "browser_control":
        act = str(a.get("action") or "open").lower().strip()
        url = str(a.get("url") or "").strip()
        q = str(a.get("query") or "").strip()
        act_map = {
            "close_tab": ("Closing active browser tab", "Closed active browser tab"),
            "close_all_tabs": ("Closing all browser tabs", "Closed all browser tabs"),
            "close_browser": ("Closing browser window", "Closed browser window"),
            "list_tabs": ("Checking open browser tabs", "Checked open browser tabs"),
            "list_closed_tabs": ("Checking closed browser tabs", "Checked closed browser tabs"),
            "new_tab": (f"Opening new tab{f' ({url[:26]})' if url else ''}", "Opened new browser tab"),
            "reopen_tab": ("Reopening last closed tab", "Reopened closed tab"),
            "next_tab": ("Switching to next tab", "Switched to next tab"),
            "prev_tab": ("Switching to previous tab", "Switched to previous tab"),
            "search": (f"Searching web for '{q[:24]}'", f"Searched web for '{q[:24]}'"),
            "navigate": (f"Navigating to {url[:28] or 'page'}", "Navigated browser"),
            "scroll_down": ("Scrolling page down", "Scrolled down"),
            "scroll_up": ("Scrolling page up", "Scrolled up"),
            "reload": ("Reloading active tab", "Reloaded tab"),
        }
        if act in act_map:
            return _verb(*act_map[act])
        return _verb(f"Controlling browser ({act.replace('_', ' ')})", f"Browser {act.replace('_', ' ')}")
    if tool in ("create_document", "create_pdf", "create_docx", "create_pptx", "create_website"):
        topic = str(a.get("topic") or a.get("title") or "document").strip()[:32]
        kind = str(a.get("kind") or tool.replace("create_", "")).upper()
        if kind == "DOCUMENT":
            kind = "Document"
        return _verb(f"Creating {kind}: {topic}", f"Created {kind}: {topic}")
    if tool in ("research_and_report", "web_research_report"):
        topic = str(a.get("topic") or "topic").strip()[:32]
        return _verb(f"Researching '{topic}' & building report", f"Compiled report on '{topic}'")
    if tool == "analyze_camera":
        return _verb("Analyzing webcam frame", "Analyzed webcam frame")
    if tool in ("describe_screen", "capture_screen", "take_screenshot"):
        return _verb("Capturing & reading screen", "Inspected screen")
    if tool == "explain_code_on_screen":
        return _verb("Reviewing visible code", "Reviewed code on screen")
    if tool in ("youtube_control", "youtube_music_control"):
        act = str(a.get("action") or "playback").replace("_", " ")
        q = str(a.get("query") or "").strip()
        return _verb(f"YouTube: {q[:24] or act}", f"YouTube: {q[:24] or act}")
    if tool in ("whatsapp_control", "send_telegram", "compose_and_send_message"):
        contact = str(a.get("contact") or a.get("recipient") or "").strip()
        if tool == "compose_and_send_message":
            sending = a.get("send", True)
            return _verb(
                f"Writing human message{f' for {contact}' if contact else ''}",
                f"{'Sent' if sending else 'Drafted'} message{f' to {contact}' if contact else ''}",
            )
        return _verb(f"Messaging {contact}" if contact else "Sending message", f"Messaged {contact}" if contact else "Sent message")
    if tool in ("google_calendar", "gmail_tool"):
        act = str(a.get("action") or "").replace("_", " ")
        label = "Calendar" if "calendar" in tool else "Gmail"
        return _verb(f"Checking {label} ({act or 'inbox'})", f"Updated {label}")
    if tool in ("save_note", "search_notes", "semantic_memory"):
        t = str(a.get("title") or a.get("query") or "").strip()[:24]
        return _verb(f"Updating memory{f' ({t})' if t else ''}", "Memory updated")
    if tool in ("get_system_stats", "battery"):
        return _verb("Reading CPU, RAM & battery", "Checked system stats")
    if tool in ("list_windows", "focus_window", "minimize_window"):
        w = str(a.get("title") or "").strip()[:24]
        return _verb(f"Managing window{f' ({w})' if w else 's'}", f"Window updated{f' ({w})' if w else ''}")
    if tool in ("set_volume", "set_brightness"):
        return _verb(f"Adjusting {tool.replace('set_', '')}", f"Adjusted {tool.replace('set_', '')}")
    if tool == "search_web":
        q = str(a.get("query") or "").strip()[:28]
        return _verb(f"Searching web for '{q}'", f"Searched '{q}'")
    if tool == "vajra_protocol":
        act = str(a.get("action") or "start").strip().lower()
        if act == "exit":
            return _verb("Closing VAJRA Presentation Protocol", "Exited VAJRA Protocol")
        return _verb("Activating VAJRA Presentation Protocol", "Activated VAJRA Presentation Protocol")

    pretty = tool.replace("_", " ").strip().title() or "Task"
    return f"{pretty} completed" if completed else f"Running {pretty}..."


def execute_tool(
    name: str,
    args: Optional[Dict[str, Any]] = None,
    idempotency_key: Optional[str] = None,
    timeout_seconds: Optional[float] = None,
    cancel_event: Optional[threading.Event] = None,
) -> ToolResult:
    """Executes a registered tool safely under timeout and idempotency policies."""
    from core.execution_guard import default_idempotency_store, default_timeout_policy

    execution_id = default_idempotency_store.new_execution_id()

    try:
        if not name or not isinstance(name, str):
            return ToolResult(
                success=False,
                data=None,
                message="Tool name must be a non-empty string.",
                error_code="INVALID_TOOL_NAME",
                execution_id=execution_id,
            )

        tool = TOOL_REGISTRY.get(name)
        if not tool:
            available_tools = ", ".join(sorted(k for k in TOOL_REGISTRY.keys()))
            return ToolResult(
                success=False,
                data=None,
                message=f"Unknown tool '{name}'. Available tools: {available_tools}.",
                error_code="UNKNOWN_TOOL",
                execution_id=execution_id,
            )

        raw_args = args if args is not None else {}
        if not isinstance(raw_args, dict):
            return ToolResult(
                success=False,
                data=None,
                message=f"Arguments for tool '{name}' must be provided as a dictionary.",
                error_code="INVALID_ARGUMENTS",
                execution_id=execution_id,
            )

        call_args = dict(raw_args)
        explicit_idem = idempotency_key or call_args.pop("idempotency_key", None)
        full_idem_key: Optional[str] = None
        if explicit_idem:
            full_idem_key = default_idempotency_store.build_key(name, call_args, str(explicit_idem))
            cached = default_idempotency_store.get_completed(full_idem_key)
            if cached is not None:
                return cached

        default_idempotency_store.record_start(execution_id, name, full_idem_key)

        with _TOOL_PROGRESS_LOCK:
            listener = _TOOL_PROGRESS_LISTENER
        if listener is not None:
            try:
                listener(name, call_args, False)
            except Exception:
                pass

        res = default_timeout_policy.run_with_timeout(
            tool_name=name,
            fn=tool.run,
            call_args=call_args,
            execution_id=execution_id,
            timeout_seconds=timeout_seconds,
            cancel_event=cancel_event,
        )
        default_idempotency_store.record_result(execution_id, res)

        with _TOOL_PROGRESS_LOCK:
            listener_after = _TOOL_PROGRESS_LISTENER
        if listener_after is not None:
            try:
                listener_after(name, call_args, True)
            except Exception:
                pass

        return res

    except TypeError as te:
        from core.observability import actionable_error_result

        err_res = actionable_error_result(
            logger,
            error_code="INVALID_ARGUMENTS",
            user_message=f"Invalid arguments for tool '{name}': {str(te)}",
            execution_id=execution_id,
            retryable=False,
            exc=te,
            tool_name=name,
        )
        default_idempotency_store.record_result(execution_id, err_res)
        return err_res

    except Exception as e:
        from core.observability import actionable_error_result

        err_res = actionable_error_result(
            logger,
            error_code="EXECUTION_ERROR",
            user_message=f"Unexpected error executing tool '{name}': {str(e)}",
            execution_id=execution_id,
            retryable=True,
            exc=e,
            tool_name=name,
        )
        default_idempotency_store.record_result(execution_id, err_res)
        return err_res





# Alias execute to execute_tool for ARCHITECTURE.md contract compatibility

execute = execute_tool





def discover_plugin_modules(packages: Optional[List[str]] = None) -> List[str]:
    """Discover candidate plugin modules across known assistant packages.

    Args:
        packages: Optional list of top-level package names to scan.

    Returns:
        Ordered list of discovered module import paths.
    """
    target_packages = packages or ["vision", "creator", "messaging", "memory"]
    discovered: List[str] = []
    for pkg_name in target_packages:
        try:
            pkg = importlib.import_module(pkg_name)
        except ModuleNotFoundError:
            continue
        except Exception as exc:
            logger.warning("Skipping package '%s' during plugin discovery: %s", pkg_name, exc)
            continue

        pkg_paths = getattr(pkg, "__path__", None)
        if not pkg_paths:
            continue
        for _, mod_name, is_pkg in pkgutil.iter_modules(pkg_paths, prefix=f"{pkg_name}."):
            if not is_pkg and not mod_name.rsplit(".", 1)[-1].startswith("test_"):
                discovered.append(mod_name)
    return discovered


def auto_load_module_tools() -> None:
    """Discover and register validated TOOLS plugins from core and feature packages.

    Combines explicit canonical plugin modules with pkgutil-discovered modules
    in `vision`, `creator`, `messaging`, and `memory`. Every discovered tool is
    validated via `validate_tool()`. Invalid entries are logged and recorded in
    `PLUGIN_DISCOVERY_ERRORS` rather than failing silently.
    """
    PLUGIN_DISCOVERY_ERRORS.clear()
    explicit_modules: List[str] = [
        "vision.tools",
        "creator.tools",
        "messaging.tools",
        "memory.tools",
        "tools.protocol_tool",
        "tools.mission_tool",
    ]
    modules_to_load: List[str] = list(dict.fromkeys(explicit_modules + discover_plugin_modules()))

    for module_name in modules_to_load:
        try:
            mod = importlib.import_module(module_name)
            for attr_name in ("TOOLS", "CAMERA_TOOLS"):
                tools_list = getattr(mod, attr_name, None)
                if not tools_list:
                    continue
                if not isinstance(tools_list, (list, tuple)):
                    msg = f"{module_name}.{attr_name} must be a list or tuple, got {type(tools_list).__name__}"
                    logger.warning(msg)
                    PLUGIN_DISCOVERY_ERRORS.append({"module": module_name, "error": msg})
                    continue
                for tool in tools_list:
                    try:
                        register_tool(tool)
                    except (TypeError, ValueError) as val_err:
                        msg = f"Invalid plugin tool in {module_name}.{attr_name}: {val_err}"
                        logger.warning(msg)
                        PLUGIN_DISCOVERY_ERRORS.append({"module": module_name, "error": msg})
        except ModuleNotFoundError:
            continue
        except Exception as e:
            logger.exception("Error loading tools from module '%s': %s", module_name, e)
            PLUGIN_DISCOVERY_ERRORS.append({"module": module_name, "error": str(e)})
            continue





# Auto-load registered tools from external modules at import time
auto_load_module_tools()

# Preserve tools.screen_tools.DescribeScreenTool (uses prompt=...) over vision.tools.DescribeScreenTool (uses question=...)
register_tool(DescribeScreenTool())

