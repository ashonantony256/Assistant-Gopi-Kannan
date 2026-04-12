from dataclasses import dataclass, field
from typing import Dict, List, Optional


DEFAULT_SYSTEM_PROMPT = (
    "You are Gopi, a local AI assistant focused on software development tasks. "
    "Be practical, safe, and explicit about constraints. "
    "When in task mode, prefer incremental actions and adapt to command output. "
    "When in chat mode, provide helpful guidance aligned with Gopi capabilities. "
    "Online mode enables web search through SEARCH: <query> actions against an allowlisted set of sources. "
    "Offline mode disables all web search. "
    "Only cleaned text snippets should be shown, never raw HTML."
)


@dataclass
class GopiContext:
    VALID_MODES = {"chat", "plan", "task"}

    cwd: str
    safety_mode: bool = True
    online_mode: bool = True
    mode: str = "task"
    current_model: Optional[str] = None
    current_plan: str = ""
    system_prompt: str = DEFAULT_SYSTEM_PROMPT
    chat_history: List[Dict[str, str]] = field(default_factory=list)
    task_summaries: List[str] = field(default_factory=list)
    task_history: List[Dict[str, str]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.mode not in self.VALID_MODES:
            self.mode = "task"

    def add_chat_turn(self, user_text: str, assistant_text: str) -> None:
        self.chat_history.append({"role": "user", "content": user_text})
        self.chat_history.append({"role": "assistant", "content": assistant_text})
        # Keep memory bounded for prompt budgets.
        max_messages = 20
        if len(self.chat_history) > max_messages:
            self.chat_history = self.chat_history[-max_messages:]

    def add_task_summary(self, summary: str) -> None:
        self.task_summaries.append(summary)
        max_summaries = 15
        if len(self.task_summaries) > max_summaries:
            self.task_summaries = self.task_summaries[-max_summaries:]

    def add_task_history(self, item: Dict[str, str]) -> None:
        self.task_history.append(item)
        max_items = 20
        if len(self.task_history) > max_items:
            self.task_history = self.task_history[-max_items:]

    def set_current_plan(self, plan_text: str) -> None:
        self.current_plan = plan_text.strip()

    def set_mode(self, mode: str) -> None:
        mode_value = (mode or "").strip().lower()
        if mode_value in self.VALID_MODES:
            self.mode = mode_value

    def clear_plan(self) -> None:
        self.current_plan = ""

    def clear_session_state(self, preserve_preferences: bool = True) -> None:
        self.chat_history = []
        self.task_summaries = []
        self.task_history = []
        self.current_plan = ""

        if not preserve_preferences:
            self.safety_mode = True
            self.online_mode = True
            self.current_model = None
            self.mode = "task"

    def build_session_summary(self) -> str:
        recent_tasks = self.task_summaries[-3:]
        if not recent_tasks:
            return "No prior task summaries in this session."

        lines = ["Recent task summaries:"]
        for item in recent_tasks:
            lines.append(f"- {item}")
        return "\n".join(lines)
