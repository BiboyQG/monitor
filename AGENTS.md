# AGENTS.md

## Scope

This file is the source of truth for agent-facing instructions in this repo.
Keep it aligned with the actual code, CLI, and README.

## Project Summary

`monitor` is a local Apple Silicon CLI for stateless screen monitoring and optional
computer control on macOS. It:

1. runs `mlx-vlm` behind an OpenAI-compatible API,
2. captures one monitored screen per iteration,
3. asks a VLM for a single-turn plan,
4. executes Agent-S-style actions such as `wait`, `notify`, `save_screenshot`,
   and optional control actions like `click`, `type`, `hotkey`, `scroll`, and `drag`.

The default model is `mlx-community/Qwen3-VL-8B-Instruct-4bit`.

## Environment

- Python: `3.12`
- Package manager and runner: `uv`
- Platform target: Apple Silicon macOS
- Runtime permissions: Screen Recording and Accessibility for the terminal app

Setup:

```bash
uv python install 3.12
uv sync
```

## Common Commands

Verify the environment:

```bash
uv run monitor doctor
```

Run the monitor:

```bash
uv run monitor run "Watch the Zoom meeting window. When an attendance QR code appears, save a screenshot immediately and notify me."
```

Start the model server explicitly:

```bash
uv run monitor server start
```

Run checks:

```bash
uv run ruff check .
uv run pytest
```

## Repository Map

- `src/monitor/cli.py`: Typer CLI entrypoint
- `src/monitor/monitor.py`: main monitor loop
- `src/monitor/planner.py`: planner prompt, parsing, and plan sanitization
- `src/monitor/executor.py`: action execution
- `src/monitor/capture.py`: display enumeration and screen capture
- `src/monitor/http_client.py`: OpenAI-compatible chat client
- `src/monitor/server.py`: local `mlx_vlm.server` lifecycle
- `src/monitor/agent_s/actions.py`: action capability guide
- `src/monitor/agent_s/grounding.py`: visual grounding for control actions
- `src/monitor/models.py`: Pydantic action and summary models
- `tests/`: unit tests and live smoke helpers

## Project Rules

1. Keep the monitor loop stateless.
   Each iteration should depend only on the current screenshot, user goal, and
   compact structured state. Do not introduce rolling chat memory between turns
   unless the project intentionally changes scope.

2. Keep planner, models, executor, and tests in sync.
   If you change an action contract or prompt format, update all affected layers
   together.

3. Prefer the small-model path by default.
   The default user experience should stay optimized for the fast 8B model unless
   there is a strong reason to change it.

4. Treat screenshot saving as deterministic evidence capture.
   `save_screenshot` should save the monitored screen exactly as captured unless
   the product direction changes intentionally.

5. Be conservative with desktop control.
   Control behavior should stay explicit, bounded, and easy to disable. Preserve
   the existing guardrails around `--no-control` and non-main-display monitoring.

6. Keep diffs small and local.
   Do not add new abstractions, services, or dependencies unless they clearly
   simplify the current design.

7. Do not commit local runtime artifacts.
   `.monitor/`, caches, generated metadata, and scratch screenshots should stay
   out of commits.

## Change Checklist

Before finishing a code change:

1. Run `uv run ruff check .`
2. Run `uv run pytest`
3. If CLI behavior changed, sanity-check the relevant help text or command path
4. Update `README.md` when user-facing behavior changes

## Notes for Agent Authors

- Use `uv run` for Python commands in this repo.
- Prefer `rg` for search.
- When changing prompts for small VLMs, favor simple plain-text protocols over
  brittle structured output requirements.
- If a behavior is model-facing and execution-facing, verify both the parse path
  and the runtime path.
