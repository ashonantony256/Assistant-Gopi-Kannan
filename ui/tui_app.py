import io
import os
import threading
from contextlib import redirect_stderr, redirect_stdout

from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Footer, Header, Input, RichLog, Static

from agent import run_task
from context import GopiContext
from memory_manager import SessionMemoryManager
from ollama_client import get_available_models, run_chat_model
from router import resolve_model
from tools.web_search import search_web, format_search_results


def _needs_web_search(prompt_text: str) -> bool:
    """Check if a prompt needs web search (time-sensitive query)"""
    if not prompt_text:
        return False
    
    lower = prompt_text.lower()
    time_hints = ("latest", "current", "today", "now", "2024", "2025", "2026", "2027", "2028",
                  "this week", "this month", "this year", "recent", "new", "breaking",
                  "what's new", "update", "version", "release", "upcoming", "scheduled")
    
    return any(hint in lower for hint in time_hints)


def _session_memory_path():
    return os.path.join(os.path.expanduser("~"), ".Gopi", "session")


def _load_context(cwd):
    manager = SessionMemoryManager(_session_memory_path(), project_cwd=cwd)
    snapshot = manager.load()

    context = GopiContext(cwd=cwd)
    if snapshot:
        context.chat_history = snapshot.get("chat_history", [])[-20:]
        context.task_summaries = snapshot.get("task_summaries", [])[-15:]
        context.safety_mode = bool(snapshot.get("safety_mode", True))
        context.online_mode = bool(snapshot.get("online_mode", True))
        context.current_model = snapshot.get("current_model")
        context.current_plan = snapshot.get("current_plan", "")
        context.task_history = snapshot.get("task_history", [])[-20:]
        context.set_mode(snapshot.get("mode", "task"))

    return context, manager


def _clear_session_memory(context, manager):
    context.clear_session_state(preserve_preferences=True)
    manager.clear()
    _save_context(manager, context)


def _save_context(manager, context):
    manager.save(
        {
            "cwd": context.cwd,
            "chat_history": context.chat_history,
            "task_summaries": context.task_summaries,
            "safety_mode": context.safety_mode,
            "online_mode": context.online_mode,
            "mode": context.mode,
            "current_model": context.current_model,
            "current_plan": context.current_plan,
            "task_history": context.task_history,
        }
    )


class _PanelWriter(io.TextIOBase):
    def __init__(self, app, target):
        super().__init__()
        self.app = app
        self.target = target

    def write(self, text):
        if text:
            self.app.call_from_thread(self.app.append_stream_text, self.target, text)
        return len(text or "")

    def flush(self):
        return


