# Plan: Gopi-Ai Enhancement - Interactive TUI, Agent Web Search, Integrated Workflow

## TL;DR
Transform Gopi-Ai into an interactive terminal experience with planning/execution integration. Build a Textual-based TUI with side-by-side panels (input, output, history), add **API-free, source-allowlisted web search as an agent-callable tool** (agents decide when to search), enable model switching via menu, and create a unified workflow where users plan in chat mode and execute plans in task mode. Web fetches are logged to terminal for debugging.

---

## Steps

### Phase 1: Core Architecture Refactor

**1.1 Create new TUI framework foundation** *(parallel with 1.2)*
- Build `ui/tui_app.py` - main Textual application
- Create `ui/screens.py` - defines screens (MainScreen with three panels: input, output, history)
- Build `ui/panels.py` - reusable panel components (InputPanel, OutputPanel, HistoryPanel)
- Extend `context.py` to include:
  - `current_plan: str` (tracks the active plan from chat)
  - `task_history: List[Dict]` (stores task execution records with input/output)
  - `current_model: str` (selected model)
- Update `memory_manager.py` to persist `current_plan` and `task_history` in session JSON

**Reference**: Current CLI uses `input()` and `print()` — replace with Textual event-driven model while keeping agent logic unchanged.

**1.2 Web search as an agent tool** *(parallel with 1.1)*
- Create `tools/web_search.js` or `tools/web_search.py` helper that uses `curl`/HTTP fetch to request pages directly
- Implement search/discovery through an allowlist of trusted sources and queryable endpoints
- Suggested sources:
  - Wikipedia
  - GitHub
  - MDN
  - official language/framework docs (Python, Node.js, React, Ollama, Microsoft, etc.)
  - Reddit when the user wants community/field reports, but rank it below official docs
- Add local result caching (10 mins) to avoid redundant fetches
- Return only cleaned documents/snippets to the agent so it never has to parse tags itself
- Update default system prompt in `context.py` to inform agents: *"You have access to web search via SEARCH: <query> action. Use it when you need current information, docs, or online research. Results are provided as cleaned text from approved sources in terminal for debugging."*

**Key difference from 1.1**: Web search is now a **tool the agent calls**, not a user-triggered feature. Agents decide when to search based on their reasoning.

### Phase 2: Model Selection & Persistent State

**2.1 Interactive model selector**
- Create `ui/model_selector.py` - show available models in a menu
- Add `select_model()` function that displays list + allows filtering
- Integrate into main loop: `model:` command to trigger selector
- Store selected model in `context.current_model`
- Auto-apply selected model to next chat/task action

**2.2 Unified model state management**
- Update `router.py`: add `get_model_with_override(task_type, override_model=None)` to respect user selection
- Modify `agent.py` and `ollama_client.py` to use overridden model if `context.current_model` is set

### Phase 2A: Web Search Integration in Agent Loop

**2A.1 Extend agent action extraction** *(depends on 1.2)*
- Update `extract_single_action()` in [agent.py](agent.py) to recognize `SEARCH: <query>` as valid action (alongside READ/WRITE/RUN/DONE)
- When agent outputs `SEARCH: <query>`, parse it and call the local web helper
- Format results and **log to terminal** (debug visibility): `[SEARCH] Query: {query}\n[RESULTS]\n{formatted_results}`
- Push cleaned search results into the agent's history context so next iteration uses those results

**2A.2 Chat mode search capability**
- Chat mode agents can also trigger searches if they decide info is needed
- After search, continue conversation with results included in history

**2A.3 Task mode search during execution**
- Task execution loop can pause, search, and resume with results
- Useful for researching APIs, environment setup, troubleshooting during execution

### Phase 3: Plan/Execution Integration

**3.1 Plan storage in context**
- Enhance `run_chat()` to extract plans from responses (detect "PLAN:" labels)
- Store extracted plan in `context.current_plan`
- Display current plan in a dedicated panel in TUI

**3.2 'Execute this plan' workflow**
- Add reserved command in task mode: `execute` (runs `context.current_plan` through task execution)
- Modify `run_task()` to accept optional `plan_text` parameter
- When plan is executed: inject plan into system prompt context for agent
- After execution: store result in `context.task_history` with timestamp, input, output, model used

**3.3 Task history & replay**
- Add `history` command in task mode to show past task executions (date, task, status)
- Add `replay <index>` command to re-execute task at that index
- Implement `summarize_task_execution()` to create readable replay output

### Phase 4: Textual TUI Implementation

**4.1 Main app structure** *(depends on 1.1, 2.1, 3.1)*
- Create multi-panel layout:
  - **Top panel** (20% height): Current plan/status display + model indicator
  - **Middle panel** (50% height): Chat/task output scrollable (shows agent reasoning, searches, results, commands)
  - **Bottom left panel** (30% width): Input field (chat/task prompts)
  - **Bottom right panel** (20% width): Quick command palette (model, history, help)
