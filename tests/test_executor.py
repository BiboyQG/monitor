from io import BytesIO
from pathlib import Path

from PIL import Image

from monitor.capture import ScreenCapture
from monitor.executor import PlanExecutor
from monitor.models import Plan


class RaisingGrounder:
    def locate(self, **_: object) -> tuple[int, int]:
        raise AssertionError("save_screenshot should not require visual grounding")


def _fake_capture() -> ScreenCapture:
    image = Image.new("RGB", (120, 90), color="white")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    payload = buffer.getvalue()
    return ScreenCapture(
        image=image,
        png_bytes=payload,
        width=image.width,
        height=image.height,
        display="main",
    )


def test_save_screenshot_saves_monitored_screen_without_grounding(tmp_path: Path) -> None:
    executor = PlanExecutor(RaisingGrounder())
    capture = _fake_capture()
    plan = Plan.model_validate(
        {
            "goal_met": True,
            "status": "QR code detected.",
            "actions": [
                {"kind": "save_screenshot", "filename_hint": "qr"},
                {"kind": "done"},
            ],
        }
    )

    result = executor.execute(
        plan=plan,
        capture=capture,
        artifacts_dir=tmp_path,
        allow_control=False,
    )

    assert result.success is True
    assert len(result.artifact_paths) == 1
    assert result.artifact_paths[0].read_bytes() == capture.png_bytes
