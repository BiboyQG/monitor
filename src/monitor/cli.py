from __future__ import annotations

import json
import platform
import sys
from pathlib import Path

import typer

from monitor.agent_s.grounding import AgentSGrounder
from monitor.capture import (
    ScreenCaptureError,
    capture_screen,
    list_displays,
    parse_display_selection,
)
from monitor.config import (
    DEFAULT_API_KEY,
    DEFAULT_HOST,
    DEFAULT_INTERVAL_SECONDS,
    DEFAULT_MAX_TOKENS,
    DEFAULT_MODEL,
    DEFAULT_PORT,
    DEFAULT_TEMPERATURE,
    LARGE_MODEL,
    api_base,
    default_artifacts_dir,
    runtime_log_path,
)
from monitor.executor import PlanExecutor
from monitor.http_client import OpenAICompatClient
from monitor.monitor import ScreenMonitor
from monitor.planner import StatelessPlanner
from monitor.runtime_checks import dependency_report, ensure_runtime_dependencies
from monitor.server import MlxVlmServerManager

app = typer.Typer(help="Stateless screen monitor powered by MLX and Agent-S-style tools.")
server_app = typer.Typer(help="Manage the local mlx_vlm OpenAI-compatible server.")
app.add_typer(server_app, name="server")


def _display_help() -> str:
    return "Capture `main`, `all`, or a positive display index such as `2`."


def _resolve_display(display: str) -> str | int:
    try:
        return parse_display_selection(display)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc


def _display_inventory() -> list[dict[str, object]]:
    return [
        {
            "index": display.index,
            "name": display.name,
            "width": display.width,
            "height": display.height,
            "is_main": display.is_main,
        }
        for display in list_displays()
    ]


def _echo_iteration_debug(payload: dict[str, object]) -> None:
    iteration = payload["iteration"]
    display = payload["display"]
    typer.echo(f"[iteration {iteration}] display={display}")

    raw_responses = payload.get("raw_responses", [])
    if isinstance(raw_responses, list) and raw_responses:
        for index, raw in enumerate(raw_responses, start=1):
            label = "raw_response" if len(raw_responses) == 1 else f"raw_response[{index}]"
            typer.echo(f"{label}:")
            typer.echo(str(raw))
    else:
        typer.echo("raw_response:")
        typer.echo("<none>")

    typer.echo("parsed_plan:")
    typer.echo(json.dumps(payload["parsed_plan"], indent=2))


@app.command()
def doctor(
    host: str = typer.Option(DEFAULT_HOST),
    port: int = typer.Option(DEFAULT_PORT),
    display: str = typer.Option("main", help=_display_help()),
) -> None:
    display_selection = _resolve_display(display)
    manager = MlxVlmServerManager(host=host, port=port, model=DEFAULT_MODEL)
    info = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "machine": platform.machine(),
        "server_health": manager.health(),
        "runtime_dependencies": dependency_report(),
        "selected_display": str(display_selection),
        "available_displays": _display_inventory(),
    }
    try:
        capture = capture_screen(display=display_selection)
    except ScreenCaptureError as exc:
        info["screen_capture_error"] = str(exc)
    else:
        info["screen_capture"] = {
            "width": capture.width,
            "height": capture.height,
            "bytes": len(capture.png_bytes),
            "display": capture.display,
        }
    typer.echo(json.dumps(info, indent=2))


@server_app.command("start")
def server_start(
    host: str = typer.Option(DEFAULT_HOST),
    port: int = typer.Option(DEFAULT_PORT),
    model: str = typer.Option(
        DEFAULT_MODEL,
        help=f"Model to load. Fast default: {DEFAULT_MODEL}. Large opt-in: {LARGE_MODEL}.",
    ),
) -> None:
    try:
        ensure_runtime_dependencies()
    except RuntimeError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    manager = MlxVlmServerManager(host=host, port=port, model=model)
    result = manager.start()
    typer.echo(json.dumps(result, indent=2))
    typer.echo(f"log_file={runtime_log_path()}")


@server_app.command("stop")
def server_stop(
    host: str = typer.Option(DEFAULT_HOST),
    port: int = typer.Option(DEFAULT_PORT),
) -> None:
    manager = MlxVlmServerManager(host=host, port=port, model=DEFAULT_MODEL)
    typer.echo(json.dumps(manager.stop(), indent=2))


@server_app.command("status")
def server_status(
    host: str = typer.Option(DEFAULT_HOST),
    port: int = typer.Option(DEFAULT_PORT),
) -> None:
    manager = MlxVlmServerManager(host=host, port=port, model=DEFAULT_MODEL)
    typer.echo(json.dumps(manager.status(), indent=2))


@app.command()
def run(
    goal: str = typer.Argument(..., help="Natural-language monitoring goal."),
    host: str = typer.Option(DEFAULT_HOST),
    port: int = typer.Option(DEFAULT_PORT),
    model: str = typer.Option(
        DEFAULT_MODEL,
        help=f"Model to use. Fast default: {DEFAULT_MODEL}. Large opt-in: {LARGE_MODEL}.",
    ),
    interval: float = typer.Option(DEFAULT_INTERVAL_SECONDS, min=0.0),
    max_iterations: int = typer.Option(0, min=0),
    allow_control: bool = typer.Option(True, "--control/--no-control"),
    auto_start_server: bool = typer.Option(True, "--auto-start-server/--no-auto-start-server"),
    artifacts_dir: Path = typer.Option(default_artifacts_dir()),
    temperature: float = typer.Option(DEFAULT_TEMPERATURE),
    max_tokens: int = typer.Option(DEFAULT_MAX_TOKENS, min=128),
    display: str = typer.Option("main", help=_display_help()),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        help="Print the raw VLM response and parsed plan for each iteration.",
    ),
) -> None:
    display_selection = _resolve_display(display)
    if allow_control and display_selection not in {"main", 1}:
        typer.echo(
            "Mouse and keyboard control are only supported with `--display main` "
            "(or `--display 1`) right now. Use `--no-control` for `--display all` "
            "or secondary displays.",
            err=True,
        )
        raise typer.Exit(code=1)
    try:
        ensure_runtime_dependencies()
    except RuntimeError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    manager = MlxVlmServerManager(host=host, port=port, model=model)
    health = manager.health()
    if auto_start_server:
        if health is None or health.get("loaded_model") != model:
            manager.start()
    elif health is None:
        raise typer.Exit(
            code=1,
        )
    elif health.get("loaded_model") != model:
        typer.echo(
            "A different model is loaded on the running server. "
            f"Loaded: {health.get('loaded_model')}. Requested: {model}. "
            "Restart the server with the desired model or enable auto-start.",
            err=True,
        )
        raise typer.Exit(code=1)

    client = OpenAICompatClient(
        api_base=api_base(host, port),
        model=model,
        api_key=DEFAULT_API_KEY,
    )
    try:
        planner = StatelessPlanner(client, temperature=temperature, max_tokens=max_tokens)
        grounder = AgentSGrounder(client)
        executor = PlanExecutor(grounder)
        monitor = ScreenMonitor(
            planner=planner,
            executor=executor,
            interval_seconds=interval,
            max_iterations=max_iterations or None,
            artifacts_dir=artifacts_dir,
            allow_control=allow_control,
            display=display_selection,
            iteration_callback=_echo_iteration_debug if verbose else None,
        )
        summary = monitor.run(goal)
    except ScreenCaptureError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(code=1) from exc
    finally:
        client.close()

    typer.echo(summary.model_dump_json(indent=2))
