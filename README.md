# monitor

`monitor` is a local Apple Silicon CLI that:

1. runs `mlx-vlm` as an OpenAI-compatible API server,
2. watches the current screen in a fresh single-turn loop,
3. uses an Agent-S-style action layer for mouse, keyboard, scrolling, drag, notifications, and screenshots.

The default model is `mlx-community/Qwen3-VL-8B-Instruct-4bit`.

## Requirements

- Apple Silicon Mac
- macOS with Screen Recording and Accessibility permissions enabled for your terminal
- `uv`
- enough unified memory for the selected model

## Quickstart

```bash
uv python install 3.12
uv sync
```

`uv sync` also installs `torch` and `torchvision`, which are needed by the
Qwen-family processors used by `mlx-vlm`.

Then grant macOS permissions to the terminal app you will use to run `monitor`:

1. Open `System Settings -> Privacy & Security -> Screen Recording`
2. Enable your terminal app
3. Open `System Settings -> Privacy & Security -> Accessibility`
4. Enable your terminal app

If you change either permission while the terminal is already open, quit and reopen
that terminal before continuing.

Verify the local environment and capture path:

```bash
uv run monitor doctor
```

## Run the Monitor

The simplest path is to run the monitor directly. By default, `monitor run`
auto-starts the local `mlx-vlm` server if needed.

```bash
uv run monitor run "Watch the Zoom meeting window. When an attendance QR code appears, save a screenshot immediately and notify me."
```

The first run may take a while because it can download the model and warm up the
local server.

Useful variants:

```bash
uv run monitor run "..." --no-control
uv run monitor run "..." --display 2 --no-control
uv run monitor run "..." --display all --no-control
uv run monitor run "..." --interval 10 --max-iterations 600
uv run monitor run "..." --artifacts-dir artifacts/zoom
uv run monitor run "..." --verbose
```

Use the larger 27B model only when you want the extra quality and can tolerate
the latency:

```bash
uv run monitor run "..." --model mlx-community/Qwen3.5-27B-4bit
```

## Manage the Local Model Server

These commands are optional. They are useful when you want to warm the model up
before starting a monitor loop, switch models explicitly, or inspect server health.

This downloads the model the first time if it is not already cached:

```bash
uv run monitor server start
```

Use the larger 27B model only when you want the extra quality and can tolerate
the latency:

```bash
uv run monitor server start --model mlx-community/Qwen3.5-27B-4bit
```

Check status:

```bash
uv run monitor server status
```

Stop it:

```bash
uv run monitor server stop
```

`monitor` keeps every planner call stateless. Each loop sends only:

- the current screenshot,
- the user goal,
- a compact structured state snapshot,
- the available Agent-S-style actions.

No rolling chat history is preserved between iterations.

## Notes

- The default local API base is `http://127.0.0.1:8080/v1`.
- `monitor run` auto-starts the selected model server by default.
- `--display` accepts `main`, `all`, or a positive display index such as `2`.
- `--display all` stitches the active display captures horizontally into one composite image.
- Mouse and keyboard control are only supported with `--display main` (or `--display 1`) right now.
- Saved screenshots go to `.monitor/artifacts/` by default.
- Server logs and PID metadata are stored under `.monitor/`.
- `save_screenshot` saves the monitored screen exactly as captured.
