from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class CommandEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    event_id: str
    user_id: str
    workspace_id: str
    session_id: str
    event_type: str
    command_text: str
    command_kind: str
    cwd_relpath: str
    interpreter_path: str
    status: str
    exit_code: int | None = None
    stdout_excerpt: str | None = None
    stderr_excerpt: str | None = None
    generated_file_relpath: str | None = None
    metadata_json: str | None = None
    started_at: datetime
    finished_at: datetime | None = None
