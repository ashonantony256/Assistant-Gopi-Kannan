# Gopi-Ai

A local AI assistant that uses Ollama models for three modes:

- `task` mode: plans and executes coding/file/terminal steps
- `chat` mode: conversational interaction
- `plan` mode: generates and saves plans without executing tasks

Recent improvements include shared session context between chat/task, model fallback selection, safety-mode command blocking for risky operations, strict task completion checks, and API-free web search against approved sources.

## Project Structure

- `Gopi.py` - CLI entry point and mode switching (`task`/`chat`/`plan`)
- `agent.py` - task loop (plan -> action -> execute)
- `router.py` - model selection by task type
- `ollama_client.py` - wrapper around Ollama chat calls
- `context.py` - shared runtime context (identity, chat/task session state)
- `memory_manager.py` - per-project session persistence (`<project>/.gopi/` with legacy fallback)
- `tools/files.py` - file read/write/list helpers
- `tools/terminal.py` - terminal command execution helper
- `tools/web_search.py` - allowlisted web fetch + HTML stripping helper
- `Gopi.bat` - Windows launcher

## Capabilities

- **Task Automation**: Executes complex coding, file manipulation, and terminal tasks autonomously
- **Conversational Chat**: Provides natural language responses and interactive dialogue
- **Model Flexibility**: Supports multiple Ollama models with automatic fallback selection
- **Session Memory**: Maintains context across sessions using persistent storage
- **Safety Controls**: Blocks potentially dangerous operations unless explicitly allowed
- **Web Search**: Performs API-free searches on approved sources (Python docs, MDN, GitHub, Wikipedia, etc.)
- **Terminal Integration**: Directly executes shell commands and manages file system operations
- **Cross-Platform Support**: Runs on Windows with dedicated batch launcher and PowerShell installer
- **Interactive TUI**: Offers a text-based user interface with keyboard shortcuts for enhanced usability
- **History Management**: Tracks and replays previous task executions for efficiency

## Requirements

- Python 3.10+
- [Ollama](https://ollama.com/) installed and running
- Python package:

bash
pip install ollama


- For the interactive terminal UI (TUI):

bash
pip install textual


- Preferred models in `router.py` (fallback is automatic based on what is installed in Ollama):

text
phi3:mini
qwen2.5-coder:3b
deepseek-coder:6.7b
gemma2:2b


Pull models (example):

bash
ollama pull phi3:mini
ollama pull qwen2.5-coder:3b
ollama pull deepseek-coder:6.7b
ollama pull gemma2:2b


## Run

From the repository root:

bash
python Gopi.py


This launches the TUI by default (if `textual` is installed). To force classic CLI mode:

bash
python Gopi.py --cli


On Windows, you can also use:

bat
Gopi.bat


## Global `Gopi` Command (Windows)

To run Gopi from any directory as `Gopi`, run this once from the repo root:

powershell
powershell -ExecutionPolicy Bypass -File .\install-Gopi-command.ps1


Then open a new terminal and run:

powershell
Gopi


## Usage

When started, Gopi supports three modes:

- `Gopi-task>` for autonomous task execution
- `Gopi-chat>` for conversation mode
- `Gopi-plan>` for plan-only generation and saving

Commands:

- `chat` - switch to conversation mode
- `plan` - switch to plan-only mode (saves plans, does not execute)
- `task` - switch to task execution mode
- `model` - list local models and choose a preferred model for chat/task
- `online on` - enable web search actions
- `online off` - disable web search actions
- `online status` - show whether web search is enabled
- `safe on` - block risky commands in task execution
- `safe off` - allow risky commands in task execution
- `safe status` - show current safety mode state
- `history` - show recent task runs
- `execute` - run the current saved plan from task mode
- `clear-plan` - clear only the saved plan
- `clear` or `reset` - clear session memory for the current project
- `replay <n>` - rerun a previous task from history
- `interrupt` - interrupt active chat generation
- `exit` or `quit` - stop Gopi

In TUI mode, type the same commands in the input bar. Use `help` to list commands.

TUI quick keys:

- `Ctrl+T` - cycle mode (`chat` -> `plan` -> `task`)
- `Ctrl+M` - show available models
- `Ctrl+O` - toggle online/offline mode
- `Ctrl+E` - execute current saved plan
- `Ctrl+L` - clear saved plan
- `Ctrl+H` - show task history
- `Ctrl+X` - interrupt active chat generation
- `Ctrl+C` - quit

## Notes

- Task mode executes shell commands with `shell=True` and writes files directly.
- Use in trusted directories and review prompts carefully.
- Current working directory is where you launch `Gopi.py` from.
- Task mode now performs preflight directory-awareness for mutation workflows and may reject `DONE` when required run/start verification has not succeeded.
- Session memory is isolated per project at `<project>/.gopi/session-memory.json`.
- Readable plan/task snapshots are exported to `<project>/.gopi/plan.md` and `<project>/.gopi/history.txt`.
- Web search is API-free and only uses approved sources such as Python docs, MDN, GitHub, Wikipedia, Reddit, and selected official docs.
- Only cleaned text is shown for web search results; raw HTML is never printed.
- Search actions are allowed only when online mode is enabled. Offline mode blocks all web searches.