from __future__ import annotations

from pathlib import Path

DEFAULT_MODEL = "mlx-community/Qwen3-VL-8B-Instruct-4bit"
LARGE_MODEL = "mlx-community/Qwen3.5-27B-4bit"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8080
DEFAULT_API_KEY = "not-needed"
DEFAULT_INTERVAL_SECONDS = 5.0
DEFAULT_MAX_TOKENS = 900
DEFAULT_TEMPERATURE = 0.2


def project_root() -> Path:
    return Path.cwd()


def runtime_root() -> Path:
    return project_root() / ".monitor"


def runtime_log_path() -> Path:
    return runtime_root() / "logs" / "mlx-vlm.log"


def runtime_pid_path() -> Path:
    return runtime_root() / "server.json"


def default_artifacts_dir() -> Path:
    return runtime_root() / "artifacts"


def api_base(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> str:
    return f"http://{host}:{port}/v1"


def health_url(host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> str:
    return f"http://{host}:{port}/health"
