import os
import sys
from agent import run_task
from router import resolve_model
from ollama_client import get_available_models, run_chat_model
from context import GopiContext
from memory_manager import SessionMemoryManager


def _session_memory_path(cwd):
    return os.path.join(cwd, ".gopi", "session")


def _load_context(cwd):
    manager = SessionMemoryManager(_session_memory_path(cwd))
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

    return context, manager


def _save_context(manager, context):
    manager.save(
        {
            "cwd": context.cwd,
            "chat_history": context.chat_history,
            "task_summaries": context.task_summaries,
            "safety_mode": context.safety_mode,
            "online_mode": context.online_mode,
            "current_model": context.current_model,
            "current_plan": context.current_plan,
            "task_history": context.task_history,
        }
    )


def _print_available_models(available_models):
    if not available_models:
        print("\nNo Ollama models were found locally.\n")
        return

    print("\nAvailable models:")
    for index, model in enumerate(available_models, start=1):
        print(f"  {index}. {model}")
    print("")


def _select_model_interactively(available_models, context):
    _print_available_models(available_models)
    choice = input("Select model by number or exact name (blank to cancel): ").strip()
    if not choice:
        print("Model selection cancelled.\n")
        return

    selected = None
    if choice.isdigit():
        index = int(choice) - 1
        if 0 <= index < len(available_models):
            selected = available_models[index]
    elif choice in available_models:
        selected = choice

    if not selected:
        print(f"Unknown model selection: {choice}\n")
        return

    context.current_model = selected
    print(f"Selected model: {selected}\n")


def _show_task_history(context):
    history = context.task_history[-20:]
    if not history:
        print("\nNo task history yet.\n")
        return

    print("\nRecent task history:")
    for index, item in enumerate(reversed(history), start=1):
        print(f"  {index}. status={item.get('status', 'unknown')} | actions={item.get('actions', '0')} | runs={item.get('runs', '0')}")
        print(f"     prompt: {item.get('prompt', '')[:120]}")
    print("")


def _format_command_preview(preview):
    lines = [
        f"Action: {preview.get('action_type', '')}",
        f"Target: {preview.get('target', '')}",
        f"Risk: {preview.get('risk', 'low')}",
        f"Approval Required: {preview.get('requires_approval', False)}",
    ]
    details = preview.get("details", "")
    if details:
        lines.append("Details:")
        lines.append(details)
    return "\n".join(lines)


def _cli_command_preview(preview):
    print("\nCOMMAND PREVIEW")
    print("--------------------------------")
    print(_format_command_preview(preview))
    print("--------------------------------\n")


def _cli_command_approval(preview):
    if not preview.get("requires_approval", False):
        return True

    _cli_command_preview(preview)
    choice = input("Approve this step? [y/N]: ").strip().lower()
    return choice in ["y", "yes"]


def run_chat(prompt, context, available_models):
    """Run a chat conversation with session context."""
    model = resolve_model(
        "chat",
        available_models=available_models,
        override_model=context.current_model,
    )

    print(f"\n===================================")
    print(f"CHAT MODE - USING MODEL: {model}")
    print(f"===================================\n")

    response = run_chat_model(
        model,
        prompt,
        system_prompt=context.system_prompt,
        history=context.chat_history,
    )
    context.add_chat_turn(prompt, response)

    if prompt.lower().startswith("plan") or response.lstrip().startswith("PLAN:"):
        context.set_current_plan(response)

    print(f"===================================")
    print(f"CHAT TURN COMPLETE")
    print(f"===================================\n")

