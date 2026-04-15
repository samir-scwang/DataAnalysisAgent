from __future__ import annotations

import functools

from fastapi import APIRouter, Body, Depends, File, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.dependencies import AuthenticatedPrincipal, require_active_user
from ..db import get_db_session
from ..repositories.command_events import list_command_events_for_session
from ..repositories.workspaces import (
    create_workspace,
    get_workspace_for_user,
    list_workspaces_for_user,
    rename_workspace,
)
from ..schemas.workspace import (
    AdoptLegacySessionRequest,
    PipInstallRequest,
    SessionCreateRequest,
    SessionMetaResponse,
    SessionUpdateRequest,
    WorkspaceCreateRequest,
    WorkspaceResponse,
    WorkspaceUpdateRequest,
)
from ..services.legacy_adopt import adopt_legacy_session_for_user
from ..services.sandbox_env import run_pip_install
from ..services.workspace_access import (
    require_session_for_workspace,
    require_workspace_for_user,
    resolve_workspace_env_path,
    resolve_workspace_root as resolve_owned_workspace_root,
)
from ..services.workspace_session_store import (
    create_workspace_session,
    delete_workspace_session,
    get_workspace_session_detail,
    list_workspace_sessions,
    rename_workspace_session,
    save_workspace_session_messages,
)
from ..services.command_history import log_command_finished, log_command_started
from ..services.execution import execute_code_safe
from ..services import workspace as workspace_service
from ..services.workspace_paths import resolve_workspace_dir_for_writes


router = APIRouter(prefix="/v1/workspaces", tags=["workspaces"])


