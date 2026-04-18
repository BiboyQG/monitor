from monitor.utils import extract_json_object, sanitize_filename


def test_extract_json_object_from_thinking_text() -> None:
    raw = (
        '<think>looking</think>\n'
        '{"goal_met":false,"status":"wait","actions":[{"kind":"wait","seconds":5}]}'
    )
    parsed = extract_json_object(raw)
    assert parsed.startswith("{")
    assert parsed.endswith("}")


def test_sanitize_filename() -> None:
    assert sanitize_filename(" Zoom QR Code!! ") == "zoom-qr-code"
