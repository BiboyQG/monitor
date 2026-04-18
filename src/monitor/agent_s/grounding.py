from __future__ import annotations

import re

from monitor.http_client import OpenAICompatClient
from monitor.models import GroundingPoint
from monitor.utils import extract_json_object


def parse_grounding_point_response(raw: str) -> GroundingPoint:
    try:
        return GroundingPoint.model_validate_json(extract_json_object(raw))
    except Exception:  # noqa: BLE001
        pass

    x_match = re.search(r'"?x"?\s*[:=]\s*(-?\d+)', raw, re.IGNORECASE)
    y_match = re.search(r'"?y"?\s*[:=]\s*(-?\d+)', raw, re.IGNORECASE)
    if x_match and y_match:
        return GroundingPoint(x=int(x_match.group(1)), y=int(y_match.group(1)))

    numbers = [int(value) for value in re.findall(r"-?\d+", raw)]
    if len(numbers) >= 2:
        return GroundingPoint(x=numbers[0], y=numbers[1])

    raise RuntimeError(f"Could not parse grounding coordinates from: {raw!r}")


class AgentSGrounder:
    def __init__(self, client: OpenAICompatClient) -> None:
        self.client = client

    def locate(
        self,
        *,
        screenshot: bytes,
        target: str,
        screen_width: int,
        screen_height: int,
    ) -> tuple[int, int]:
        prompt = f"""
You are the visual grounding part of Agent-S.

Task: identify the single best click point for the target description in the screenshot.

Target description:
{target}

Return JSON only with this exact shape:
{{"x": <integer pixel x>, "y": <integer pixel y>}}

Rules:
- Coordinates must be in screenshot pixel space.
- x must be between 0 and {screen_width - 1}.
- y must be between 0 and {screen_height - 1}.
- Choose the center of the best target when possible.
- If the target is not visible, still return your best guess based on the screenshot.
""".strip()
        message = self.client.vision_user_message(prompt, screenshot)
        raw = self.client.chat(
            [message],
            temperature=0.0,
            max_tokens=120,
        )
        point = parse_grounding_point_response(raw)
        x = min(max(point.x, 0), screen_width - 1)
        y = min(max(point.y, 0), screen_height - 1)
        return x, y
