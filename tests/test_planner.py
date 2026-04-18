from monitor.models import Plan
from monitor.planner import StatelessPlanner, parse_plan_response, sanitize_plan


def test_parse_plan_response_accepts_no_protocol() -> None:
    plan = parse_plan_response("NO: attendance QR code is not visible yet")
    assert plan.goal_met is False
    assert plan.actions[0].kind == "wait"


def test_parse_plan_response_accepts_yes_protocol() -> None:
    plan = parse_plan_response(
        "\n".join(
            [
                "YES: attendance QR code is visible",
                'ACTION save_screenshot filename_hint="attendance-qr"',
                'ACTION notify title="monitor" message="Attendance QR code detected."',
                'ACTION done rationale="Goal completed."',
            ]
        )
    )
    assert plan.goal_met is True
    assert len(plan.actions) == 3


def test_parse_plan_response_ignores_legacy_screenshot_crop_arguments() -> None:
    plan = parse_plan_response(
        "\n".join(
            [
                "YES: attendance QR code is visible",
                (
                    'ACTION save_screenshot filename_hint="attendance-qr" '
                    'crop_target="the QR code" radius=240'
                ),
                'ACTION done rationale="Goal completed."',
            ]
        )
    )
    screenshot_action = plan.actions[0]
    assert screenshot_action.kind == "save_screenshot"
    assert screenshot_action.model_dump() == {
        "kind": "save_screenshot",
        "filename_hint": "attendance-qr",
        "rationale": "",
    }


def test_parse_plan_response_accepts_protocol_after_reasoning_prelude() -> None:
    plan = parse_plan_response(
        "\n".join(
            [
                "Let me inspect the screen first.",
                "</think>",
                "NO: attendance QR code not detected yet",
            ]
        )
    )
    assert plan.goal_met is False
    assert plan.actions[0].kind == "wait"


def test_parse_plan_response_accepts_action_only_reply() -> None:
    plan = parse_plan_response(
        'ACTION type target="INPUT BOX" text="MONITOR TYPE PASS" overwrite=false enter=false'
    )
    assert plan.goal_met is True
    assert plan.actions[0].kind == "type"


def test_parse_plan_response_marks_yes_with_control_action_as_goal_met() -> None:
    plan = parse_plan_response(
        "\n".join(
            [
                "YES: green button identified",
                'ACTION click target="GREEN BUTTON" clicks=1 button=left',
            ]
        )
    )
    assert plan.goal_met is True
    assert plan.actions[0].kind == "click"


def test_sanitize_plan_replaces_control_only_plan_when_control_disabled() -> None:
    plan = Plan.model_validate(
        {
            "goal_met": False,
            "status": "scrolling around",
            "actions": [{"kind": "scroll", "target": "window", "clicks": -100}],
        }
    )
    sanitized = sanitize_plan(plan, allow_control=False)
    assert sanitized.actions[0].kind == "wait"


def test_planner_falls_back_to_wait_when_response_is_unparseable() -> None:
    class DummyClient:
        def vision_user_message(self, prompt, screenshot, *, max_dimension=None):  # noqa: ANN001
            del prompt, screenshot, max_dimension
            return {"role": "user", "content": []}

        def complete_json(self, *args, **kwargs):  # noqa: ANN002, ANN003
            del args, kwargs
            raise RuntimeError("x" * 5000)

    planner = StatelessPlanner(DummyClient(), temperature=0.0, max_tokens=120)
    plan = planner.plan(
        goal="Find the QR code.",
        state={},
        screenshot=b"fake",
        allow_control=False,
    )
    assert plan.goal_met is False
    assert plan.actions[0].kind == "wait"
    assert len(plan.status) <= 500
