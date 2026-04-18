from io import BytesIO

import pytest
from PIL import Image

from monitor.capture import ScreenCapture, _stitch_captures, parse_display_selection


def _fake_capture(width: int, height: int, *, display: str) -> ScreenCapture:
    image = Image.new("RGB", (width, height), color="white")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return ScreenCapture(
        image=image,
        png_bytes=buffer.getvalue(),
        width=width,
        height=height,
        display=display,
    )


def test_parse_display_selection_accepts_main_all_and_index() -> None:
    assert parse_display_selection("main") == "main"
    assert parse_display_selection("all") == "all"
    assert parse_display_selection("2") == 2
    assert parse_display_selection(3) == 3


def test_parse_display_selection_rejects_invalid_value() -> None:
    with pytest.raises(ValueError):
        parse_display_selection("secondary")


def test_stitch_captures_combines_images_horizontally() -> None:
    stitched = _stitch_captures(
        [
            _fake_capture(100, 80, display="1"),
            _fake_capture(60, 120, display="2"),
        ]
    )

    assert stitched.width == 160
    assert stitched.height == 120
    assert stitched.display == "all"
