from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class RuntimeContext:
    request_id: str
    created_at: datetime
    deployment: str

    @staticmethod
    def for_request(*, request_id: str, deployment: str) -> "RuntimeContext":
        return RuntimeContext(
            request_id=request_id,
            created_at=datetime.now(timezone.utc),
            deployment=(deployment or "").strip().lower(),
        )

