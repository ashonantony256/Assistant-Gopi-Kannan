import json
import os
import time
from typing import Any, Dict


class SessionMemoryManager:
    def __init__(self, session_dir: str, project_cwd: str = None):
        self.session_dir = session_dir
        self.project_cwd = os.path.abspath(project_cwd) if project_cwd else None
        self.legacy_session_file = os.path.join(session_dir, "session-memory.json")
        if self.project_cwd:
            self.project_memory_dir = os.path.join(self.project_cwd, ".gopi")
            self.session_file = os.path.join(self.project_memory_dir, "session-memory.json")
            self.plan_file = os.path.join(self.project_memory_dir, "plan.md")
            self.history_file = os.path.join(self.project_memory_dir, "history.txt")
        else:
            self.project_memory_dir = session_dir
            self.session_file = self.legacy_session_file
            self.plan_file = None
            self.history_file = None
        os.makedirs(self.session_dir, exist_ok=True)
        if self.project_cwd:
            os.makedirs(self.project_memory_dir, exist_ok=True)

    def _read_json_file(self, file_path: str) -> Dict[str, Any]:
        if not file_path or not os.path.exists(file_path):
            return {}

        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
            return {}
        except Exception:
            return {}

    def _export_readable_files(self, payload: Dict[str, Any]) -> None:
        if not self.project_cwd:
            return

        plan_text = str(payload.get("current_plan", "") or "").strip()
        task_history = payload.get("task_history", [])
        if not isinstance(task_history, list):
            task_history = []

        try:
            with open(self.plan_file, "w", encoding="utf-8") as plan_out:
                if plan_text:
                    plan_out.write("# Current Plan\n\n")
                    plan_out.write(plan_text)
                    plan_out.write("\n")
                else:
                    plan_out.write("# Current Plan\n\nNo saved plan.\n")

            with open(self.history_file, "w", encoding="utf-8") as history_out:
                history_out.write("Recent Task History\n")
                history_out.write("===================\n\n")
                if not task_history:
                    history_out.write("No task history yet.\n")
                else:
                    for index, item in enumerate(reversed(task_history[-20:]), start=1):
                        prompt = str(item.get("prompt", "") or "").strip()
                        status = str(item.get("status", "unknown") or "unknown")
                        actions = str(item.get("actions", "0") or "0")
                        runs = str(item.get("runs", "0") or "0")
                        history_out.write(f"{index}. status={status} | actions={actions} | runs={runs}\n")
                        if prompt:
                            history_out.write(f"   prompt: {prompt[:200]}\n")
                        history_out.write("\n")
        except Exception:
            # Keep JSON memory as source of truth even if exports fail.
            return

    def load(self) -> Dict[str, Any]:
        scoped_data = self._read_json_file(self.session_file)
        if scoped_data:
            return scoped_data

        if self.project_cwd:
            legacy_data = self._read_json_file(self.legacy_session_file)
            if legacy_data:
                return legacy_data

        return {}

    def save(self, payload: Dict[str, Any]) -> None:
        safe_payload = dict(payload)
        safe_payload["saved_at"] = int(time.time())
        with open(self.session_file, "w", encoding="utf-8") as f:
            json.dump(safe_payload, f, indent=2)
        self._export_readable_files(safe_payload)

    def clear(self) -> None:
        if os.path.exists(self.session_file):
            os.remove(self.session_file)