def run_cli():
    # Use the current working directory where the command is run, not where the script is located
    cwd = os.getcwd()

    print(f"\nGopi AI Assistant")
    print(f"Active in: {cwd}")
    print(
        "Commands: 'chat' for conversation mode, 'task' for task mode, "
        "'safe on', 'safe off', 'safe status', 'online on', 'online off', 'online status', "
        "'model', 'history', 'execute', 'replay <n>', 'exit' or 'quit'"
    )
    print(f"Press Ctrl+C to force quit at any time\n")

    context, memory_manager = _load_context(cwd)
    available_models = get_available_models()

    chat_mode = False

    try:
        while True:
            if chat_mode:
                prompt = input("Gopi-chat> ")

                if prompt in ["exit", "quit", "task"]:
                    if prompt in ["exit", "quit"]:
                        break
                    chat_mode = False
                    context.mode = "task"
                    print("\nSwitched to task mode.\n")
                    continue
                elif prompt == "model":
                    _select_model_interactively(available_models, context)
                    _save_context(memory_manager, context)
                    continue
                elif prompt == "online on":
                    context.online_mode = True
                    print("\nOnline mode is now ON.\n")
                    _save_context(memory_manager, context)
                    continue
                elif prompt == "online off":
                    context.online_mode = False
                    print("\nOnline mode is now OFF. Searches are disabled.\n")
                    _save_context(memory_manager, context)
                    continue
                elif prompt == "online status":
                    print(f"\nOnline mode: {'ON' if context.online_mode else 'OFF'}\n")
                    continue
                elif prompt == "history":
                    _show_task_history(context)
                    continue
                elif prompt.startswith("replay "):
                    try:
                        replay_index = int(prompt.split(" ", 1)[1].strip())
                    except Exception:
                        print("\nUsage: replay <history-index>\n")
                        continue

                    if replay_index < 1 or replay_index > len(context.task_history):
                        print("\nInvalid history index.\n")
                        continue

                    item = list(reversed(context.task_history))[replay_index - 1]
                    replay_prompt = item.get("prompt", "")
                    replay_plan = item.get("plan", "")
                    if not replay_prompt:
                        print("\nSelected history item is missing a prompt.\n")
                        continue

                    print(f"\nReplaying task: {replay_prompt}\n")
                    context.mode = "task"
                    run_task(
                        replay_prompt,
                        cwd,
                        context=context,
                        available_models=available_models,
                        plan_text=replay_plan,
                        command_approval_callback=_cli_command_approval,
                        command_preview_callback=_cli_command_preview,
                    )
                    _save_context(memory_manager, context)
                    continue
                elif prompt == "execute":
                    if not context.current_plan.strip():
                        print("\nNo saved plan to execute. Use chat mode to create one first.\n")
                        continue

                    print("\nExecuting saved plan from current context...\n")
                    context.mode = "task"
                    run_task(
                        context.current_plan,
                        cwd,
                        context=context,
                        available_models=available_models,
                        plan_text=context.current_plan,
                        command_approval_callback=_cli_command_approval,
                        command_preview_callback=_cli_command_preview,
                    )
                    _save_context(memory_manager, context)
                    continue

                run_chat(prompt, context, available_models)
                _save_context(memory_manager, context)
            else:
                prompt = input("Gopi-task> ")

                if prompt in ["exit", "quit"]:
                    break
                elif prompt == "chat":
                    chat_mode = True
                    context.mode = "chat"
                    print("\nSwitched to chat mode. Type 'task' to return to task mode.\n")
                    continue
                elif prompt == "model":
                    _select_model_interactively(available_models, context)
                    _save_context(memory_manager, context)
                    continue
                elif prompt == "safe on":
                    context.safety_mode = True
                    print("\nSafety mode is now ON.\n")
                    _save_context(memory_manager, context)
                    continue
                elif prompt == "safe off":
                    context.safety_mode = False
                    print("\nSafety mode is now OFF.\n")
                    _save_context(memory_manager, context)
                    continue
                elif prompt == "safe status":
                    print(f"\nSafety mode: {'ON' if context.safety_mode else 'OFF'}\n")
                    continue
                elif prompt == "online on":
                    context.online_mode = True
                    print("\nOnline mode is now ON.\n")
                    _save_context(memory_manager, context)
                    continue
                elif prompt == "online off":
                    context.online_mode = False
                    print("\nOnline mode is now OFF. Searches are disabled.\n")
                    _save_context(memory_manager, context)
                    continue
                elif prompt == "online status":
                    print(f"\nOnline mode: {'ON' if context.online_mode else 'OFF'}\n")
                    continue
                elif prompt == "history":
                    _show_task_history(context)
                    continue
                elif prompt.startswith("replay "):
                    try:
                        replay_index = int(prompt.split(" ", 1)[1].strip())
                    except Exception:
                        print("\nUsage: replay <history-index>\n")
                        continue

                    if replay_index < 1 or replay_index > len(context.task_history):
                        print("\nInvalid history index.\n")
                        continue

                    item = list(reversed(context.task_history))[replay_index - 1]
                    replay_prompt = item.get("prompt", "")
                    replay_plan = item.get("plan", "")
                    if not replay_prompt:
                        print("\nSelected history item is missing a prompt.\n")
                        continue

                    print(f"\nReplaying task: {replay_prompt}\n")
                    context.mode = "task"
                    run_task(
                        replay_prompt,
                        cwd,
                        context=context,
                        available_models=available_models,
                        plan_text=replay_plan,
                        command_approval_callback=_cli_command_approval,
                        command_preview_callback=_cli_command_preview,
                    )
                    _save_context(memory_manager, context)
                    continue
                elif prompt == "execute":
                    if not context.current_plan.strip():
                        print("\nNo saved plan to execute. Use chat mode to create one first.\n")
                        continue

                    print("\nExecuting saved plan from current context...\n")
                    context.mode = "task"
                    run_task(
                        context.current_plan,
                        cwd,
                        context=context,
                        available_models=available_models,
                        plan_text=context.current_plan,
                        command_approval_callback=_cli_command_approval,
                        command_preview_callback=_cli_command_preview,
                    )
                    _save_context(memory_manager, context)
                    continue

                print(f"\nExecuting task: {prompt}")
                context.mode = "task"
                run_task(
                    prompt,
                    cwd,
                    context=context,
                    available_models=available_models,
                    command_approval_callback=_cli_command_approval,
                    command_preview_callback=_cli_command_preview,
                )
                _save_context(memory_manager, context)

    except KeyboardInterrupt:
        print("\n\n[Gopi interrupted by user - Ctrl+C]")
        print("Exiting...\n")
        _save_context(memory_manager, context)
        sys.exit(0)

    _save_context(memory_manager, context)


def main():
    cwd = os.getcwd()

    if "--cli" in sys.argv:
        run_cli()
        return

    try:
        from ui import run_tui_app

        run_tui_app(cwd)
    except ModuleNotFoundError as exc:
        missing = str(exc)
        if "textual" in missing:
            print("\nTextual is not installed. Falling back to classic CLI mode.")
            print("Install TUI dependency with: pip install textual\n")
            run_cli()
            return
        raise


if __name__ == "__main__":
    main()