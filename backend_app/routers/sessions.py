from __future__ import annotations

from fastapi import APIRouter, Body, HTTPException, Query

from ..services import session_store
from ..services.command_history import list_workspace_command_events
from ..services.workspace import delete_session_workspace
from ..services.workspace import get_session_workspace


router = APIRouter()


@router.get("/sessions")
async def list_sessions():
    return {"sessions": await session_store.list_sessions()}


@router.post("/sessions")
async def create_session(body: dict = Body(default={})):
    name = str((body or {}).get("name") or "").strip()
    return await session_store.create_session(name)


@router.get("/sessions/{session_id}")
async def get_session(session_id: str):
    detail = await session_store.get_session_detail(session_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return detail


@router.patch("/sessions/{session_id}")
async def rename_session(session_id: str, body: dict = Body(default={})):
    name = str((body or {}).get("name") or "").strip()
    detail = await session_store.rename_session(session_id, name)
    if detail is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"session": detail}


@router.put("/sessions/{session_id}/messages")
async def save_messages(session_id: str, body: dict = Body(default={})):
    messages = body.get("messages", [])
    detail = await session_store.save_session_messages(session_id, messages)
    if detail is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return detail


@router.get("/sessions/{session_id}/commands")
async def get_session_commands(
    session_id: str,
    limit: int = Query(200, ge=1, le=1000),
):
    detail = await session_store.get_session_detail(session_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Session not found")
    workspace_dir = get_session_workspace(session_id)
    return {
        "session_id": session_id,
        "commands": list_workspace_command_events(
            workspace_dir,
            session_id=session_id,
            limit=limit,
        ),
    }


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    deleted = await session_store.delete_session(session_id)
    delete_session_workspace(session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"message": "deleted", "session_id": session_id}
