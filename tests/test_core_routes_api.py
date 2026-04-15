from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from backend_app.app import create_app
from backend_app.db import init_models, reset_database_for_tests
from backend_app.services import auth_rate_limit
from backend_app.settings import settings


class MemoryRateLimitClient:
    def __init__(self) -> None:
        self._values: dict[str, tuple[int, float | None]] = {}

    async def incr(self, key: str) -> int:
        value, expiry = self._values.get(key, (0, None))
        if expiry is not None and expiry <= time.time():
            value = 0
            expiry = None
        value += 1
        self._values[key] = (value, expiry)
        return value

    async def expire(self, key: str, seconds: int) -> None:
        value, _ = self._values.get(key, (0, None))
        self._values[key] = (value, time.time() + seconds)

    async def aclose(self) -> None:
        return None


@pytest.fixture()
async def client(tmp_path: Path):
    db_path = tmp_path / "core-routes-test.sqlite3"
    object.__setattr__(settings, "mysql_url", f"sqlite+aiosqlite:///{db_path.as_posix()}")
    object.__setattr__(settings, "jwt_secret", "x" * 48)
    object.__setattr__(settings, "jwt_issuer", "deepanalyze-test")
    object.__setattr__(settings, "workspace_base_dir", str(tmp_path / "workspace"))

    await reset_database_for_tests()
    await init_models()
    auth_rate_limit.set_rate_limit_client_for_tests(MemoryRateLimitClient())

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client

    auth_rate_limit.set_rate_limit_client_for_tests(None)
    await reset_database_for_tests()


async def _create_authenticated_workspace_session(client: AsyncClient) -> tuple[str, str, str]:
    register_response = await client.post(
        "/v1/auth/register",
        headers={"x-forwarded-for": "10.0.0.9"},
        json={
            "username": "agent_user",
            "email": "agent@example.com",
            "password": "correct horse battery staple",
        },
    )
    assert register_response.status_code == 201, register_response.text
    token = register_response.json()["access_token"]

    workspace_response = await client.post(
        "/v1/workspaces",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "Agent Workspace"},
    )
    assert workspace_response.status_code == 200, workspace_response.text
    workspace_id = workspace_response.json()["workspace"]["workspace_id"]

    session_response = await client.post(
        f"/v1/workspaces/{workspace_id}/sessions",
        headers={"Authorization": f"Bearer {token}"},
        json={"name": "Agent Session"},
    )
    assert session_response.status_code == 200, session_response.text
    session_id = session_response.json()["session"]["id"]
    return token, workspace_id, session_id


@pytest.mark.asyncio
async def test_workspace_upload_list_preview_download_delete_and_clear(client: AsyncClient):
    session_id = "ws-flow"
    upload = await client.post(
        "/workspace/upload",
        params={"session_id": session_id},
        files=[
            ("files", ("hello.txt", b"hello world", "text/plain")),
            ("files", ("blocked.py", b"print('no')", "text/x-python")),
        ],
    )
    assert upload.status_code == 200, upload.text
    upload_payload = upload.json()
    assert upload_payload["files"], upload.text
    assert any(item["name"] == "hello.txt" for item in upload_payload["files"]), upload.text
    assert upload_payload["rejected"] == ["blocked.py"], upload.text

    listed = await client.get("/workspace/files", params={"session_id": session_id})
    assert listed.status_code == 200, listed.text
    files = listed.json()["files"]
    hello = next((item for item in files if item["name"] == "hello.txt"), None)
    assert hello is not None, f"expected hello.txt in list, got: {files}"
    assert hello["preview_url"], f"expected preview_url for hello.txt, got: {hello}"
    assert hello["download_url"], f"expected download_url for hello.txt, got: {hello}"

    preview = await client.get(
        "/workspace/preview",
        params={"session_id": session_id, "path": "hello.txt"},
    )
    assert preview.status_code == 200, preview.text
    preview_payload = preview.json()
    assert preview_payload["kind"] == "text", preview.text
    assert "hello world" in preview_payload["content"], preview.text

    downloaded = await client.get(
        "/workspace/download",
        params={"session_id": session_id, "path": "hello.txt", "download": "1"},
    )
    assert downloaded.status_code == 200, downloaded.text
    assert downloaded.content == b"hello world", "downloaded content mismatch for hello.txt"

    deleted = await client.delete(
        "/workspace/file",
        params={"session_id": session_id, "path": "hello.txt"},
    )
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["message"] == "deleted", deleted.text

    cleared = await client.delete("/workspace/clear", params={"session_id": session_id})
    assert cleared.status_code == 200, cleared.text

    listed_after_clear = await client.get("/workspace/files", params={"session_id": session_id})
    assert listed_after_clear.status_code == 200, listed_after_clear.text
    assert listed_after_clear.json()["files"] == [], listed_after_clear.text


