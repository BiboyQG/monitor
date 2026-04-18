from __future__ import annotations

import json
import re
import subprocess
import tempfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from PIL import Image


class ScreenCaptureError(RuntimeError):
    pass


@dataclass(slots=True)
class DisplayInfo:
    index: int
    name: str
    width: int | None
    height: int | None
    is_main: bool


@dataclass(slots=True)
class ScreenCapture:
    image: Image.Image
    png_bytes: bytes
    width: int
    height: int
    display: str


def parse_display_selection(value: str | int) -> str | int:
    if isinstance(value, int):
        if value < 1:
            raise ValueError("Display index must be at least 1.")
        return value

    cleaned = value.strip().lower()
    if cleaned in {"main", "all"}:
        return cleaned
    if re.fullmatch(r"[1-9]\d*", cleaned):
        return int(cleaned)
    raise ValueError("Display must be `main`, `all`, or a positive display index.")


def list_displays() -> list[DisplayInfo]:
    try:
        result = subprocess.run(
            ["system_profiler", "-json", "SPDisplaysDataType"],
            check=True,
            capture_output=True,
            text=True,
        )
        payload = json.loads(result.stdout)
    except Exception:  # noqa: BLE001
        return [
            DisplayInfo(
                index=1,
                name="Main Display",
                width=None,
                height=None,
                is_main=True,
            )
        ]

    displays: list[DisplayInfo] = []
    for gpu in payload.get("SPDisplaysDataType", []):
        for display in gpu.get("spdisplays_ndrvs", []):
            match = re.search(
                r"(\d+)\s*x\s*(\d+)",
                str(display.get("_spdisplays_pixels", "")),
            )
            width = int(match.group(1)) if match else None
            height = int(match.group(2)) if match else None
            displays.append(
                DisplayInfo(
                    index=len(displays) + 1,
                    name=str(display.get("_name", f"Display {len(displays) + 1}")),
                    width=width,
                    height=height,
                    is_main=display.get("spdisplays_main") == "spdisplays_yes",
                )
            )

    if displays:
        return displays

    return [
        DisplayInfo(
            index=1,
            name="Main Display",
            width=None,
            height=None,
            is_main=True,
        )
    ]


def _load_capture(path: Path, *, display: str) -> ScreenCapture:
    png_bytes = path.read_bytes()
    image = Image.open(BytesIO(png_bytes)).convert("RGB")
    return ScreenCapture(
        image=image,
        png_bytes=png_bytes,
        width=image.width,
        height=image.height,
        display=display,
    )


def _capture_with_flags(*flags: str, display: str) -> ScreenCapture:
    with tempfile.TemporaryDirectory() as tmpdir:
        path = Path(tmpdir) / "capture.png"
        try:
            subprocess.run(
                ["screencapture", "-x", *flags, str(path)],
                check=True,
                capture_output=True,
            )
        except subprocess.CalledProcessError as exc:
            detail = exc.stderr.decode("utf-8", errors="ignore").strip()
            message = (
                f"Could not capture display `{display}`. "
                f"screencapture failed: {detail or exc}"
            )
            raise ScreenCaptureError(message) from exc

        if not path.exists():
            raise ScreenCaptureError(f"Capture for display `{display}` did not produce an image.")
        return _load_capture(path, display=display)


def _stitch_captures(captures: list[ScreenCapture]) -> ScreenCapture:
    if not captures:
        raise ScreenCaptureError("No displays were available to stitch for `all` capture.")

    total_width = sum(capture.width for capture in captures)
    max_height = max(capture.height for capture in captures)
    canvas = Image.new("RGB", (total_width, max_height), color="black")

    x_offset = 0
    for capture in captures:
        canvas.paste(capture.image, (x_offset, 0))
        x_offset += capture.width

    buffer = BytesIO()
    canvas.save(buffer, format="PNG")
    payload = buffer.getvalue()
    return ScreenCapture(
        image=canvas,
        png_bytes=payload,
        width=canvas.width,
        height=canvas.height,
        display="all",
    )


def capture_screen(display: str | int = "main") -> ScreenCapture:
    selection = parse_display_selection(display)

    try:
        if selection == "main":
            return _capture_with_flags("-m", display="main")
        if selection == "all":
            captures = [
                _capture_with_flags(f"-D{info.index}", display=str(info.index))
                for info in list_displays()
            ]
            return _stitch_captures(captures)
        return _capture_with_flags(f"-D{selection}", display=str(selection))
    except Exception as exc:  # noqa: BLE001
        if isinstance(exc, ScreenCaptureError):
            raise
        raise ScreenCaptureError(
            "Could not capture the current screen. Check Screen Recording permission "
            "for the terminal and make sure a desktop session is available."
        ) from exc
