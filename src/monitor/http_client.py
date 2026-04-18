from __future__ import annotations

import base64
from collections.abc import Callable
from io import BytesIO
from typing import TypeVar

import httpx
from PIL import Image

T = TypeVar("T")


class OpenAICompatClient:
    def __init__(
        self,
        api_base: str,
        model: str,
        api_key: str,
        timeout: float = 120.0,
    ) -> None:
        self.api_base = api_base.rstrip("/")
        self.model = model
        self.client = httpx.Client(
            timeout=timeout,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
        )

    def close(self) -> None:
        self.client.close()

    def _endpoint(self, path: str) -> str:
        return f"{self.api_base}/{path.lstrip('/')}"

    def _make_image_url(self, screenshot: bytes, *, max_dimension: int | None = None) -> str:
        payload = screenshot
        if max_dimension is not None:
            image = Image.open(BytesIO(screenshot))
            image.thumbnail((max_dimension, max_dimension), Image.Resampling.LANCZOS)
            buffer = BytesIO()
            image.save(buffer, format="PNG")
            payload = buffer.getvalue()
        encoded = base64.b64encode(payload).decode("ascii")
        return f"data:image/png;base64,{encoded}"

    def vision_user_message(
        self,
        prompt: str,
        screenshot: bytes,
        *,
        max_dimension: int | None = None,
    ) -> dict:
        return {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
                {
                    "type": "input_image",
                    "image_url": self._make_image_url(
                        screenshot,
                        max_dimension=max_dimension,
                    ),
                },
            ],
        }

    def chat(
        self,
        messages: list[dict],
        *,
        temperature: float,
        max_tokens: int,
    ) -> str:
        response = self.client.post(
            self._endpoint("chat/completions"),
            json={
                "model": self.model,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens,
                "stream": False,
            },
        )
        if response.is_error:
            detail = response.text.strip()
            message = (
                f"OpenAI-compatible API request failed with {response.status_code}: {detail}"
            )
            if response.status_code >= 500:
                message += (
                    " Check `.monitor/logs/mlx-vlm.log` and confirm "
                    "torch/torchvision are installed."
                )
            raise RuntimeError(message)
        payload = response.json()
        content = payload["choices"][0]["message"]["content"]
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            text_parts: list[str] = []
            for item in content:
                if isinstance(item, dict) and "text" in item:
                    text_parts.append(str(item["text"]))
            return "\n".join(text_parts)
        return str(content)

    def complete_json(
        self,
        messages: list[dict],
        *,
        temperature: float,
        max_tokens: int,
        parser: Callable[[str], T],
        retries: int = 3,
        correction_instruction: str | None = None,
        on_attempt: Callable[[str], None] | None = None,
    ) -> T:
        last_error: Exception | None = None
        working_messages = list(messages)
        for _ in range(retries):
            raw = self.chat(
                working_messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            if on_attempt is not None:
                on_attempt(raw)
            try:
                return parser(raw)
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                correction_text = (
                    correction_instruction
                    or "Return one corrected response in the requested format only."
                )
                working_messages.extend(
                    [
                        {
                            "role": "assistant",
                            "content": [{"type": "text", "text": raw}],
                        },
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "text",
                                    "text": (
                                        "Your previous reply was not valid. "
                                        f"{correction_text} "
                                        f"Validation error: {exc}"
                                    ),
                                }
                            ],
                        },
                    ]
                )
        raise RuntimeError(f"Could not parse model response: {last_error}")