class GopiTuiApp(App):
    TITLE = "Gopi Kannan"
    SUB_TITLE = "Chat-first local coding assistant"

    CSS = """
    Screen {
        background: #0f1115;
        color: #d8dee9;
    }

    #status {
        height: 2;
        padding: 0 1;
        background: #1a1d24;
        border-bottom: solid #3d4452;
    }

    #main {
        height: 1fr;
    }

    #conversation {
        width: 68%;
        border: round #4c566a;
        background: #12151c;
        padding: 0 1;
    }

    #sidebar {
        width: 32%;
    }

    #plan {
        height: 45%;
        border: round #3b4252;
        background: #131722;
        padding: 1;
    }

    #activity {
        height: 55%;
        border: round #3b4252;
        background: #11141b;
        padding: 0 1;
    }

    #input {
        height: 3;
        border-top: solid #3d4452;
    }
    """

    BINDINGS = [
        ("ctrl+c", "quit", "Quit"),
        ("ctrl+t", "toggle_mode", "Mode"),
        ("ctrl+o", "toggle_online", "Online"),
        ("ctrl+m", "show_models", "Models"),
        ("ctrl+e", "execute_plan", "Execute"),
        ("ctrl+l", "clear_plan", "Clear Plan"),
        ("ctrl+h", "show_history", "History"),
        ("ctrl+x", "interrupt_chat", "Interrupt Chat"),
    ]

    def __init__(self, cwd):
        super().__init__()
        self.cwd = cwd
        self.context, self.memory_manager = _load_context(cwd)
        self.available_models = get_available_models()
        self.busy = False
        self.active_chat_run_id = 0
        self.chat_cancel_requested = False
        self._activity_stream_buffer = ""

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        yield Static(id="status")
        with Horizontal(id="main"):
            yield RichLog(id="conversation", wrap=True, highlight=False, markup=False)
            with Vertical(id="sidebar"):
                yield Static(id="plan")
                yield RichLog(id="activity", wrap=True, highlight=False, markup=False)
        yield Input(
            placeholder="Message or command (help). Shortcuts: Ctrl+T mode, Ctrl+M models, Ctrl+E execute, Ctrl+L clear-plan",
            id="input",
        )
        yield Footer()

    def on_mount(self):
        self.update_status()
        self.update_plan_panel()
        self.append_to_panel("conversation", "Gopi: Ready. Type help for commands.\n")

    def append_to_panel(self, panel, text):
        clean = (text or "").rstrip("\n")
        if not clean:
            return
        self.query_one(f"#{panel}", RichLog).write(clean)

    def _append_stream_chunk(self, panel, text):
        """Append text to the last line of a panel (for streaming/live update)"""
        if not text:
            return
        widget = self.query_one(f"#{panel}", RichLog)
        # Append streaming text directly to the output
        widget.write(text, crop=False)

    def append_stream_text(self, panel, text):
        if panel != "activity":
            self.append_to_panel(panel, text)
            return

        self._activity_stream_buffer += text or ""
        while "\n" in self._activity_stream_buffer:
            line, self._activity_stream_buffer = self._activity_stream_buffer.split("\n", 1)
            formatted = self._format_activity_line(line)
            if formatted:
                self.append_to_panel("activity", formatted)

    def _format_activity_line(self, line):
        raw = (line or "").rstrip()
        stripped = raw.strip()
        if not stripped:
            return None

        if all(ch in "=-_" for ch in stripped):
            return None

        lower = stripped.lower()

        noisy_prefixes = (
            "step time:",
            "time taken:",
            "command time:",
            "terminal output",
            "terminal error",
            "raw model output:",
            "content:",
            "file content:",
            "directory content:",
            "plan:",
            "step 1: planning task",
            "step 2: generating action",
            "model started:",
            "model finished:",
            "chat model started:",
            "chat model finished:",
        )
        if lower.startswith(noisy_prefixes):
            return None

        if lower.startswith("running terminal command"):
            return "[run] executing command"
        if lower.startswith("executing command:"):
            return f"[run] {stripped.split(':', 1)[1].strip()}"
        if lower.startswith("reading file:"):
            return f"[read] {stripped.split(':', 1)[1].strip()}"
        if lower.startswith("writing file:"):
            return f"[write] {stripped.split(':', 1)[1].strip()}"
        if lower.startswith("searching web:"):
            return f"[search] {stripped.split(':', 1)[1].strip()}"
        if "error detected -> debugging" in lower:
            return "[debug] switching to recovery mode"
        if lower == "command success":
            return "[run] success"
        if lower == "file updated":
            return "[write] success"
        if lower == "task started":
            return "[task] started"
        if lower == "task finished":
            return "[task] finished"

        # Keep concise, useful lines only.
        if len(stripped) > 220:
            return stripped[:220] + "..."
        return stripped

    def update_status(self):
        model = self.context.current_model or "auto"
        status = (
            f"mode={self.context.mode} | model={model} | "
            f"safety={'on' if self.context.safety_mode else 'off'} | "
            f"online={'on' if self.context.online_mode else 'off'} | cwd={self.cwd}"
        )
        self.query_one("#status", Static).update(status)

    def update_plan_panel(self):
        history = self.context.task_history[-3:]
        lines = ["Current plan:", ""]
        plan = self.context.current_plan.strip() or "No saved plan"
        lines.append(plan[:1200])
        lines.append("")
        lines.append("Recent tasks:")
        if history:
            for item in reversed(history):
                lines.append(f"- {item.get('prompt', '')[:90]}")
        else:
            lines.append("- none")
        self.query_one("#plan", Static).update("\n".join(lines))

    def on_input_submitted(self, event: Input.Submitted):
        text = (event.value or "").strip()
        event.input.value = ""
        if not text:
            return

        if self.busy:
            self.append_to_panel("activity", "Busy. Wait for current action to finish.")
            return

        if self._handle_command(text):
            return

        self.append_to_panel("conversation", f"You: {text}")
        if self.context.mode == "chat":
            self._run_chat(text)
        elif self.context.mode == "plan":
            self._run_plan(text)
        else:
            self._run_task(text, None)

    def action_toggle_mode(self):
        cycle = ["chat", "plan", "task"]
        try:
            index = cycle.index(self.context.mode)
        except ValueError:
            index = 0
        self.context.set_mode(cycle[(index + 1) % len(cycle)])
        _save_context(self.memory_manager, self.context)
        self.update_status()
        self.append_to_panel("activity", f"Mode switched to {self.context.mode}")

    def action_toggle_online(self):
        self.context.online_mode = not self.context.online_mode
        _save_context(self.memory_manager, self.context)
        self.update_status()
        self.append_to_panel("activity", f"Online mode {'ON' if self.context.online_mode else 'OFF'}")

    def action_show_models(self):
        self._list_models()

    def action_execute_plan(self):
        if not self.context.current_plan.strip():
            self.append_to_panel("activity", "No saved plan to execute")
            return
        self._run_task(self.context.current_plan, self.context.current_plan)

    def action_show_history(self):
        self._show_history()

    def action_clear_plan(self):
        self.context.clear_plan()
        _save_context(self.memory_manager, self.context)
        self.update_plan_panel()
        self.append_to_panel("activity", "Saved plan cleared")

    def action_interrupt_chat(self):
        self._interrupt_chat()

    def _handle_command(self, raw_text):
        text = raw_text.lower()

        if text in ["exit", "quit"]:
            self.exit()
            return True

        if text in ["help", "/help"]:
            self.append_to_panel(
                "activity",
                "Commands: chat | plan | task | model | model <n|name> | online on/off/status | "
                "safe on/off/status | execute | clear-plan | clear | history | replay <n> | interrupt | quit",
            )
            return True

        if text in ["interrupt", "stop"]:
            self._interrupt_chat()
            return True

        if text == "chat":
            self.context.set_mode("chat")
            self.update_status()
            _save_context(self.memory_manager, self.context)
            self.append_to_panel("activity", "Mode switched to chat")
            return True

        if text == "plan":
            self.context.set_mode("plan")
            self.update_status()
            _save_context(self.memory_manager, self.context)
            self.append_to_panel("activity", "Mode switched to plan")
            return True

        if text == "task":
            self.context.set_mode("task")
            self.update_status()
            _save_context(self.memory_manager, self.context)
            self.append_to_panel("activity", "Mode switched to task")
            return True

        if text in ["clear-plan", "plan clear"]:
            self.context.clear_plan()
            _save_context(self.memory_manager, self.context)
            self.update_plan_panel()
            self.append_to_panel("activity", "Saved plan cleared")
            return True

        if text in ["clear", "reset"]:
            _clear_session_memory(self.context, self.memory_manager)
            self.update_plan_panel()
            self.update_status()
            self.append_to_panel("activity", "Session memory cleared for this project")
            return True

        if text == "safe on":
            self.context.safety_mode = True
            self.update_status()
            _save_context(self.memory_manager, self.context)
            self.append_to_panel("activity", "Safety mode ON")
            return True

        if text == "safe off":
            self.context.safety_mode = False
            self.update_status()
            _save_context(self.memory_manager, self.context)
            self.append_to_panel("activity", "Safety mode OFF")
            return True

        if text == "safe status":
            self.append_to_panel("activity", f"Safety mode {'ON' if self.context.safety_mode else 'OFF'}")
            return True

        if text == "online on":
            self.context.online_mode = True
            self.update_status()
            _save_context(self.memory_manager, self.context)
            self.append_to_panel("activity", "Online mode ON")
            return True

        if text == "online off":
            self.context.online_mode = False
            self.update_status()
            _save_context(self.memory_manager, self.context)
            self.append_to_panel("activity", "Online mode OFF")
            return True

        if text == "online status":
            self.append_to_panel("activity", f"Online mode {'ON' if self.context.online_mode else 'OFF'}")
            return True

        if text == "model":
            self._list_models()
            return True

        if text.startswith("model "):
            self._select_model(text.split(" ", 1)[1].strip())
            return True

        if text == "history":
            self._show_history()
            return True

        if text.startswith("replay "):
            self._replay_task(text)
            return True

        if text == "execute":
            if self.context.mode == "plan":
                self.append_to_panel("activity", "Plan mode is plan-only. Switch to task mode to execute.")
                return True
            if not self.context.current_plan.strip():
                self.append_to_panel("activity", "No saved plan to execute")
                return True
            self._run_task(self.context.current_plan, self.context.current_plan)
            return True

        return False

    def _list_models(self):
        self.available_models = get_available_models()
        if not self.available_models:
            self.append_to_panel("activity", "No local models found")
            return

        lines = ["Models:"]
        for idx, model in enumerate(self.available_models, start=1):
            marker = " (selected)" if model == self.context.current_model else ""
            lines.append(f"{idx}. {model}{marker}")
        self.append_to_panel("activity", "\n".join(lines))

    def _select_model(self, value):
        self.available_models = get_available_models()
        if not self.available_models:
            self.append_to_panel("activity", "No local models found")
            return

        selected = None
        if value.isdigit():
            index = int(value) - 1
            if 0 <= index < len(self.available_models):
                selected = self.available_models[index]
        elif value in self.available_models:
            selected = value
        else:
            lowered = value.lower()
            for model_name in self.available_models:
                if model_name.lower() == lowered:
                    selected = model_name
                    break

            if not selected:
                for model_name in self.available_models:
                    if lowered in model_name.lower():
                        selected = model_name
                        break

        if not selected:
            self.append_to_panel("activity", f"Unknown model selection: {value}")
            return

        self.context.current_model = selected
        _save_context(self.memory_manager, self.context)
        self.update_status()
        self.append_to_panel("activity", f"Selected model: {selected}")

    def _interrupt_chat(self):
        if not self.busy or self.context.mode != "chat":
            self.append_to_panel("activity", "No active chat to interrupt")
            return

        self.chat_cancel_requested = True
        self.active_chat_run_id += 1
        self.busy = False
        self.append_to_panel("activity", "Chat interrupt requested. Waiting for model call to return...")

    def _show_history(self):
        history = self.context.task_history[-20:]
        if not history:
            self.append_to_panel("activity", "No task history yet")
            return

        lines = ["Recent tasks:"]
        for index, item in enumerate(reversed(history), start=1):
            lines.append(f"{index}. {item.get('prompt', '')[:120]}")
        self.append_to_panel("activity", "\n".join(lines))

    def _replay_task(self, command_text):
        try:
            replay_index = int(command_text.split(" ", 1)[1].strip())
        except Exception:
            self.append_to_panel("activity", "Usage: replay <history-index>")
            return

        if replay_index < 1 or replay_index > len(self.context.task_history):
            self.append_to_panel("activity", "Invalid history index")
            return

        item = list(reversed(self.context.task_history))[replay_index - 1]
        replay_prompt = item.get("prompt", "")
        replay_plan = item.get("plan", "")
        if not replay_prompt:
            self.append_to_panel("activity", "Selected history item has no prompt")
            return

        self._run_task(replay_prompt, replay_plan)

    def _run_chat(self, prompt):
        self.busy = True
        self.chat_cancel_requested = False
        self.active_chat_run_id += 1
        run_id = self.active_chat_run_id
        self.append_to_panel("activity", "[chat] started")

        def worker():
            try:
                model = resolve_model(
                    "chat",
                    available_models=self.available_models,
                    override_model=self.context.current_model,
                )
                self.call_from_thread(self.append_to_panel, "activity", f"[chat] model={model}")

                # Background web search for online mode if needed
                search_context = ""
                if self.context.online_mode and _needs_web_search(prompt):
                    self.call_from_thread(self.append_to_panel, "activity", "[chat] searching web in background...")
                    try:
                        results = search_web(prompt)
                        if results:
                            search_context = format_search_results(results)
                            self.call_from_thread(self.append_to_panel, "activity", f"[chat] found {len(results)} web results")
                    except Exception as e:
                        self.call_from_thread(self.append_to_panel, "activity", f"[chat] web search skipped ({type(e).__name__})")

                # Prepare prompt with search context if available
                final_prompt = prompt
                if search_context:
                    final_prompt = f"Web search results:\n{search_context}\n\nUser question:\n{prompt}"

                response = run_chat_model(
                    model,
                    final_prompt,
                    system_prompt=self.context.system_prompt,
                    history=self.context.chat_history,
                    stream=False,
                    verbose=False,
                )

                if run_id != self.active_chat_run_id or self.chat_cancel_requested:
                    self.call_from_thread(self.append_to_panel, "activity", "[chat] interrupted")
                    return

                self.call_from_thread(self.append_to_panel, "conversation", f"Assistant: {response}")

                self.context.add_chat_turn(prompt, response)
                if prompt.lower().startswith("plan") or response.lstrip().startswith("PLAN:"):
                    self.context.set_current_plan(response)
                    self.call_from_thread(self.update_plan_panel)

                _save_context(self.memory_manager, self.context)
            except Exception as exc:
                if run_id == self.active_chat_run_id:
                    self.call_from_thread(self.append_to_panel, "activity", f"[chat] error: {exc}")
            finally:
                if run_id == self.active_chat_run_id:
                    self.call_from_thread(self.append_to_panel, "activity", "[chat] complete")
                    self.call_from_thread(self.update_status)
                    self.busy = False

        threading.Thread(target=worker, daemon=True).start()

    def _run_plan(self, prompt):
        self.busy = True
        self.context.set_mode("plan")
        self.update_status()
        self.append_to_panel("activity", "[plan] started")

        def worker():
            try:
                model = resolve_model(
                    "plan",
                    available_models=self.available_models,
                    override_model=self.context.current_model,
                )
                self.call_from_thread(self.append_to_panel, "activity", f"[plan] model={model}")

                # Background web search for online mode if needed
                search_context = ""
                if self.context.online_mode and _needs_web_search(prompt):
                    self.call_from_thread(self.append_to_panel, "activity", "[plan] searching web in background...")
                    try:
                        results = search_web(prompt)
                        if results:
                            search_context = format_search_results(results)
                            self.call_from_thread(self.append_to_panel, "activity", f"[plan] found {len(results)} web results")
                    except Exception as e:
                        self.call_from_thread(self.append_to_panel, "activity", f"[plan] web search skipped ({type(e).__name__})")

                # Prepare prompt with search context if available
                planning_prompt = (
                    "Create a concise, practical plan for the user request. "
                    "Use numbered steps and keep it focused.\n\n"
                )
                if search_context:
                    planning_prompt += f"Context (web search results):\n{search_context}\n\n"
                planning_prompt += f"User request:\n{prompt}"

                response = run_chat_model(
                    model,
                    planning_prompt,
                    system_prompt=self.context.system_prompt,
                    history=self.context.chat_history,
                    stream=False,
                    verbose=False,
                )

                self.call_from_thread(self.append_to_panel, "conversation", f"Assistant: {response}")
                self.context.add_chat_turn(prompt, response)
                self.context.set_current_plan(response)
                _save_context(self.memory_manager, self.context)
                self.call_from_thread(self.update_plan_panel)
            except Exception as exc:
                self.call_from_thread(self.append_to_panel, "activity", f"[plan] error: {exc}")
            finally:
                self.call_from_thread(self.append_to_panel, "activity", "[plan] complete")
                self.call_from_thread(self.update_status)
                self.busy = False

        threading.Thread(target=worker, daemon=True).start()

    def _run_task(self, prompt, plan_text):
        self.busy = True
        self.context.mode = "task"
        self.update_status()
        self.append_to_panel("activity", "[task] started")

        def worker():
            writer = _PanelWriter(self, "activity")
            try:
                with redirect_stdout(writer), redirect_stderr(writer):
                    run_task(
                        prompt,
                        self.cwd,
                        context=self.context,
                        available_models=self.available_models,
                        plan_text=plan_text,
                    )

                _save_context(self.memory_manager, self.context)
                self.call_from_thread(self.update_plan_panel)
            except Exception as exc:
                self.call_from_thread(self.append_to_panel, "activity", f"[task] error: {exc}")
            finally:
                self.call_from_thread(self.append_to_panel, "activity", "[task] complete")
                self.call_from_thread(self.update_status)
                self.busy = False

        threading.Thread(target=worker, daemon=True).start()


def run_tui_app(cwd):
    app = GopiTuiApp(cwd)
    app.run()