@router.get("")
async def list_workspaces(
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspaces = await list_workspaces_for_user(db_session, principal.user_id)
    return {"workspaces": workspaces}


@router.post("")
async def create_workspace_api(
    payload: WorkspaceCreateRequest,
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await create_workspace(db_session, user_id=principal.user_id, name=payload.name)
    return {"workspace": workspace}


@router.post("/adopt-legacy-session")
async def adopt_legacy_session_route(
    payload: AdoptLegacySessionRequest,
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    result = await adopt_legacy_session_for_user(
        db_session,
        user_id=principal.user_id,
        legacy_session_id=payload.legacy_session_id,
        workspace_name=payload.workspace_name,
    )
    workspace = result["workspace"]
    return {
        "workspace": WorkspaceResponse.model_validate(workspace, from_attributes=True),
        "session": result["session"],
    }


@router.get("/{workspace_id}", response_model=WorkspaceResponse)
async def get_workspace_api(
    workspace_id: str,
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    return await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )


@router.patch("/{workspace_id}", response_model=WorkspaceResponse)
async def rename_workspace_api(
    workspace_id: str,
    payload: WorkspaceUpdateRequest,
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    return await rename_workspace(db_session, workspace, payload.name)


@router.get("/{workspace_id}/sessions")
async def list_workspace_sessions_api(
    workspace_id: str,
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    return {"sessions": await list_workspace_sessions(db_session, workspace=workspace)}


@router.post("/{workspace_id}/sessions")
async def create_workspace_session_api(
    workspace_id: str,
    payload: SessionCreateRequest = Body(default=SessionCreateRequest()),
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    return await create_workspace_session(db_session, workspace=workspace, name=payload.name)


@router.get("/{workspace_id}/sessions/{session_id}")
async def get_workspace_session_api(
    workspace_id: str,
    session_id: str,
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    detail = await get_workspace_session_detail(
        db_session, workspace=workspace, session_id=session_id
    )
    if detail is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return detail


@router.patch("/{workspace_id}/sessions/{session_id}", response_model=SessionMetaResponse)
async def rename_workspace_session_api(
    workspace_id: str,
    session_id: str,
    payload: SessionUpdateRequest,
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    detail = await rename_workspace_session(
        db_session, workspace=workspace, session_id=session_id, name=payload.name
    )
    if detail is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return SessionMetaResponse(
        session_id=detail["id"],
        workspace_id=detail["workspace_id"],
        user_id=principal.user_id,
        title=detail["name"],
        status="active",
        created_at=detail["created_at"],
        updated_at=detail["updated_at"],
    )


@router.put("/{workspace_id}/sessions/{session_id}/messages")
async def save_workspace_session_messages_api(
    workspace_id: str,
    session_id: str,
    body: dict = Body(default={}),
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    detail = await save_workspace_session_messages(
        db_session,
        workspace=workspace,
        session_id=session_id,
        messages=body.get("messages", []),
    )
    if detail is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return detail


@router.delete("/{workspace_id}/sessions/{session_id}")
async def delete_workspace_session_api(
    workspace_id: str,
    session_id: str,
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    deleted = await delete_workspace_session(
        db_session, workspace=workspace, session_id=session_id
    )
    if not deleted:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"message": "deleted", "session_id": session_id}


@router.get("/{workspace_id}/sessions/{session_id}/commands")
async def list_command_history_api(
    workspace_id: str,
    session_id: str,
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    await require_session_for_workspace(
        db_session,
        session_id=session_id,
        workspace_id=workspace_id,
        user_id=principal.user_id,
    )
    events = await list_command_events_for_session(
        db_session,
        user_id=principal.user_id,
        workspace_id=workspace_id,
        session_id=session_id,
    )
    return {"events": events}


@router.get("/{workspace_id}/sessions/{session_id}/messages")
async def get_workspace_session_messages_api(
    workspace_id: str,
    session_id: str,
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    detail = await get_workspace_session_detail(
        db_session, workspace=workspace, session_id=session_id
    )
    if detail is None:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"messages": detail.get("messages", [])}


@router.get("/{workspace_id}/generated")
async def list_workspace_generated_api(
    workspace_id: str,
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    root = resolve_owned_workspace_root(workspace)
    files = workspace_service.list_workspace_files_at_root(
        root,
        url_scope_id=workspace.workspace_id,
        v1_workspace_id=workspace.workspace_id,
    )
    generated_only = [f for f in files if str(f.get("path", "")).startswith("generated/")]
    return {"files": generated_only}


@router.post("/{workspace_id}/execute")
async def workspace_execute_api(
    workspace_id: str,
    session_id: str = Query(..., description="Session that initiated execution"),
    body: dict = Body(default={}),
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    await require_session_for_workspace(
        db_session,
        session_id=session_id,
        workspace_id=workspace_id,
        user_id=principal.user_id,
    )
    code = str(body.get("code", "") or "")
    if not code:
        raise HTTPException(status_code=400, detail="code is required")
    workspace_dir = resolve_workspace_dir_for_writes(
        session_id, workspace.workspace_id, principal.user_id
    )
    result = await run_in_threadpool(
        functools.partial(
            execute_code_safe,
            code,
            workspace_dir,
            session_id,
            workspace_id=workspace.workspace_id,
            user_id=principal.user_id,
        )
    )
    return {
        "success": True,
        "result": result,
        "message": "Code executed successfully",
    }


@router.get("/{workspace_id}/files")
async def list_workspace_files_api(
    workspace_id: str,
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    root = resolve_owned_workspace_root(workspace)
    return {
        "files": workspace_service.list_workspace_files_at_root(
            root,
            url_scope_id=workspace.workspace_id,
            v1_workspace_id=workspace.workspace_id,
        )
    }


@router.get("/{workspace_id}/tree")
async def workspace_tree_api(
    workspace_id: str,
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    workspace_root = resolve_owned_workspace_root(workspace)
    return workspace_service.build_tree(
        workspace_root,
        workspace_root,
        workspace.workspace_id,
        workspace_index_root=workspace_root,
        v1_workspace_id=workspace.workspace_id,
    )


@router.get("/{workspace_id}/download")
async def download_workspace_file_api(
    workspace_id: str,
    path: str = Query(...),
    download: bool = Query(False),
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    root = resolve_owned_workspace_root(workspace)
    return workspace_service.get_workspace_file_response(
        workspace.workspace_id,
        path,
        download=download,
        workspace_root=root,
    )


@router.get("/{workspace_id}/preview")
async def preview_workspace_file_api(
    workspace_id: str,
    path: str = Query(...),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    table_name: str = Query(""),
    sheet_name: str = Query(""),
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    root = resolve_owned_workspace_root(workspace)
    return workspace_service.preview_workspace_file(
        workspace.workspace_id,
        path,
        page=page,
        page_size=page_size,
        table_name=table_name,
        sheet_name=sheet_name,
        workspace_root=root,
    )


@router.post("/{workspace_id}/upload")
async def upload_workspace_files_api(
    workspace_id: str,
    files: list[UploadFile] = File(...),
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    root = resolve_owned_workspace_root(workspace)
    return await workspace_service.upload_files_to_workspace(
        workspace.workspace_id, files, workspace_root=root
    )


@router.post("/{workspace_id}/upload-to")
async def upload_workspace_files_to_dir_api(
    workspace_id: str,
    dir: str = Query(""),
    files: list[UploadFile] = File(...),
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    root = resolve_owned_workspace_root(workspace)
    return await workspace_service.upload_files_to_dir(
        workspace.workspace_id, dir, files, workspace_root=root
    )


@router.delete("/{workspace_id}/file")
async def delete_workspace_file_api(
    workspace_id: str,
    path: str = Query(...),
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    root = resolve_owned_workspace_root(workspace)
    return workspace_service.delete_workspace_file(
        workspace.workspace_id, path, workspace_root=root
    )


@router.post("/{workspace_id}/move")
async def move_workspace_path_api(
    workspace_id: str,
    src: str = Query(...),
    dst_dir: str = Query(""),
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    root = resolve_owned_workspace_root(workspace)
    return workspace_service.move_workspace_path(
        workspace.workspace_id, src, dst_dir, workspace_root=root
    )


@router.delete("/{workspace_id}/dir")
async def delete_workspace_dir_api(
    workspace_id: str,
    path: str = Query(...),
    recursive: bool = Query(True),
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    root = resolve_owned_workspace_root(workspace)
    return workspace_service.delete_workspace_dir(
        workspace.workspace_id, path, recursive, workspace_root=root
    )


@router.post("/{workspace_id}/clear")
async def clear_workspace_api(
    workspace_id: str,
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    root = resolve_owned_workspace_root(workspace)
    return workspace_service.clear_workspace(workspace.workspace_id, workspace_root=root)


@router.post("/{workspace_id}/pip-install")
async def pip_install_workspace_packages_api(
    workspace_id: str,
    body: PipInstallRequest,
    session_id: str = Query(...),
    principal: AuthenticatedPrincipal = Depends(require_active_user),
    db_session: AsyncSession = Depends(get_db_session),
):
    workspace = await require_workspace_for_user(
        db_session, workspace_id=workspace_id, user_id=principal.user_id
    )
    await require_session_for_workspace(
        db_session,
        session_id=session_id,
        workspace_id=workspace_id,
        user_id=principal.user_id,
    )
    env_path = resolve_workspace_env_path(workspace)
    workspace_dir = resolve_owned_workspace_root(workspace)
    await log_command_started(
        db_session,
        user_id=principal.user_id,
        workspace_id=workspace.workspace_id,
        session_id=session_id,
        command_text=f"pip install {' '.join(body.packages)}",
        command_kind="pip",
        cwd_relpath=".",
        interpreter_path=str(env_path),
        metadata={"packages": body.packages},
    )
    result = run_pip_install(
        workspace_dir=workspace_dir,
        workspace_id=workspace.workspace_id,
        packages=body.packages,
        session_id=session_id,
    )
    await log_command_finished(
        db_session,
        user_id=principal.user_id,
        workspace_id=workspace.workspace_id,
        session_id=session_id,
        command_text=f"pip install {' '.join(body.packages)}",
        command_kind="pip",
        cwd_relpath=".",
        interpreter_path=str(env_path),
        status="completed" if result.returncode == 0 else "failed",
        exit_code=result.returncode,
        stdout_excerpt=result.stdout,
        stderr_excerpt=result.stderr,
        metadata={"packages": body.packages},
    )
    return {
        "success": result.returncode == 0,
        "exit_code": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
    }
