from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Body, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from ..errors import format_user_stream_error, map_exception
from ..services.agent_chat import is_agent_chat_enabled, resolve_agent_runtime_context_for_chat
from ..services.chat import build_chat_runtime_config, chat_stream, request_stop
from ..services.execution import execute_code_safe
from ..services.workspace_paths import resolve_workspace_dir_for_writes
from ..settings import settings


router = APIRouter()
logger = logging.getLogger(__name__)


def _model_target_description(runtime_config) -> str:
    if runtime_config.provider == "local":
        return settings.api_base
    return runtime_config.api_base or settings.api_base


def _format_stream_error(exc: Exception, runtime_config, *, session_id: str) -> str:
    target = _model_target_description(runtime_config)
    err = map_exception(
        exc,
        surface="chat",
        session_id=session_id,
        provider=getattr(runtime_config, "provider", None),
        target=target,
    )
    return format_user_stream_error(err)


@router.post("/execute")
async def execute_code_api(request: dict):
    code = request.get("code", "")
    session_id = request.get("session_id", "default")
    workspace_id = request.get("workspace_id")
    user_id = request.get("user_id")
    workspace_dir = resolve_workspace_dir_for_writes(session_id, workspace_id, user_id)

    if not code:
        return {
            "success": False,
            "result": "Error: No code provided",
            "message": "Code execution failed",
        }

    try:
        result = await run_in_threadpool(
            execute_code_safe,
            code,
            workspace_dir,
            session_id,
            workspace_id=workspace_id,
            user_id=user_id,
        )
        return {
            "success": True,
            "result": result,
            "message": "Code executed successfully",
        }
    except Exception as exc:
        err = map_exception(
            exc,
            surface="executor",
            session_id=session_id,
        )
        return {
            "success": False,
            "result": f"[{err.code}] {err.message}",
            "message": "Code execution failed",
            "error": {
                "code": err.code,
                "message": err.message,
                "hint": err.hint,
                "retryable": err.retryable,
            },
        }


@router.post("/chat/completions")
async def chat(request: Request, body: dict = Body(...)):
    messages = body.get("messages", [])
    workspace = body.get("workspace", [])
    session_id = body.get("session_id", "default")
    workspace_id = body.get("workspace_id")
    user_id = body.get("user_id")
    try:
        runtime_config = build_chat_runtime_config(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    agent_runtime_context = None
    if is_agent_chat_enabled(body, settings):
        agent_runtime_context = await resolve_agent_runtime_context_for_chat(request, body)

    request_id = getattr(request.state, "request_id", None)

    def generate():
        try:
            for delta_content in chat_stream(
                messages,
                workspace,
                session_id,
                runtime_config,
                workspace_id=workspace_id,
                user_id=user_id,
                payload=body,
                agent_runtime_context=agent_runtime_context,
            ):
                chunk = {
                    "id": "chatcmpl-stream",
                    "object": "chat.completion.chunk",
                    "created": 1677652288,
                    "model": runtime_config.model or settings.model_path,
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"content": delta_content},
                            "finish_reason": None,
                        }
                    ],
                }
                yield json.dumps(chunk) + "\n"
        except Exception as exc:
            logger.exception("chat stream failed")
            target = _model_target_description(runtime_config)
            err = map_exception(
                exc,
                surface="chat",
                session_id=session_id,
                provider=getattr(runtime_config, "provider", None),
                target=target,
            )
            if request_id:
                err = err.with_details(request_id=request_id)
            error_chunk = {
                "id": "chatcmpl-stream",
                "object": "chat.completion.chunk",
                "created": 1677652288,
                "model": runtime_config.model or settings.model_path,
                "choices": [
                    {
                        "index": 0,
                        "delta": {"content": format_user_stream_error(err)},
                        "finish_reason": None,
                    }
                ],
            }
            yield json.dumps(error_chunk) + "\n"

        end_chunk = {
            "id": "chatcmpl-stream",
            "object": "chat.completion.chunk",
            "created": 1677652288,
            "model": runtime_config.model or settings.model_path,
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
        }
        yield json.dumps(end_chunk) + "\n"

    return StreamingResponse(generate(), media_type="text/plain")


@router.post("/chat/stop")
async def stop_chat(body: dict = Body(default={})):
    session_id = body.get("session_id", "default")
    request_stop(session_id)
    return {"message": "stop requested", "session_id": session_id}
