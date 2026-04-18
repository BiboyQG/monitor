from __future__ import annotations

import re
import shlex
from ast import literal_eval

from monitor.agent_s.actions import render_action_guide
from monitor.http_client import OpenAICompatClient
from monitor.models import Plan
from monitor.utils import compact_json

PLAN_RESPONSE_GUIDE = """
If the requirement or trigger condition is NOT satisfied yet, reply with exactly one line:
NO: short reason

If the requirement or trigger condition IS satisfied, reply in this format:
YES: short status
ACTION wait seconds=5 rationale="why"
ACTION click target="visible element description" clicks=1 button=left
ACTION type target="optional visible element" text="text to enter" overwrite=false enter=false
ACTION hotkey keys='["command","l"]'
ACTION scroll target="visible element description" clicks=-200 shift=false
ACTION drag start_target="visible source" end_target="visible destination"
ACTION save_screenshot filename_hint="event"
ACTION notify title="monitor" message="short message"
ACTION done rationale="goal completed"
ACTION fail error_message="why it cannot proceed"

Important:
- Most YES replies should contain 1 to 3 ACTION lines.
- Never return more than 5 ACTION lines.
- Do not list every possible action kind.
- `save_screenshot` always saves the full monitored screen. Do not add crop arguments.
- Return plain text only, not JSON.
""".strip()

CONTROL_ACTION_KINDS = {"click", "type", "hotkey", "scroll", "drag"}


def _strip_action_prefix(line: str) -> str:
    cleaned = line.strip()
    cleaned = re.sub(r"^[\-\*\u2022]\s*", "", cleaned)
    cleaned = re.sub(r"^\d+\.\s*", "", cleaned)
    if cleaned.upper().startswith("ACTION:"):
        return cleaned[7:].strip()
    if cleaned.upper().startswith("ACTION "):
        return cleaned[6:].strip()
    return cleaned