- Wire TUI controls to existing `run_chat()` and `run_task()` functions
- Replace entire Gopi.py main loop with Textual app

**4.2 Keyboard shortcuts**:
- `Ctrl+M` - open model selector
- `Ctrl+P` - show current plan
- `Ctrl+H` - show task history
- `Ctrl+E` - execute current plan
- `Tab` - cycle between panels
- *(Web searches are agent-driven, visible in output panel for debugging)*

**4.3 Async streaming** *(polish)*
- Use Textual workers to run model calls non-blocking
- Stream output to OutputPanel in real-time (one token at a time if possible)
- Show "thinking..." spinner during model execution

### Phase 5: Integration & Polish

**5.1 Context preservation**
- Ensure session memory saves: plan, task_history, current_model
- Load all state on startup
- Test session persistence across app restarts

**5.2 Error handling**
- Graceful fallback if DuckDuckGo times out
- Model selector handles Ollama connection errors
- TUI continues to function if Ollama is slow

**5.3 Documentation**
- Update README.md with new commands: `model`, `execute`, `history`, `replay`
- Document web search: agents autonomously trigger `SEARCH: <query>` actions, results visible in terminal for debugging
- Add TUI keybindings reference

---

## Relevant Files

- Current main: [Gopi.py](Gopi.py) — replace with TUI app
- Agent logic: [agent.py](agent.py) — keep mostly unchanged, integrate with TUI
- Context: [context.py](context.py) — extend with `current_plan`, `task_history`, `current_model`
- Memory: [memory_manager.py](memory_manager.py) — persist new state fields
- Router: [router.py](router.py) — add model override support
- Ollama client: [ollama_client.py](ollama_client.py) — no major changes needed

**Files to create:**
- `ui/tui_app.py` — main Textual application entry point
- `ui/screens.py` — screen definitions
- `ui/panels.py` — reusable panel components
- `ui/model_selector.py` — model selection UI
- `tools/web_search.py` — DuckDuckGo integration
- `ui/__init__.py` — package init

---

## Verification

1. **TUI Layout Test**: Launch app, verify four-panel layout renders correctly with demo text
2. **Model Selection**: Press Ctrl+M, confirm all available models listed and selectable
3. **Agent Web Search**: In chat/task mode, ask agent something requiring research ("What's the latest Node.js version?"). Verify agent autonomously outputs `SEARCH: <query>`, terminal shows `[SEARCH]` results, agent uses results in response
4. **Plan/Execute Flow**: Chat to create plan, see it captured in top panel, run `execute` in task mode, verify execution
5. **Task History**: Run 3 tasks, press Ctrl+H, verify all appear with dates/inputs/outputs
6. **Replay**: Run `replay 0`, confirm first task re-executes with same inputs
7. **Session Persistence**: Close app, restart, verify plan + history + model selection + search cache still there
8. **Web Search in Task Mode**: Set a task requiring research (e.g., "Set up Python 3.12 on this machine"). Verify agent searches mid-task if needed
9. **Fallback Behavior**: Stop Ollama, verify TUI shows error gracefully and recovers when Ollama restarts
10. **Search Cache**: Repeat same search query, verify it returns cached result (no network call)

---

## Decisions

- **Web search is agent-driven**: Agents decide when to search based on prompt keywords + reasoning; not user-triggered. Results logged to terminal for debugging.
- **Source allowlist**: Prefer Wikipedia, GitHub, MDN, official docs, and Reddit only when community context is useful. Keep a trust ranking so official docs outrank community sources.
- **API-free fetch pipeline**: Use curl/HTTP + HTML stripping, no search APIs or keys.
- **Textual over Rich**: More interactive (event-driven), better for multi-panel async UX.
- **Integrated workflow (not separate plan mode)**: Users plan in chat, execute in task — cleaner mental model.
- **Menu-based model selector**: Better UX than typing; shows all options at once.
- **Task history stored in context**: Bounded (last 20) to prevent memory bloat.
- **SEARCH: action alongside READ/WRITE/RUN**: Web search treated as first-class agent tool, visible for debugging.

---

## Further Considerations

1. **Performance**: Textual rendering + model calls can block. Use workers for async model execution to keep UI responsive.
   - **Recommendation**: Implement Textual workers in Phase 4.3 to prevent UI freezing during model calls.

2. **Search Cost**: DuckDuckGo is free but may rate-limit on heavy use. Local cache (10 min) helps. If needed, add exponential backoff retry logic.
   - **Recommendation**: Monitor performance; upgrade if user reports slowness.

3. **Future: Web UI**: This TUI foundation can later be wrapped with FastAPI + web UI, sharing the same agent/router/search logic.
   - **Recommendation**: Keep agent logic pure (no Textual/UI dependencies) for easy porting.

4. **Output Streaming**: Token-by-token streaming would improve UX during search but adds complexity.
   - **Recommendation**: Implement in Phase 4.3 polish only if needed.
