from __future__ import annotations

import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

import pyautogui

from monitor.agent_s.grounding import AgentSGrounder
from monitor.capture import ScreenCapture
from monitor.models import (
    Action,
    ClickAction,
    DoneAction,
    DragAction,
    FailAction,
    HotkeyAction,
    NotifyAction,
    Plan,
    SaveScreenshotAction,
    ScrollAction,
    TypeAction,
    WaitAction,
)
from monitor.utils import sanitize_filename, utc_timestamp


@dataclass(slots=True)
class ExecutionResult:
    messages: list[str] = field(default_factory=list)
    artifact_paths: list[Path] = field(default_factory=list)
    success: bool | None = None
    stop_reason: str | None = None
    requested_wait: float | None = None


class PlanExecutor:
    def __init__(self, grounder: AgentSGrounder) -> None:
        self.grounder = grounder

    def execute(
        self,
        *,
        plan: Plan,
        capture: ScreenCapture,
        artifacts_dir: Path,
        allow_control: bool,
    ) -> ExecutionResult:
        result = ExecutionResult(messages=[plan.status])
        artifacts_dir.mkdir(parents=True, exist_ok=True)

        for action in plan.actions:
            if isinstance(action, WaitAction):
                result.requested_wait = action.seconds
                result.messages.append(f"wait {action.seconds}s")
                continue

            if isinstance(action, SaveScreenshotAction):
                saved = self._save_screenshot(action, capture, artifacts_dir)
                result.artifact_paths.append(saved)
                result.messages.append(f"saved {saved}")
                continue

            if isinstance(action, NotifyAction):
                self._notify(action.title, action.message)
                result.messages.append(f"notified {action.title}")
                continue

            if isinstance(action, DoneAction):
                result.success = True
                result.stop_reason = action.rationale or plan.status
                result.messages.append("done")
                break

            if isinstance(action, FailAction):
                result.success = False
                result.stop_reason = action.error_message or action.rationale or plan.status
                result.messages.append("fail")
                break

            self._require_control(allow_control, action)
            self._run_control_action(action, capture)

        if result.stop_reason is None and plan.goal_met:
            result.success = True
            result.stop_reason = plan.status

        return result

    def _require_control(self, allow_control: bool, action: Action) -> None:
        if not allow_control:
            raise RuntimeError(f"Control action {action.kind} requested while control is disabled.")

    def _run_control_action(self, action: Action, capture: ScreenCapture) -> None:
        if isinstance(action, ClickAction):
            x, y = self._locate(capture, action.target)
            pyautogui.click(x=x, y=y, clicks=action.clicks, button=action.button)
            time.sleep(0.7)
            return

        if isinstance(action, TypeAction):
            if action.target:
                x, y = self._locate(capture, action.target)
                pyautogui.click(x=x, y=y)
                time.sleep(0.3)
            if action.overwrite:
                pyautogui.hotkey("command", "a")
                pyautogui.press("backspace")
                time.sleep(0.1)
            self._paste_text(action.text)
            if action.enter:
                pyautogui.press("enter")
            time.sleep(0.5)
            return

        if isinstance(action, HotkeyAction):
            pyautogui.hotkey(*action.keys)
            time.sleep(0.5)
            return

        if isinstance(action, ScrollAction):
            x, y = self._locate(capture, action.target)
            pyautogui.moveTo(x, y)
            if action.shift:
                pyautogui.keyDown("shift")
            pyautogui.scroll(action.clicks)
            if action.shift:
                pyautogui.keyUp("shift")
            time.sleep(0.5)
            return

        if isinstance(action, DragAction):
            x1, y1 = self._locate(capture, action.start_target)
            x2, y2 = self._locate(capture, action.end_target)
            pyautogui.moveTo(x1, y1)
            pyautogui.dragTo(x2, y2, duration=0.8, button="left")
            time.sleep(0.6)
            return

        raise TypeError(f"Unsupported action type: {type(action)!r}")

    def _locate(self, capture: ScreenCapture, target: str) -> tuple[int, int]:
        return self.grounder.locate(
            screenshot=capture.png_bytes,
            target=target,
            screen_width=capture.width,
            screen_height=capture.height,
        )

    def _save_screenshot(
        self,
        action: SaveScreenshotAction,
        capture: ScreenCapture,
        artifacts_dir: Path,
    ) -> Path:
        stem = sanitize_filename(action.filename_hint)
        path = artifacts_dir / f"{utc_timestamp()}-{stem}.png"
        path.write_bytes(capture.png_bytes)
        return path

    def _paste_text(self, text: str) -> None:
        original = subprocess.run(["pbpaste"], check=True, capture_output=True).stdout
        try:
            subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True)
            pyautogui.hotkey("command", "v")
        finally:
            subprocess.run(["pbcopy"], input=original, check=True)

    def _notify(self, title: str, message: str) -> None:
        script = (
            f'display notification "{self._escape_applescript(message)}" '
            f'with title "{self._escape_applescript(title)}"'
        )
        subprocess.run(["osascript", "-e", script], check=True)

    def _escape_applescript(self, value: str) -> str:
        return value.replace("\\", "\\\\").replace('"', '\\"')
