from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class GraphConfig:
    graph_id: str = "default"
    streaming_mode: str = "events"
    default_timeout_sec: int = 120

