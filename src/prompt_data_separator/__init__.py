"""Separate natural-language queries from structured data in user prompts."""

from .models import DataBlock, MessagePart, SeparatedMessage
from .separator import (
    DEFAULT_MAX_BLOCKS,
    DEFAULT_MAX_INPUT_CHARS,
    separate,
)

__version__ = "0.8.0"

__all__ = [
    "DEFAULT_MAX_BLOCKS",
    "DEFAULT_MAX_INPUT_CHARS",
    "DataBlock",
    "MessagePart",
    "SeparatedMessage",
    "separate",
]
