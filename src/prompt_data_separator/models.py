"""Result models for prompt separation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

DataFormat = Literal["json", "xml", "html", "yaml", "csv", "code"]
DataSource = Literal["fenced", "embedded"]
PartType = Literal["text", "data"]


@dataclass(frozen=True, slots=True)
class DataBlock:
    """One structured payload found in a user message.

    ``start`` and ``end`` are Python string offsets in the original message.
    For fenced blocks the offsets cover the whole fenced section; for embedded
    blocks they cover only the payload itself.
    """

    id: int
    format: DataFormat
    value: Any
    raw: str
    source: DataSource
    start: int
    end: int
    language: str | None = None
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "format": self.format,
            "language": self.language,
            "value": self.value,
            "raw": self.raw,
            "source": self.source,
            "start": self.start,
            "end": self.end,
            "error": self.error,
        }


@dataclass(frozen=True, slots=True)
class MessagePart:
    """A position in the original message: text or structured data."""

    id: int
    type: PartType
    text_index: int | None = None
    data_id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        if self.type == "text":
            return {"id": self.id, "type": "text", "text_index": self.text_index}
        return {"id": self.id, "type": "data", "data_id": self.data_id}


@dataclass(frozen=True, slots=True)
class SeparatedMessage:
    """A compact, ordered split of text segments and structured data blocks."""

    text_segments: tuple[str, ...]
    parts: tuple[MessagePart, ...]
    data: tuple[DataBlock, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "text_segments": list(self.text_segments),
            "parts": [part.to_dict() for part in self.parts],
            "data": [block.to_dict() for block in self.data],
        }
