from __future__ import annotations


def render_action_guide(allow_control: bool) -> str:
    control_note = (
        "Mouse and keyboard control is enabled."
        if allow_control
        else (
            "Mouse and keyboard control is disabled, so only use wait, notify, "
            "save_screenshot, done, or fail."
        )
    )
    return f"""
You are planning actions for a stateless monitor loop.

Available actions:
- wait: pause before the next loop.
- click: click a visible UI target by description.
- type: optionally focus a visible target, then type or paste text.
- hotkey: press a keyboard shortcut such as ["command", "l"].
- scroll: scroll on a visible target.
- drag: drag from one visible target to another.
- save_screenshot: save the currently monitored screenshot exactly as captured.
- notify: send a macOS notification.
- done: stop with success.
- fail: stop with failure.

Rules:
- Each loop is fresh. Do not assume hidden memory.
- Use at most 3 actions unless the screen already clearly satisfies the goal.
- Prefer wait when the right event has not happened yet.
- Only use click, type, scroll, drag, or hotkey when it directly helps the user's goal.
- If the user's requirement is met, take the useful finishing actions first, then end with done.
- Return plain text only. Follow the YES/NO protocol exactly.

{control_note}
""".strip()
