"""Диспетчеризация по type. Новые служебные события проходят как Event."""
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Discriminator, Field, Tag, field_validator

from .client import segment


class Event(BaseModel):
    model_config = ConfigDict(extra="allow")
    type: str = Field(min_length=1)
    id: str = Field(min_length=1)
    createdAt: int | str | None = None


class VisitorEvent(Event):
    channelId: str
    visitorId: str
    channelType: str | None = None

    @field_validator("channelId", "visitorId")
    @classmethod
    def check_identifier(cls, value: str) -> str:
        segment(value)
        return value


class TextSent(VisitorEvent):
    type: Literal["VisitorTextSent"]
    text: str


class ButtonPressed(VisitorEvent):
    type: Literal["VisitorButtonPressed"]
    payload: str


class FileSent(VisitorEvent):
    type: Literal["VisitorFileSent"]
    files: list[str] = Field(min_length=1)


class AttributesChanged(VisitorEvent):
    type: Literal["ConversationAttributesChanged"]
    visitorName: str | None = None
    attributes: list[dict[str, Any]] | None = None


def event_tag(value: Any) -> str:
    name = value.get("type") if isinstance(value, dict) else getattr(value, "type", None)
    if name in ("VisitorTextSent", "VisitorButtonPressed", "VisitorFileSent",
                "ConversationAttributesChanged"):
        return name
    return "other"


WebhookEvent = Annotated[
    Annotated[TextSent, Tag("VisitorTextSent")]
    | Annotated[ButtonPressed, Tag("VisitorButtonPressed")]
    | Annotated[FileSent, Tag("VisitorFileSent")]
    | Annotated[AttributesChanged, Tag("ConversationAttributesChanged")]
    | Annotated[Event, Tag("other")],
    Discriminator(event_tag),
]
