from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

from monitor.capture import capture_screen
from monitor.executor import PlanExecutor
from monitor.models import RunSummary
from monitor.planner import StatelessPlanner


class ScreenMonitor:
    def __init__(
        self,
        *,
        planner: StatelessPlanner,
        executor: PlanExecutor,
        interval_seconds: float,
        max_iterations: int | None,
        artifacts_dir: Path,
        allow_control: bool,
        display: str | int = "main",
        iteration_callback: Callable[[dict], None] | None = None,
    ) -> None:
        self.planner = planner
        self.executor = executor
        self.interval_seconds = interval_seconds
        self.max_iterations = max_iterations
        self.artifacts_dir = artifacts_dir
        self.allow_control = allow_control
        self.display = display
        self.iteration_callback = iteration_callback

    def run(self, goal: str) -> RunSummary:
        started_at = time.time()
        artifacts: list[str] = []
        last_messages: list[str] = []
        iteration = 0

        while True:
            iteration += 1
            capture = capture_screen(display=self.display)
            state = {
                "iteration": iteration,
                "seconds_elapsed": round(time.time() - started_at, 1),
                "screen_size": {"width": capture.width, "height": capture.height},
                "saved_artifacts": artifacts[-5:],
                "last_results": last_messages[-5:],
                "control_enabled": self.allow_control,
                "display": capture.display,
            }

            plan = self.planner.plan(
                goal=goal,
                state=state,
                screenshot=capture.png_bytes,
                allow_control=self.allow_control,
            )
            if self.iteration_callback is not None:
                self.iteration_callback(
                    {
                        "iteration": iteration,
                        "display": capture.display,
                        "raw_responses": list(getattr(self.planner, "last_raw_responses", [])),
                        "parsed_plan": plan.model_dump(mode="json"),
                    }
                )
            executed = self.executor.execute(
                plan=plan,
                capture=capture,
                artifacts_dir=self.artifacts_dir,
                allow_control=self.allow_control,
            )

            artifacts.extend(str(path) for path in executed.artifact_paths)
            last_messages = executed.messages

            if executed.stop_reason is not None:
                return RunSummary(
                    success=bool(executed.success),
                    reason=executed.stop_reason,
                    iterations=iteration,
                    artifacts=artifacts,
                    last_status=plan.status,
                )

            if self.max_iterations is not None and iteration >= self.max_iterations:
                return RunSummary(
                    success=False,
                    reason="Reached the maximum iteration limit.",
                    iterations=iteration,
                    artifacts=artifacts,
                    last_status=plan.status,
                )

            sleep_for = (
                executed.requested_wait
                if executed.requested_wait is not None
                else self.interval_seconds
            )
            if sleep_for > 0:
                time.sleep(sleep_for)