@pytest.mark.asyncio
async def test_workspace_invalid_path_is_rejected(client: AsyncClient):
    response = await client.get("/workspace/download", params={"session_id": "bad-path", "path": "../secrets.txt"})
    assert response.status_code == 400, response.text
    assert response.json()["detail"] == "Invalid path", response.text


@pytest.mark.asyncio
async def test_export_report_creates_md_and_returns_clear_400(client: AsyncClient):
    session_id = "export-flow"
    ok = await client.post(
        "/export/report",
        json={
            "session_id": session_id,
            "title": "Demo Report",
            "messages": [
                {
                    "role": "assistant",
                    "content": "<Answer>\nHello report\n</Answer>\n",
                }
            ],
        },
    )
    assert ok.status_code == 200, ok.text
    payload = ok.json()
    assert payload["message"] == "exported", ok.text
    assert payload["files"]["md"] is not None, ok.text
    assert payload["files"]["md"]["download_url"], ok.text
    assert payload["pdf_status"] in {"ok", "missing_dependency", "missing_compiler", "failed"}, ok.text

    bad = await client.post("/export/report", json={"session_id": session_id, "messages": "not-a-list"})
    assert bad.status_code == 400, bad.text
    assert bad.json()["detail"] == "messages must be a list", bad.text


@pytest.mark.asyncio
async def test_execute_code_success_and_no_code_error(client: AsyncClient):
    missing = await client.post("/execute", json={"session_id": "exec-flow"})
    assert missing.status_code == 200, missing.text
    assert missing.json()["success"] is False, missing.text
    assert "No code provided" in missing.json()["result"], missing.text

    ok = await client.post(
        "/execute",
        json={"session_id": "exec-flow", "code": 'print("ok")'},
    )
    assert ok.status_code == 200, ok.text
    ok_payload = ok.json()
    assert ok_payload["success"] is True, ok.text
    assert "ok" in ok_payload["result"], f"expected stdout to contain 'ok', got: {ok_payload['result']!r}"


