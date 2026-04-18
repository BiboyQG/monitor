from __future__ import annotations

import json
import socket
import subprocess
import threading
import time
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from monitor.agent_s.grounding import AgentSGrounder
from monitor.capture import capture_screen
from monitor.config import (
    DEFAULT_API_KEY,
    DEFAULT_INTERVAL_SECONDS,
    DEFAULT_MAX_TOKENS,
    DEFAULT_MODEL,
    DEFAULT_PORT,
    DEFAULT_TEMPERATURE,
    api_base,
    runtime_root,
)
from monitor.executor import PlanExecutor
from monitor.http_client import OpenAICompatClient
from monitor.monitor import ScreenMonitor
from monitor.planner import StatelessPlanner
from monitor.runtime_checks import ensure_runtime_dependencies
from monitor.server import MlxVlmServerManager

FIXTURE_PATH = Path(__file__).with_name("live_smoke_page.html")
BROWSER_APP = "Google Chrome"


@dataclass(slots=True)
class SmokeStep:
    name: str
    goal: str
    expect_key: str
    expect_value: str


class StateStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state = {
            "pageReady": False,
            "buttonClicks": 0,
            "buttonStatus": "Button status: pending",
            "hotkeyStatus": "Hotkey status: pending",
            "inputStatus": "Typed text: pending",
            "typedText": "",
        }

    def replace(self, payload: dict) -> None:
        with self._lock:
            self._state.update(payload)

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self._state)


def build_handler(store: StateStore) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/":
                self._write_html(FIXTURE_PATH.read_text(encoding="utf-8"))
                return
            if self.path == "/api/state":
                self._write_json(store.snapshot())
                return
            self.send_error(HTTPStatus.NOT_FOUND)

        def do_POST(self) -> None:  # noqa: N802
            if self.path != "/api/state":
                self.send_error(HTTPStatus.NOT_FOUND)
                return

            content_length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(content_length)
            payload = json.loads(body.decode("utf-8"))
            if not isinstance(payload, dict):
                self.send_error(HTTPStatus.BAD_REQUEST)
                return
            store.replace(payload)
            self._write_json({"ok": True})

        def log_message(self, format: str, *args) -> None:  # noqa: A003
            del format, args

        def _write_html(self, body: str) -> None:
            encoded = body.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def _write_json(self, payload: dict) -> None:
            encoded = json.dumps(payload).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

    return Handler


def pick_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def wait_for_http(url: str, *, timeout: float) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urlopen(url, timeout=2.0) as response:
                if response.status == HTTPStatus.OK:
                    return
        except URLError:
            time.sleep(0.2)
    raise TimeoutError(f"Timed out waiting for {url}")


def read_state(url: str) -> dict:
    with urlopen(f"{url}/api/state", timeout=3.0) as response:
        return json.loads(response.read().decode("utf-8"))


def wait_for_state(url: str, *, predicate, timeout: float) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        state = read_state(url)
        if predicate(state):
            return state
        time.sleep(0.5)
    raise TimeoutError(f"Timed out waiting for state at {url}")


def open_browser(url: str) -> None:
    subprocess.run(
        [
            "open",
            "-a",
            BROWSER_APP,
            "--args",
            f"--app={url}",
            "--window-position=40,40",
            "--window-size=1700,1200",
        ],
        check=True,
    )
    time.sleep(2.0)
    focus_browser()


def fullscreen_browser() -> None:
    subprocess.run(
        [
            "osascript",
            "-e",
            'tell application "System Events" to keystroke "f" using {control down, command down}',
        ],
        check=True,
    )
    time.sleep(2.5)


def focus_browser() -> None:
    subprocess.run(
        [
            "osascript",
            "-e",
            f'tell application "{BROWSER_APP}" to activate',
        ],
        check=True,
    )


def save_capture(path: Path) -> None:
    capture = capture_screen()
    path.write_bytes(capture.png_bytes)