def _looks_like_action_line(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if stripped.upper().startswith("ACTION"):
        return True
    if stripped.startswith(("-", "*")) or re.match(r"^\d+\.", stripped):
        return True
    cleaned = _strip_action_prefix(stripped)
    action_kinds = {
        "wait",
        "click",
        "type",
        "hotkey",
        "scroll",
        "drag",
        "save_screenshot",
        "notify",
        "done",
        "fail",
    }
    first = cleaned.split(maxsplit=1)[0].lower()
    return first in action_kinds


def _parse_scalar(value: str) -> object:
    lower = value.lower()
    if lower == "true":
        return True
    if lower == "false":
        return False
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    if re.fullmatch(r"-?\d+\.\d+", value):
        return float(value)
    if value.startswith(("[", "{", "(", '"', "'")):
        try:
            return literal_eval(value)
        except Exception:  # noqa: BLE001
            return value
    return value


def parse_action_line(line: str) -> dict:
    cleaned = _strip_action_prefix(line)
    if not cleaned:
        raise ValueError("Empty action line.")

    tokens = shlex.split(cleaned)
    if not tokens:
        raise ValueError("Action line did not contain tokens.")

    kind = tokens[0]
    action: dict[str, object] = {"kind": kind}

    if kind == "wait" and len(tokens) >= 2 and "=" not in tokens[1]:
        action["seconds"] = _parse_scalar(tokens[1])
        tokens = [tokens[0], *tokens[2:]]

    for token in tokens[1:]:
        if "=" not in token:
            if kind == "done":
                action["rationale"] = (
                    f"{action.get('rationale', '')} {token}".strip()
                )
            elif kind == "fail":
                action["error_message"] = (
                    f"{action.get('error_message', '')} {token}".strip()
                )
            elif kind == "notify":
                action["message"] = f"{action.get('message', '')} {token}".strip()
            continue
        key, value = token.split("=", 1)
        action[key] = _parse_scalar(value)

    return action


def _infer_goal_met(actions: list[dict]) -> bool:
    kinds = {str(action.get("kind", "")) for action in actions}
    if "done" in kinds:
        return True
    if "fail" in kinds or "wait" in kinds:
        return False
    return bool(kinds)


def parse_plan_response(raw: str) -> Plan:
    text = raw.strip()
    if not text:
        raise RuntimeError("Planner returned an empty response.")

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    action_lines = [line for line in lines if _looks_like_action_line(line)]
    protocol_candidates = [
        (index, line)
        for index, line in enumerate(lines)
        if re.match(r"^(NO|YES)\b[:\-\s]*", line, re.IGNORECASE)
    ]
    if not protocol_candidates:
        if action_lines:
            actions = [parse_action_line(line) for line in action_lines]
            return Plan(
                goal_met=_infer_goal_met(actions),
                status="Action requested.",
                actions=actions,
            )
        raise RuntimeError(f"Could not parse planner response: {raw!r}")

    protocol_index, first_line = protocol_candidates[-1]
    no_match = re.match(r"^NO\b[:\-\s]*(.*)$", first_line, re.IGNORECASE)
    if no_match:
        reason = no_match.group(1).strip() or "Requirement not met yet."
        return Plan(
            goal_met=False,
            status=reason,
            actions=[
                {
                    "kind": "wait",
                    "seconds": 5,
                    "rationale": reason,
                }
            ],
        )

    yes_match = re.match(r"^YES\b[:\-\s]*(.*)$", first_line, re.IGNORECASE)
    if yes_match:
        status = yes_match.group(1).strip() or "Requirement satisfied."
        actions = [
            parse_action_line(line)
            for line in lines[protocol_index + 1 :]
            if _looks_like_action_line(line)
        ]
        if not actions:
            raise RuntimeError("YES response did not include any ACTION lines.")
        return Plan(
            goal_met=_infer_goal_met(actions),
            status=status,
            actions=actions,
        )
    raise RuntimeError(f"Could not parse planner response: {raw!r}")


def sanitize_plan(plan: Plan, *, allow_control: bool) -> Plan:
    if allow_control:
        return plan

    safe_actions = [
        action
        for action in plan.actions
        if action.kind not in CONTROL_ACTION_KINDS
    ]
    if len(safe_actions) == len(plan.actions):
        return plan
    if safe_actions:
        return plan.model_copy(update={"actions": safe_actions})

    reason = "Control is disabled, so waiting instead of executing control actions."
    return Plan(
        goal_met=False,
        status=reason,
        actions=[
            {
                "kind": "wait",
                "seconds": 5,
                "rationale": reason,
            }
        ],
    )


class StatelessPlanner:
    def __init__(self, client: OpenAICompatClient, *, temperature: float, max_tokens: int) -> None:
        self.client = client
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.last_raw_responses: list[str] = []

    def plan(
        self,
        *,
        goal: str,
        state: dict,
        screenshot: bytes,
        allow_control: bool,
    ) -> Plan:
        raw_responses: list[str] = []
        prompt = f"""
{render_action_guide(allow_control)}

User goal:
{goal}

Structured state:
{compact_json(state)}

{PLAN_RESPONSE_GUIDE}
""".strip()
        try:
            plan = self.client.complete_json(
                [
                    self.client.vision_user_message(
                        prompt,
                        screenshot,
                        max_dimension=1280,
                    )
                ],
                temperature=self.temperature,
                max_tokens=self.max_tokens,
                parser=parse_plan_response,
                correction_instruction=(
                    "Use the required plain-text protocol. "
                    "If the requirement is not met, reply with `NO: short reason`. "
                    "If the requirement is met, reply with `YES: short status` followed by "
                    "`ACTION ...` lines only."
                ),
                on_attempt=raw_responses.append,
            )
        except RuntimeError:
            reason = "Planner response was not parseable, so continuing to wait."
            plan = Plan(
                goal_met=False,
                status=reason,
                actions=[
                    {
                        "kind": "wait",
                        "seconds": 5,
                        "rationale": reason,
                    }
                ],
            )
        self.last_raw_responses = raw_responses
        return sanitize_plan(plan, allow_control=allow_control)