@pytest.mark.asyncio
async def test_chat_completions_stream_success(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    import backend_app.services.chat as chat_service

    def _fake_bot_stream(messages, workspace, session_id="default", runtime_config=None, **kwargs):
        yield "<Answer>\n"
        yield "hello"
        yield "\n</Answer>\n"

    monkeypatch.setattr(chat_service, "bot_stream", _fake_bot_stream)

    response = await client.post(
        "/chat/completions",
        json={
            "messages": [{"role": "user", "content": "hi"}],
            "workspace": [],
            "session_id": "chat-flow",
        },
    )
    assert response.status_code == 200, response.text
    lines = [line async for line in response.aiter_lines() if line.strip()]
    assert lines, "expected streaming response lines, got empty response"

    first = json.loads(lines[0])
    assert first["object"] == "chat.completion.chunk", f"unexpected first chunk: {first}"
    assert first["choices"][0]["delta"]["content"] == "<Answer>\n", f"unexpected first chunk: {first}"

    last = json.loads(lines[-1])
    assert last["choices"][0]["finish_reason"] == "stop", f"expected stop chunk, got: {last}"


@pytest.mark.asyncio
async def test_chat_completions_custom_requires_api_base(client: AsyncClient):
    # Empty body api_base falls back to settings.custom_api_base; clear it so validation runs.
    object.__setattr__(settings, "custom_api_base", "")

    custom_missing = await client.post(
        "/chat/completions",
        json={
            "provider": "custom",
            "api_base": "",
            "api_key": "x",
            "messages": [{"role": "user", "content": "hi"}],
        },
    )
    assert custom_missing.status_code == 400, custom_missing.text
    assert custom_missing.json()["detail"] == "Custom API base is required", custom_missing.text


@pytest.mark.asyncio
async def test_chat_completions_stream_emits_error_chunk_on_failure(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    import backend_app.services.chat as chat_service

    def _failing_bot_stream(messages, workspace, session_id="default", runtime_config=None, **kwargs):
        raise RuntimeError("boom")
        yield "unreachable"

    monkeypatch.setattr(chat_service, "bot_stream", _failing_bot_stream)

    response = await client.post(
        "/chat/completions",
        json={"messages": [{"role": "user", "content": "hi"}]},
    )
    assert response.status_code == 200, response.text
    lines = [line async for line in response.aiter_lines() if line.strip()]
    assert len(lines) >= 2, f"expected error chunk + stop chunk, got: {lines}"

    error_chunk = json.loads(lines[0])
    error_text = error_chunk["choices"][0]["delta"]["content"]
    assert "INTERNAL_ERROR" in error_text, f"unexpected error content: {error_text!r}"
    assert "request_id" in error_text, f"unexpected error content: {error_text!r}"

    stop_chunk = json.loads(lines[-1])
    assert stop_chunk["choices"][0]["finish_reason"] == "stop", f"expected stop chunk, got: {stop_chunk}"


@pytest.mark.asyncio
async def test_chat_completions_flag_off_uses_legacy_path(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    import backend_app.services.agent_chat as agent_chat_service
    import backend_app.services.chat as chat_service

    object.__setattr__(settings, "agent_enabled", False)

    legacy_called = {"value": False}

    def _legacy_stream(messages, workspace, session_id="default", runtime_config=None, **kwargs):
        legacy_called["value"] = True
        yield "<Answer>\nlegacy\n</Answer>\n"

    def _unexpected_agent_stream(*args, **kwargs):
        raise AssertionError("agent path should not be used when flag is off")

    monkeypatch.setattr(chat_service, "bot_stream", _legacy_stream)
    monkeypatch.setattr(agent_chat_service, "agent_stream", _unexpected_agent_stream)

    response = await client.post(
        "/chat/completions",
        json={"messages": [{"role": "user", "content": "hi"}], "session_id": "legacy-only"},
    )
    assert response.status_code == 200, response.text
    lines = [line async for line in response.aiter_lines() if line.strip()]
    assert legacy_called["value"] is True
    assert "legacy" in json.loads(lines[0])["choices"][0]["delta"]["content"]


@pytest.mark.asyncio
async def test_chat_completions_uses_agent_path_when_feature_flag_enabled(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    import backend_app.services.agent_chat as agent_chat_service
    import backend_app.services.chat as chat_service

    token, workspace_id, session_id = await _create_authenticated_workspace_session(client)

    legacy_called = {"value": False}

    def _legacy_stream(messages, workspace, session_id="default", runtime_config=None, **kwargs):
        legacy_called["value"] = True
        yield "<Answer>\nlegacy\n</Answer>\n"

    def _agent_stream(messages, *, runtime_context):
        assert runtime_context.workspace_id == workspace_id
        assert runtime_context.session_id == session_id
        yield "<Answer>\nagent\n</Answer>\n"

    monkeypatch.setattr(chat_service, "bot_stream", _legacy_stream)
    monkeypatch.setattr(agent_chat_service, "agent_stream", _agent_stream)

    response = await client.post(
        "/chat/completions",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "agent_enabled": True,
            "messages": [{"role": "user", "content": "hi"}],
            "session_id": session_id,
            "workspace_id": workspace_id,
        },
    )
    assert response.status_code == 200, response.text
    lines = [line async for line in response.aiter_lines() if line.strip()]
    assert legacy_called["value"] is False
    assert "agent" in json.loads(lines[0])["choices"][0]["delta"]["content"]


@pytest.mark.asyncio
async def test_chat_completions_agent_failure_falls_back_to_legacy(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
):
    import backend_app.services.agent_chat as agent_chat_service
    import backend_app.services.chat as chat_service

    token, workspace_id, session_id = await _create_authenticated_workspace_session(client)

    def _legacy_stream(messages, workspace, session_id="default", runtime_config=None, **kwargs):
        yield "<Answer>\nfallback\n</Answer>\n"

    def _failing_agent_stream(messages, *, runtime_context):
        raise RuntimeError("agent path failed")

    monkeypatch.setattr(chat_service, "bot_stream", _legacy_stream)
    monkeypatch.setattr(agent_chat_service, "agent_stream", _failing_agent_stream)

    response = await client.post(
        "/chat/completions",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "agent_enabled": True,
            "messages": [{"role": "user", "content": "hi"}],
            "session_id": session_id,
            "workspace_id": workspace_id,
        },
    )
    assert response.status_code == 200, response.text
    lines = [line async for line in response.aiter_lines() if line.strip()]
    assert "fallback" in json.loads(lines[0])["choices"][0]["delta"]["content"]
    assert json.loads(lines[-1])["choices"][0]["finish_reason"] == "stop"