def run_monitor_goal(goal: str, *, artifacts_dir: Path) -> dict:
    client = OpenAICompatClient(
        api_base=api_base(port=DEFAULT_PORT),
        model=DEFAULT_MODEL,
        api_key=DEFAULT_API_KEY,
    )
    try:
        planner = StatelessPlanner(
            client,
            temperature=DEFAULT_TEMPERATURE,
            max_tokens=DEFAULT_MAX_TOKENS,
        )
        executor = PlanExecutor(AgentSGrounder(client))
        monitor = ScreenMonitor(
            planner=planner,
            executor=executor,
            interval_seconds=DEFAULT_INTERVAL_SECONDS,
            max_iterations=1,
            artifacts_dir=artifacts_dir,
            allow_control=True,
        )
        summary = monitor.run(goal)
    finally:
        client.close()
    return summary.model_dump(mode="json")


def main() -> None:
    ensure_runtime_dependencies()
    manager = MlxVlmServerManager(port=DEFAULT_PORT, model=DEFAULT_MODEL)
    manager.start(timeout=1800.0)

    run_dir = runtime_root() / "live-browser-smoke" / time.strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)

    store = StateStore()
    server = ThreadingHTTPServer(("127.0.0.1", pick_port()), build_handler(store))
    url = f"http://127.0.0.1:{server.server_address[1]}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    results: list[dict] = []
    try:
        wait_for_http(url, timeout=10.0)
        open_browser(url)
        wait_for_state(url, predicate=lambda state: bool(state.get("pageReady")), timeout=15.0)
        focus_browser()
        fullscreen_browser()
        wait_for_state(url, predicate=lambda state: bool(state.get("pageReady")), timeout=15.0)
        initial_shot = run_dir / "00-initial.png"
        save_capture(initial_shot)

        steps = [
            SmokeStep(
                name="click",
                goal=(
                    "In the front browser window on the Monitor Live Smoke page, "
                    "click the large green button labeled GREEN BUTTON exactly once, then stop."
                ),
                expect_key="buttonStatus",
                expect_value="Button status: clicked 1 time",
            ),
            SmokeStep(
                name="hotkey",
                goal=(
                    "In the front browser window on the Monitor Live Smoke page, "
                    "press Shift+H exactly once as a keyboard shortcut, then stop. "
                    "Do not click or type."
                ),
                expect_key="hotkeyStatus",
                expect_value="Hotkey status: detected Shift+H",
            ),
            SmokeStep(
                name="type",
                goal=(
                    "In the front browser window on the Monitor Live Smoke page, "
                    "type exactly MONITOR TYPE PASS into the large white input "
                    "box labeled INPUT BOX, then stop."
                ),
                expect_key="typedText",
                expect_value="MONITOR TYPE PASS",
            ),
        ]

        for index, step in enumerate(steps, start=1):
            focus_browser()
            before_state = read_state(url)
            before_path = run_dir / f"{index:02d}-{step.name}-before.png"
            after_path = run_dir / f"{index:02d}-{step.name}-after.png"
            save_capture(before_path)
            summary = run_monitor_goal(
                step.goal,
                artifacts_dir=run_dir / f"{index:02d}-{step.name}-artifacts",
            )
            step_result = {
                "step": step.name,
                "goal": step.goal,
                "before_state": before_state,
                "summary": summary,
                "before_screenshot": str(before_path),
                "after_screenshot": str(after_path),
            }
            try:
                after_state = wait_for_state(
                    url,
                    predicate=lambda state, key=step.expect_key, value=step.expect_value: (
                        state.get(key) == value
                    ),
                    timeout=20.0,
                )
                step_result["after_state"] = after_state
            except TimeoutError as exc:
                save_capture(after_path)
                step_result["after_state"] = read_state(url)
                step_result["error"] = str(exc)
                results.append(step_result)
                payload = json.dumps({"url": url, "results": results}, indent=2)
                (run_dir / "summary.json").write_text(payload, encoding="utf-8")
                raise
            save_capture(after_path)
            results.append(step_result)

        summary_path = run_dir / "summary.json"
        payload = json.dumps({"url": url, "results": results}, indent=2)
        summary_path.write_text(payload, encoding="utf-8")
        print(summary_path)
        print(payload)
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    main()
