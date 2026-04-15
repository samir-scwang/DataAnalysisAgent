from __future__ import annotations

from dataclasses import dataclass
from typing import Literal


StreamingMode = Literal["events", "messages", "none"]


@dataclass(frozen=True)
class StreamingConfig:
    mode: StreamingMode = "events"

