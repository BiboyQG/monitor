from monitor.models import Plan


def test_plan_parses_valid_json() -> None:
    raw = """
    {
      "goal_met": true,
      "status": "QR code is visible now.",
      "actions": [
        {
          "kind": "save_screenshot",
          "filename_hint": "zoom-qr"
        },
        {
          "kind": "notify",
          "title": "monitor",
          "message": "Attendance QR code detected."
        },
        {
          "kind": "done"
        }
      ]
    }
    """
    plan = Plan.model_validate_json(raw)
    assert plan.goal_met is True
    assert len(plan.actions) == 3
