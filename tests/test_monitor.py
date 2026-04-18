from io import BytesIO
from pathlib import Path

from PIL import Image

import monitor.monitor as monitor_module
from monitor.capture import ScreenCapture
from monitor.executor import PlanExecutor
from monitor.models import Plan
from monitor.monitor import ScreenMonitor


class DummyPlanner:
    def __init__(self) -> None:
        self.last_raw_responses = [
            (
                "YES: attendance QR code detected\n"
                'ACTION save_screenshot filename_hint="qr"\n'
                "ACTION done"
            )
        ]

    def plan(self, **_: object) -> Plan:
        return Plan.model_validate(
            {
                "goal_met": True,
                "status": "QR code detected.",
                "actions": [
                    {
                        "kind": "save_screenshot",
                        "filename_hint": "qr",
                    },
                    {"kind": "done"},
                ],
            }
        )


class DummyGrounder:
    def locate(self, **_: object) -> tuple[int, int]:
        return (50, 40)


def _fake_capture(*, display: str = "main") -> ScreenCapture:
    image = Image.new("RGB", (100, 80), color="white")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return ScreenCapture(
        image=image,
        png_bytes=buffer.getvalue(),
        width=image.width,
        height=image.height,
        display=display,
    )


def test_monitor_run_saves_artifact(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(monitor_module, "capture_screen", _fake_capture)
    runner = ScreenMonitor(
        planner=DummyPlanner(),
        executor=PlanExecutor(DummyGrounder()),
        interval_seconds=0,
        max_iterations=1,
        artifacts_dir=tmp_path,
        allow_control=False,
    )

    summary = runner.run("Watch for a QR code.")

    assert summary.success is True
    assert len(summary.artifacts) == 1
    assert Path(summary.artifacts[0]).exists()


def test_monitor_iteration_callback_receives_raw_response_and_display(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.setattr(monitor_module, "capture_screen", _fake_capture)
    planner = DummyPlanner()
    events: list[dict] = []
    runner = ScreenMonitor(
        planner=planner,
        executor=PlanExecutor(DummyGrounder()),
        interval_seconds=0,
        max_iterations=1,
        artifacts_dir=tmp_path,
        allow_control=False,
        iteration_callback=events.append,
    )

    runner.run("Watch for a QR code.")

    assert len(events) == 1
    assert events[0]["display"] == "main"
    assert events[0]["raw_responses"] == planner.last_raw_responses
    assert events[0]["parsed_plan"]["goal_met"] is True
