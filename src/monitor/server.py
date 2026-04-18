from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import httpx

from monitor.config import (
    DEFAULT_HOST,
    DEFAULT_MODEL,
    DEFAULT_PORT,
    health_url,
    runtime_log_path,
    runtime_pid_path,
    runtime_root,
)


class MlxVlmServerManager:
    def __init__(
        self,
        *,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        model: str = DEFAULT_MODEL,
    ) -> None:
        self.host = host
        self.port = port
        self.model = model

    def start(self, *, timeout: float = 900.0) -> dict:
        healthy = self.health()
        if healthy is not None:
            loaded_model = healthy.get("loaded_model")
            if loaded_model == self.model:
                return {"status": "already_running", "health": healthy}
            if runtime_pid_path().exists():
                self.stop()
                self.wait_until_stopped(timeout=120.0)
            else:
                raise RuntimeError(
                    "A different mlx_vlm server is already running on this port. "
                    f"Loaded model: {loaded_model}. Requested model: {self.model}. "
                    "Stop the existing server first or start monitor on another port."
                )

        runtime_root().mkdir(parents=True, exist_ok=True)
        runtime_log_path().parent.mkdir(parents=True, exist_ok=True)

        with runtime_log_path().open("ab") as log_file:
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "mlx_vlm.server",
                    "--host",
                    self.host,
                    "--port",
                    str(self.port),
                    "--model",
                    self.model,
                ],
                cwd=Path.cwd(),
                stdout=log_file,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

        runtime_pid_path().write_text(
            json.dumps(
                {
                    "pid": process.pid,
                    "host": self.host,
                    "port": self.port,
                    "model": self.model,
                },
                indent=2,
            )
        )
        return self.wait_until_healthy(timeout=timeout)

    def stop(self) -> dict:
        if not runtime_pid_path().exists():
            return {"status": "not_running"}

        payload = json.loads(runtime_pid_path().read_text())
        pid = int(payload["pid"])
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass

        runtime_pid_path().unlink(missing_ok=True)
        self.wait_until_stopped(timeout=120.0, pid=pid)
        return {"status": "stopped", "pid": pid}

    def status(self) -> dict:
        healthy = self.health()
        if healthy is not None:
            return {"running": True, "health": healthy}

        if runtime_pid_path().exists():
            payload = json.loads(runtime_pid_path().read_text())
            if self._pid_alive(int(payload["pid"])):
                return {"running": False, "starting": True, "process": payload}
            return {"running": False, "stale_pid": payload}

        return {"running": False}

    def health(self) -> dict | None:
        try:
            response = httpx.get(health_url(self.host, self.port), timeout=5.0)
            response.raise_for_status()
            return response.json()
        except Exception:  # noqa: BLE001
            return None

    def wait_until_healthy(self, *, timeout: float) -> dict:
        deadline = time.time() + timeout
        while time.time() < deadline:
            last_health = self.health()
            if (
                last_health is not None
                and last_health.get("loaded_model") == self.model
            ):
                return {"status": "started", "health": last_health}
            time.sleep(2.0)
        message = (
            "mlx_vlm server did not become healthy within "
            f"{timeout:.0f}s. Check {runtime_log_path()}."
        )
        raise TimeoutError(message)

    def wait_until_stopped(self, *, timeout: float, pid: int | None = None) -> None:
        deadline = time.time() + timeout
        while time.time() < deadline:
            health = self.health()
            pid_alive = self._pid_alive(pid) if pid is not None else False
            if health is None and not pid_alive:
                return
            time.sleep(1.0)
        raise TimeoutError(
            "mlx_vlm server did not stop cleanly within "
            f"{timeout:.0f}s. Check {runtime_log_path()}."
        )

    def _pid_alive(self, pid: int) -> bool:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True
