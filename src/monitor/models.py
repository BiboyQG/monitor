from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field


class ActionBase(BaseModel):
    rationale: str = Field(default="", max_length=400)


class WaitAction(ActionBase):
    kind: Literal["wait"]
    seconds: float = Field(default=5.0, ge=0.0, le=300.0)


class ClickAction(ActionBase):
    kind: Literal["click"]
    target: str = Field(min_length=3, max_length=300)
    clicks: int = Field(default=1, ge=1, le=3)
    button: Literal["left", "right", "middle"] = "left"


class TypeAction(ActionBase):
    kind: Literal["type"]
    text: str = Field(min_length=1, max_length=4000)
    target: str | None = Field(default=None, max_length=300)
    overwrite: bool = False
    enter: bool = False


class HotkeyAction(ActionBase):
    kind: Literal["hotkey"]
    keys: list[str] = Field(min_length=1, max_length=5)


class ScrollAction(ActionBase):
    kind: Literal["scroll"]
    target: str = Field(min_length=3, max_length=300)
    clicks: int = Field(ge=-400, le=400)
    shift: bool = False


class DragAction(ActionBase):
    kind: Literal["drag"]
    start_target: str = Field(min_length=3, max_length=300)
    end_target: str = Field(min_length=3, max_length=300)


class SaveScreenshotAction(ActionBase):
    kind: Literal["save_screenshot"]
    filename_hint: str = Field(default="event", max_length=80)


class NotifyAction(ActionBase):
    kind: Literal["notify"]
    message: str = Field(min_length=1, max_length=300)
    title: str = Field(default="monitor", min_length=1, max_length=80)


class DoneAction(ActionBase):
    kind: Literal["done"]


class FailAction(ActionBase):
    kind: Literal["fail"]
    error_message: str | None = Field(default=None, max_length=300)


Action = Annotated[
    WaitAction
    | ClickAction
    | TypeAction
    | HotkeyAction
    | ScrollAction
    | DragAction
    | SaveScreenshotAction
    | NotifyAction
    | DoneAction
    | FailAction,
    Field(discriminator="kind"),
]


class Plan(BaseModel):
    goal_met: bool
    status: str = Field(min_length=1, max_length=500)
    actions: list[Action] = Field(default_factory=list, max_length=5)


class GroundingPoint(BaseModel):
    x: int
    y: int


class RunSummary(BaseModel):
    success: bool
    reason: str
    iterations: int
    artifacts: list[str] = Field(default_factory=list)
    last_status: str = ""
