import os
import sys
from agent import run_task
from router import resolve_model
from ollama_client import get_available_models, run_chat_model
from context import GopiContext
from memory_manager import SessionMemoryManager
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


def run_chat(prompt, context, available_models):
    """Run a chat conversation with session context."""
    model = resolve_model(
        "chat",
        available_models=available_models,
    )

    print(f"\n===================================")
    print(f"CHAT MODE - USING MODEL: {model}")
    print(f"===================================\n")

    # Background web search for online mode if needed
    final_prompt = prompt
    if context.online_mode and _needs_web_search(prompt):
        print("[chat] searching web in background...\n")
        try:
            results = search_web(prompt)
            if results:
                search_context = format_search_results(results)
                print(f"[chat] found {len(results)} web results\n")
                final_prompt = f"Web search results:\n{search_context}\n\nUser question:\n{prompt}"
        except Exception as e:
            print(f"[chat] web search skipped ({type(e).__name__})\n")

    response = run_chat_model(
        model,
        final_prompt,
        system_prompt=context.system_prompt,
        history=context.chat_history,
    )
    context.add_chat_turn(prompt, response)

    print(f"===================================")
    print(f"CHAT TURN COMPLETE")
    print(f"===================================\n")


def run_plan(prompt, context, available_models):
    """Run plan mode: generate and save a plan without executing tasks."""
    model = resolve_model(
        "plan",
        available_models=available_models,
    )

    print(f"\n===================================")
    print(f"PLAN MODE - USING MODEL: {model}")
    print(f"===================================\n")

    # Background web search for online mode if needed
    planning_prompt = (
        "Create a concise, practical plan for the user request. "
        "Use numbered steps and keep it focused.\n\n"
    )
    if context.online_mode and _needs_web_search(prompt):
        print("[plan] searching web in background...\n")
        try:
            results = search_web(prompt)
            if results:
                search_context = format_search_results(results)
                print(f"[plan] found {len(results)} web results\n")
                planning_prompt += f"Context (web search results):\n{search_context}\n\n"
        except Exception as e:
            print(f"[plan] web search skipped ({type(e).__name__})\n")
    
    planning_prompt += f"User request:\n{prompt}"

    response = run_chat_model(
        model,
        planning_prompt,
        system_prompt=context.system_prompt,
        history=context.chat_history,
    )
    context.add_chat_turn(prompt, response)
    context.set_current_plan(response)

    print(f"===================================")
    print(f"PLAN SAVED")
    print(f"===================================\n")

def run_cli():
    # Use the current working directory where the command is run, not where the script is located
    cwd = os.getcwd()

    print(f"\nGopi AI Assistant")
    print(f"Active in: {cwd}")
    print(
        "Commands: 'chat', 'plan', 'task' mode switches, "
        "'safe on', 'safe off', 'safe status', 'online on', 'online off', 'online status', "
        "'model', 'history', 'execute', 'replay <n>', 'clear-plan', 'clear', 'exit' or 'quit'"
    )
    print(f"Press Ctrl+C to force quit at any time\n")

    context, memory_manager = _load_context(cwd)
    available_models = get_available_models()

    try:
        while True:
            prompt_label = {
                "chat": "Gopi-chat> ",
                "plan": "Gopi-plan> ",
                "task": "Gopi-task> ",
            }.get(context.mode, "Gopi-task> ")

            prompt = input(prompt_label).strip()

            if prompt in ["exit", "quit"]:
                break
            elif prompt == "chat":
                context.set_mode("chat")
                print("\nSwitched to chat mode.\n")
                _save_context(memory_manager, context)
                continue
            elif prompt == "plan":
                context.set_mode("plan")
                print("\nSwitched to plan mode. Plans are saved but not executed here.\n")
                _save_context(memory_manager, context)
                continue
            elif prompt == "task":
                context.set_mode("task")
                print("\nSwitched to task mode.\n")
                _save_context(memory_manager, context)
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
            elif prompt in ["clear-plan", "plan clear"]:
                context.clear_plan()
                _save_context(memory_manager, context)
                print("\nSaved plan cleared.\n")
                continue
            elif prompt in ["clear", "reset"]:
                _clear_session_memory(context, memory_manager)
                print("\nSession memory cleared for this project.\n")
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
                context.set_mode("task")
                run_task(replay_prompt, cwd, context=context, available_models=available_models, plan_text=replay_plan)
                _save_context(memory_manager, context)
                continue
            elif prompt == "execute":
                if context.mode == "plan":
                    print("\nPlan mode is plan-only. Switch to task mode and run 'execute'.\n")
                    continue
                if not context.current_plan.strip():
                    print("\nNo saved plan to execute. Use plan mode first.\n")
                    continue

                print("\nExecuting saved plan from current context...\n")
                context.set_mode("task")
                run_task(context.current_plan, cwd, context=context, available_models=available_models, plan_text=context.current_plan)
                _save_context(memory_manager, context)
                continue

            if context.mode == "chat":
                run_chat(prompt, context, available_models)
                _save_context(memory_manager, context)
            elif context.mode == "plan":
                run_plan(prompt, context, available_models)
                _save_context(memory_manager, context)
            else:
                print(f"\nExecuting task: {prompt}")
                context.set_mode("task")
                run_task(prompt, cwd, context=context, available_models=available_models)
                _save_context(memory_manager, context)

    except KeyboardInterrupt:
        print("\n\n[Gopi interrupted by user - Ctrl+C]")
        print("Exiting...\n")
        _save_context(memory_manager, context)
        sys.exit(0)

    _save_context(memory_manager, context)


def main():
    cwd = os.getcwd()
    # TUI removed for stability and performance - CLI only
    run_cli()


if __name__ == "__main__":
    main()