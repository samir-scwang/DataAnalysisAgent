from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class WorkspaceCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)


class WorkspaceUpdateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)


class WorkspaceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    workspace_id: str
    user_id: str
    name: str
    slug: str
    status: str
    root_relpath: str
    sandbox_env_relpath: str
    legacy_session_id: str | None = None
    created_at: datetime
    updated_at: datetime


class SessionCreateRequest(BaseModel):
    name: str = Field(default="", max_length=128)


class SessionUpdateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=128)


class SessionMetaResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    session_id: str
    workspace_id: str
    user_id: str
    title: str
    status: str
    created_at: datetime
    updated_at: datetime


class PipInstallRequest(BaseModel):
    packages: list[str] = Field(min_length=1)


class AdoptLegacySessionRequest(BaseModel):
    legacy_session_id: str = Field(min_length=1, max_length=128)
    workspace_name: str = Field(default="", max_length=128)
