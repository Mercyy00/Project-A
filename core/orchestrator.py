"""Application-layer conversation orchestrator for Project JARVIS (VAJRA).

Coordinates turn serialization, cancellation, confirmation token resolution,
fast local shortcuts, and LLM streaming via injected domain/infrastructure ports.
"""

from __future__ import annotations

import ast
import datetime
import json
import logging
import operator
from pathlib import Path
import re
import threading
import urllib.parse
from typing import Any, Dict, Generator, List, Optional

from core.execution_lifecycle import ExecutionState, ExecutionTracker
from core.interfaces import (
    ConfirmationPolicyPort,
    ContextManagerPort,
    LLMClientPort,
    ToolExecutorPort,
)
from core.task_planner import ExecutionPlan, TaskPlanner
from core.verifier import TaskVerifier, VerificationResult

logger = logging.getLogger(__name__)


class BrainOrchestrator:
    """Application-layer orchestrator coordinating context, tools, confirmations, and LLM."""

    def __init__(
        self,
        llm_client: LLMClientPort,
        context_manager: ContextManagerPort,
        tool_executor: ToolExecutorPort,
        confirmation_manager: ConfirmationPolicyPort,
    ) -> None:
        """Initialize BrainOrchestrator with injected layer ports."""
        self.llm_client = llm_client
        self.context_manager = context_manager
        self.tool_executor = tool_executor
        self.confirmation_manager = confirmation_manager
        self.task_planner = TaskPlanner()
        self.task_verifier = TaskVerifier()
        self.last_tracker: Optional[ExecutionTracker] = None
        self.last_plan: Optional[ExecutionPlan] = None
        self.last_verification: Optional[VerificationResult] = None
        self._conversation_lock = threading.RLock()
        self._cancel_event: Optional[Any] = None

    def interrupt(self) -> None:
        """Immediately abort active generation or streaming loops."""
        if self._cancel_event is not None:
            try:
                self._cancel_event.set()
            except Exception:
                pass

    def abort(self) -> None:
        """Alias for interrupt()."""
        self.interrupt()

    @property
    def is_interrupted(self) -> bool:
        """Return True if the current turn cancellation event is set."""
        return bool(self._cancel_event is not None and self._cancel_event.is_set())

    def _execute_compound_local_request(self, text: str) -> Optional[str]:
        """Execute clearly phrased desktop/search/math sub-actions without an LLM.

        This narrow parser is a resilience path for common compound requests; it
        only recognizes explicit searches, known local apps/folders, time, and
        arithmetic. Unsupported or ambiguous requests remain with the reasoning model.
        """
        normalized = text.casefold()
        browser_compound = (
            "search" in normalized
            and bool(re.search(r"\b(?:chrome|google chrome)\b", normalized))
            and bool(re.search(r"\band\s+(?:open|launch|start|another|new|search)\b", normalized))
            and not bool(re.search(
                r"\b(?:downloads?|calculator|what time|current time|what date|today|\d+\s*[+*/-])\b",
                normalized,
            ))
        )
        if browser_compound:
            parts = re.split(
                r"\s+(?:and\s+(?:then|also)\s+|then\s+|also\s+|and\s+"
                r"(?=(?:open|launch|start|another|new|search|google|find|look\s+up)\b))",
                text,
                flags=re.IGNORECASE,
            )
            requested_browser = "chrome"
            actions: List[tuple[str, Dict[str, Any]]] = []
            last_search_query = ""
            for index, part in enumerate(parts):
                segment = part.strip(" ,.;")
                if re.fullmatch(r"(?:open|launch|start)\s+(?:google\s+)?chrome(?:\s+for\s+me)?", segment, re.I):
                    continue
                if re.search(r"\b(?:open\s+)?another\s+tab\b|\bnew\s+tab\b", segment, re.I):
                    next_is_search = any(
                        re.match(r"\s*(?:search|google|find|look\s+up)\b", following, re.I)
                        for following in parts[index + 1:]
                    )
                    if not next_is_search:
                        actions.append(("browser_control", {"action": "new_tab", "browser": requested_browser}))
                    continue

                search_match = re.search(r"\bsearch\s+(?:(?:about|for)\s+)?(.+)$", segment, re.I)
                if not search_match:
                    continue
                query = search_match.group(1).strip(" .?!'\"“”")
                is_youtube_search = bool(re.search(r"\bon\s+youtube\b", query, re.I))
                query = re.sub(r"\s+on\s+youtube\s*$", "", query, flags=re.I).strip()
                if re.fullmatch(r"(?:it|that|this)(?:\s+up)?", query, re.I):
                    query = last_search_query
                if not query:
                    continue
                last_search_query = query

                if is_youtube_search:
                    youtube_url = "https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": query})
                    actions.append(("browser_control", {
                        "action": "open",
                        "url": youtube_url,
                        "browser": requested_browser,
                    }))
                else:
                    actions.append(("browser_control", {
                        "action": "search",
                        "query": query,
                        "browser": requested_browser,
                    }))

            if actions:
                outcomes: List[str] = []
                all_tools_succeeded = True
                for tool_name, args in actions:
                    result = self.tool_executor.execute_registered_tool(tool_name, args)
                    self.tool_executor.last_tool_steps.append(f"{tool_name}({args})")
                    if getattr(result, "success", False):
                        outcomes.append(str(getattr(result, "message", "Action completed.")))
                    else:
                        all_tools_succeeded = False
                        outcomes.append(f"Could not complete {tool_name}: {getattr(result, 'message', 'unknown error')}.")
                prefix = "Completed the requested steps: " if all_tools_succeeded else "Some requested steps failed: "
                response = prefix + " ".join(outcomes)
                self.context_manager.history.extend([
                    {"role": "user", "content": text},
                    {"role": "model", "content": response},
                ])
                self.context_manager.compact_history()
                return response

        if not re.search(r"\b(?:and then|and also|then|also)\b", text, re.IGNORECASE):
            return None

        search_pattern = re.compile(
            r"\bsearch\s+(?:(?:about|for)\s+)?(.+?)"
            r"(?=\s+(?:and\s+then|then|and\s+also|also)\s+|[,;]|$)",
            re.IGNORECASE,
        )
        searches = [match.group(1).strip(" .?!'“”") for match in search_pattern.finditer(text)]
        actions: List[tuple[str, Dict[str, Any]]] = []
        browser_match = re.search(r"\b(?:on|in|open)\s+(chrome|google chrome|edge|firefox|brave)\b", text, re.IGNORECASE)
        requested_browser = browser_match.group(1).lower().replace("google ", "") if browser_match else None
        for query in searches:
            if query:
                args: Dict[str, Any] = {"action": "search", "query": query}
                if requested_browser:
                    args["browser"] = requested_browser
                actions.append(("browser_control", args))

        normalized = text.lower()
        if re.search(r"\b(?:downloads? folder|my downloads|open downloads)\b", normalized):
            actions.append(("open_file", {"file_path": "Downloads"}))
        if re.search(r"\b(?:open )?(?:the )?calculator\b", normalized):
            actions.append(("open_app", {"app_name": "calculator"}))

        has_time = bool(re.search(r"\b(?:what(?:'s| is) the time|what time|tell me the time)\b", normalized))
        if has_time:
            now = datetime.datetime.now().astimezone()
            actions.append(("__time__", {"value": now.strftime("%I:%M %p").lstrip("0")}))

        expression_match = re.search(
            r"\bwhat(?:'s| is)\s+((?:\d+(?:\.\d+)?\s*(?:\+|-|\*|/|plus|minus|times|into|multiplied\s+by|divided\s+by)\s*)+\d+(?:\.\d+)?)",
            text,
            re.IGNORECASE,
        )
        if expression_match:
            expression = expression_match.group(1)
            for word, symbol in (("plus", "+"), ("minus", "-"), ("times", "*"),
                                 ("into", "*"), ("multiplied by", "*"), ("divided by", "/")):
                expression = re.sub(rf"\b{word}\b", symbol, expression, flags=re.IGNORECASE)
            try:
                result = self._evaluate_arithmetic(expression)
                actions.append(("__math__", {"expression": expression, "value": result}))
            except (ValueError, ZeroDivisionError):
                pass

        if len(actions) < 2:
            return None

        outcomes: List[str] = []
        all_tools_succeeded = True
        for tool_name, args in actions:
            if self.is_interrupted:
                break
            if tool_name == "__time__":
                outcomes.append(f"It is {args['value']}.")
                continue
            if tool_name == "__math__":
                value = args["value"]
                shown = int(value) if isinstance(value, float) and value.is_integer() else value
                outcomes.append(f"{args['expression']} = {shown}.")
                continue
            result = self.tool_executor.execute_registered_tool(tool_name, args)
            self.tool_executor.last_tool_steps.append(f"{tool_name}({args})")
            if getattr(result, "success", False):
                outcomes.append(str(getattr(result, "message", "Action completed.")))
            else:
                all_tools_succeeded = False
                outcomes.append(f"Could not complete {tool_name}: {getattr(result, 'message', 'unknown error')}.")

        if not outcomes:
            return None
        prefix = "Completed the requested steps: " if all_tools_succeeded else "Some requested steps failed: "
        response = prefix + " ".join(outcomes)
        self.context_manager.history.extend([
            {"role": "user", "content": text},
            {"role": "model", "content": response},
        ])
        self.context_manager.compact_history()
        return response

    def _execute_local_document_request(self, text: str) -> Optional[str]:
        """Use the document generator with AI planning and dynamic theme selection for explicit create-file requests."""
        match = re.search(
            r"\b(?:create|make|generate|build)\s+(?:me\s+)?(?:a\s+)?"
            r"(?:(?:\d{1,3}\s*-?\s*pages?|polished|professional|detailed|beautiful|formatted|comprehensive|simple|quick|styled|stylish|aesthetic|sleek|obsidian|gold|jarvis|luxury|editorial|futuristic|cyberpunk|minimalist|vibrant|academic|modern|dark|big|large|long|in-?depth)\s+)*"
            r"(pdf|pptx|powerpoint(?:\s+presentation)?|presentation|docx|word(?:\s+document)?|website|web|webpage|html(?:\s+page)?)"
            r"(?:\s+(?:report|document|book|monograph|file|presentation|deck|site))?"
            r"\s+(?:for\s+me\s+)?(?:about|on|for)\s+(.+?)\s*[.!?]*$",
            text,
            re.IGNORECASE,
        )
        if not match:
            return None

        requested_format = match.group(1).lower()
        topic = match.group(2).strip()
        if not topic:
            return None

        if requested_format == "pdf":
            kind = "pdf"
        elif requested_format.startswith("word") or requested_format == "docx":
            kind = "docx"
        elif requested_format in ("web", "website", "webpage", "html") or "web" in requested_format or "html" in requested_format:
            kind = "web"
        else:
            kind = "pptx"

        # Extract target pages or depth from user prompt (supports 1 to 250 pages)
        page_match = re.search(r"\b(\d{1,3})\s*-?\s*pages?\b", text, re.I)
        pages = min(250, max(1, int(page_match.group(1)))) if page_match else None

        depth = (
            "detailed"
            if re.search(r"\b(?:detailed|comprehensive|in-?depth|thorough|long|deep|book|monograph|textbook|exhaustive)\b", text, re.I)
            or (pages is not None and pages >= 6)
            else ("brief" if re.search(r"\b(?:brief|quick|short|summary)\b", text, re.I) else "standard")
        )

        from creator.outline import select_theme_for_topic
        theme_override_match = re.search(
            r"\b(?:in|with)\s+(?:a\s+)?([a-z0-9_-]+(?:\s+[a-z0-9_-]+)?)\s+(?:theme|style)\b",
            text,
            re.I,
        )
        has_style_cue = bool(
            theme_override_match
            or re.search(
                r"\b(?:stylish|styled|aesthetic|sleek|obsidian|gold|vajra|jarvis|luxury|editorial|futuristic|cyberpunk|minimalist|vibrant|colourful|colorful|academic|modern warfare|mw style|sci.?fi|dark)\b",
                text,
                re.I,
            )
        )
        if theme_override_match:
            candidate = theme_override_match.group(1).strip()
            theme = select_theme_for_topic(candidate, user_override=candidate)
        elif re.search(r"\b(?:dark|modern warfare|mw style|cyberpunk|warfare)\b", topic, re.I):
            theme = "dark_pro"
        elif has_style_cue:
            theme = select_theme_for_topic(text)
        else:
            theme = "clean_light"

        topic = re.sub(
            r"\s+(?:in|with)\s+(?:a\s+)?(?:dark|mw|modern warfare|sci.?fi|futuristic|[a-z0-9_-]+(?:\s+[a-z0-9_-]+)?)\s+(?:theme|style)\s*$",
            "",
            topic,
            flags=re.I,
        ).strip()

        reference_material: List[Dict[str, str]] = []
        wants_current_facts = bool(re.search(r"\b(?:latest|current|recent|newest|today)\b", topic, re.I))
        if wants_current_facts:
            try:
                from ddgs import DDGS

                with DDGS() as ddgs:
                    search_results = ddgs.text(topic[:240], max_results=5)
                    for item in search_results:
                        if len(reference_material) >= 5:
                            break
                        if not isinstance(item, dict):
                            continue
                        reference_material.append({
                            "title": str(item.get("title", ""))[:240],
                            "body": str(item.get("body", ""))[:900],
                            "href": str(item.get("href", ""))[:500],
                        })
            except Exception as search_exc:
                logger.warning("Could not retrieve current document sources: %s", search_exc)

        try:
            args: Dict[str, Any] = {
                "topic": topic,
                "kind": kind,
                "theme": theme,
                "auto_open": True,
            }
            if depth != "standard":
                args["depth"] = depth
            if pages:
                args["pages"] = pages
            if reference_material:
                args["reference_material"] = json.dumps(reference_material, ensure_ascii=False)
            result = self.tool_executor.execute_registered_tool(
                "create_document",
                args,
            )
            self.tool_executor.last_tool_steps.append(f"create_document(topic={topic!r}, kind={kind!r}, theme={theme!r}, depth={depth!r})")
            message = str(getattr(result, "message", ""))
            if not getattr(result, "success", False):
                response = f"I couldn't create the {kind.upper()} document: {message or 'the document tool failed.'}"
            else:
                path = getattr(result, "data", None) or {}
                file_path = path.get("file_path") if isinstance(path, dict) else None
                response = f"Created the {kind.upper()} document using the '{theme}' theme ({depth} depth)."
                if file_path:
                    response += f" Saved at {file_path}."
                if reference_material:
                    response += f" It includes {len(reference_material)} live search sources."
                elif wants_current_facts:
                    response += " I could not retrieve live sources, so verify current details before relying on it."
        except Exception as exc:
            response = f"I couldn't create the {kind.upper()} document: {exc}"

        self.context_manager.history.extend([
            {"role": "user", "content": text},
            {"role": "model", "content": response},
        ])
        self.context_manager.compact_history()
        return response

    @staticmethod
    def _evaluate_arithmetic(expression: str) -> float:
        """Evaluate a basic arithmetic expression without executing arbitrary code."""
        binary_ops: Dict[type, Callable[[Any, Any], Any]] = {
            ast.Add: operator.add,
            ast.Sub: operator.sub,
            ast.Mult: operator.mul,
            ast.Div: operator.truediv,
        }

        def visit(node: ast.AST) -> float:
            if isinstance(node, ast.Expression):
                return visit(node.body)
            if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
                return float(node.value)
            if isinstance(node, ast.BinOp) and type(node.op) in binary_ops:
                return float(binary_ops[type(node.op)](visit(node.left), visit(node.right)))
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
                value = visit(node.operand)
                return value if isinstance(node.op, ast.UAdd) else -value
            raise ValueError("Only basic arithmetic is supported.")

        return visit(ast.parse(expression, mode="eval"))

    def chat_stream(
        self,
        user_message: str,
        mode: str = "normal",
        cancel_event: Optional[Any] = None,
        attachments: Optional[List[str]] = None,
    ) -> Generator[str, None, None]:
        """Serialize shared chat-session access and stream one turn at a time."""
        if isinstance(cancel_event, list) and attachments is None:
            attachments = cancel_event
            cancel_event = None

        with self._conversation_lock:
            yield from self._chat_stream_unlocked(
                user_message, mode=mode, cancel_event=cancel_event, attachments=attachments
            )

    def _chat_stream_unlocked(
        self,
        user_message: str,
        mode: str = "normal",
        cancel_event: Optional[Any] = None,
        attachments: Optional[List[str]] = None,
    ) -> Generator[str, None, None]:
        """Process a user message and stream assistant response chunks."""
        if cancel_event is not None:
            self._cancel_event = cancel_event
        else:
            self._cancel_event = threading.Event()

        if self.is_interrupted:
            return

        cleaned_input: str = user_message.strip() if user_message else ""
        if not cleaned_input and not attachments:
            yield "I am listening. How can I assist you?"
            return

        self.tool_executor.last_tool_steps = []

        if attachments:
            yield self._chat_with_attachments(cleaned_input, attachments)
            return

        confirmation_reply = self.confirmation_manager.try_execute_token(cleaned_input)
        if confirmation_reply is not None:
            self.context_manager.append_turn(cleaned_input, confirmation_reply)
            yield confirmation_reply
            return

        lower_input = cleaned_input.lower()
        if any(k in lower_input for k in ("engage combat mode", "combat mode", "switch to combat mode", "enter combat mode")):
            yield "Combat protocol engaged. All neural nodes running at maximum clock. Directives will be executed with extreme speed and precision."
            return
        if any(k in lower_input for k in ("exit combat mode", "disengage combat", "disable combat mode")):
            yield "Combat protocol disengaged. Returning to standard standby."
            return
        if any(k in lower_input for k in ("go to silent mode", "switch to silent mode", "silent mode", "standby mode")):
            yield "Silent mode engaged. Awaiting wake word directive."
            return
        if any(k in lower_input for k in ("go to attentive mode", "attentive mode", "always listen", "continuous mode", "listen continuously")):
            yield "Attentive mode activated. Always listening."
            return

        local_compound_response = self._execute_compound_local_request(cleaned_input)
        if local_compound_response is not None:
            yield local_compound_response
            return

        local_document_response = self._execute_local_document_request(cleaned_input)
        if local_document_response is not None:
            yield local_document_response
            return

        stripped_lower = lower_input.strip("?.!")
        time_triggers = (
            "what time is it", "current time", "what is the time", "tell me the time",
            "time please", "what date", "today's date", "which day is it", "what is the date",
            "kiti vajle", "vel kay zali", "samay kya hai", "kitne baje", "aaj ki tarikh"
        )
        words = set(stripped_lower.split())
        if any(t in stripped_lower for t in time_triggers) or "time" in words or "date" in words:
            now = datetime.datetime.now()
            t = now.strftime("%I:%M %p")
            d = now.strftime("%A, %B %d, %Y")
            if not self.is_interrupted:
                yield f"Today's date is {d}, and the current time is {t}."
            return

        system_stat_triggers = (
            "system info", "system stats", "system status", "report system status",
            "cpu usage", "ram usage", "battery", "telemetry",
            "hardware status", "status report"
        )
        cleaned_cmd = stripped_lower.removeprefix("vajra").removeprefix("jarvis").strip(", ")
        if cleaned_cmd in system_stat_triggers:
            if self.is_interrupted:
                return
            try:
                stats = self.tool_executor.execute_registered_tool("get_system_stats")
                if stats.success and stats.data:
                    d = stats.data
                    cpu = d.get("cpu_percent") if d.get("cpu_percent") is not None else d.get("cpu_usage_percent", 0)
                    ram = d.get("ram_used_pct") if d.get("ram_used_pct") is not None else d.get("ram_usage_percent", 0)
                    battery_str = d.get("battery")
                    if not self.is_interrupted:
                        if battery_str:
                            yield f"System Telemetry: CPU load is {cpu}%, RAM usage is {ram}%, Battery at {battery_str}. All systems nominal."
                            return
                        batt_pct = d.get("battery_pct", 100)
                        yield f"System Telemetry: CPU load is {cpu}%, RAM usage is {ram}%, Battery at {batt_pct}%. All systems nominal."
                    return
            except Exception:
                pass

        weather_triggers = ("what is the weather", "what's the weather", "how is the weather", "weather today", "current weather", "aaj mausam kaisa hai", "havaman kase ahe")
        if any(w in stripped_lower for w in weather_triggers) and not any(city in stripped_lower for city in (" in ", " at ", " for ")):
            if not self.is_interrupted:
                yield "Please specify your city or region, and I will check the live forecast for you."
            return

        if self.is_interrupted:
            return

        tracker = ExecutionTracker()
        self.last_tracker = tracker
        self.last_plan = self.task_planner.build_plan(cleaned_input)

        system_prompt = self.context_manager.get_effective_system_prompt()
        selected_tools = self.tool_executor.select_tools_for_request(cleaned_input)
        tracker.transition(ExecutionState.EXECUTION, "Dispatching LLM/tool turn")
        chunks: List[str] = []
        for chunk in self.llm_client.stream_turn(
            cleaned_input,
            system_prompt=system_prompt,
            tools=selected_tools,
            cancel_event=self._cancel_event,
            history_getter=self.context_manager.get_history,
        ):
            chunks.append(chunk)
            yield chunk

        full_reply = "".join(chunks).strip()
        if self.is_interrupted:
            tracker.transition(ExecutionState.CANCELLED, "Turn cancelled")
        elif full_reply and not full_reply.startswith(("Gemini is rate-limited", "I encountered an ")):
            tracker.transition(ExecutionState.VALIDATION, "Validating turn output")
            self.context_manager.append_turn(cleaned_input, full_reply)
            tracker.transition(ExecutionState.COMPLETED, "Turn completed")
        else:
            tracker.transition(ExecutionState.FAILED, "Turn returned error or empty reply")

    def stream_chat(
        self,
        user_message: str,
        mode: str = "normal",
        cancel_event: Optional[Any] = None,
        attachments: Optional[List[str]] = None,
    ) -> Generator[str, None, None]:
        """Stream assistant response tokens with full cancellation token support."""
        if isinstance(cancel_event, list) and attachments is None:
            attachments = cancel_event
            cancel_event = None
        yield from self.chat_stream(
            user_message, mode=mode, cancel_event=cancel_event, attachments=attachments
        )

    def chat(
        self,
        user_message: str,
        mode: str = "normal",
        cancel_event: Optional[Any] = None,
        attachments: Optional[List[str]] = None,
    ) -> str:
        """Process a user message and return the assistant response."""
        if isinstance(cancel_event, list) and attachments is None:
            attachments = cancel_event
            cancel_event = None

        cleaned_input: str = user_message.strip() if user_message else ""
        if not cleaned_input and not attachments:
            return "I am listening. How can I assist you?"

        self.tool_executor.last_tool_steps = []
        if attachments:
            return self._chat_with_attachments(cleaned_input, attachments)

        return "".join(self.chat_stream(cleaned_input, mode=mode, cancel_event=cancel_event))

    def _chat_with_attachments(self, text: str, paths: List[str]) -> str:
        """Send text + files to the LLM client via the unified MultimodalMessage schema."""
        from core.multimodal import MultimodalNormalizer, ProcessingStatus

        mm_msg = MultimodalNormalizer.build(text=text, file_paths=paths, source="ui")
        if mm_msg.status == ProcessingStatus.BLOCKED:
            return mm_msg.error_message or "Attachment blocked by path safety policy."

        instruction_prompt = (
            f"{text}\n\n[Instruction: Provide a comprehensive, detailed analysis and summary of the attached content. Disregard voice brevity limits.]"
            if text
            else "Analyze the attached file(s) and provide a comprehensive, clear summary of the key points, data, and conclusions. Disregard voice brevity limits."
        )
        try:
            reply = self.llm_client.send_attachments(
                instruction_prompt=instruction_prompt,
                paths=paths,
                system_prompt=self.context_manager.get_effective_system_prompt(),
                history=self.context_manager.get_history(),
            )
            mm_msg.status = ProcessingStatus.COMPLETED
        except Exception as exc:
            mm_msg.status = ProcessingStatus.FAILED
            err_msg = getattr(exc, "message", None) or str(exc)
            return f"I couldn't process the attachment: {err_msg}"

        names = ", ".join(Path(p).name for p in paths)
        display_user = f"{text} [attached: {names}]" if text else f"[attached: {names}]"
        self.context_manager.append_turn(display_user, reply)
        return reply

    def process_input(self, text: str) -> str:
        """Unified interface contract for Voice and UI frontends."""
        return self.chat(text)
