from __future__ import annotations

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from backend_app.app import create_app
from backend_app.db import init_models, reset_database_for_tests
from backend_app.errors import AppError
from backend_app.services.sandbox_env import (
    acquire_env_mutation_lock,
    build_sandbox_env,
    read_env_mutation_lock,
    resolve_workspace_python,
    resolve_workspace_sandbox,
)
from backend_app.settings import settings


@pytest.fixture()
async def client(tmp_path: Path):
    db_path = tmp_path / "execution-history.sqlite3"
    object.__setattr__(settings, "mysql_url", f"sqlite+aiosqlite:///{db_path.as_posix()}")
    object.__setattr__(settings, "jwt_secret", "x" * 48)
    object.__setattr__(settings, "jwt_issuer", "deepanalyze-test")
    object.__setattr__(settings, "workspace_base_dir", str(tmp_path / "workspace"))
    project_home = tmp_path / "project_home"
    project_home.mkdir()
    object.__setattr__(settings, "project_root_dir", str(project_home))
    object.__setattr__(settings, "shared_venv_dir", "")

    await reset_database_for_tests()
    await init_models()

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client

    await reset_database_for_tests()


@pytest.mark.asyncio
async def test_execute_creates_step_script_and_command_history(client: AsyncClient):
    create_session = await client.post("/sessions", json={"name": "Execution Flow"})
    assert create_session.status_code == 200, create_session.text
    session_id = create_session.json()["session"]["id"]

    execute = await client.post(
        "/execute",
        json={"session_id": session_id, "code": 'print("ok from step")'},
    )
    assert execute.status_code == 200, execute.text
    payload = execute.json()
    assert payload["success"] is True, execute.text
    assert "ok from step" in payload["result"], execute.text

    files = await client.get("/workspace/files", params={"session_id": session_id})
    assert files.status_code == 200, files.text
    generated_scripts = [
        item for item in files.json()["files"] if item["path"].startswith("generated/step_")
    ]
    assert generated_scripts, files.text
    assert generated_scripts[0]["is_generated"] is True

    commands = await client.get(f"/sessions/{session_id}/commands")
    assert commands.status_code == 200, commands.text
    events = commands.json()["commands"]
    event_types = [item["event_type"] for item in events]
    assert "script_generated" in event_types, events
    assert "command_started" in event_types, events
    assert "command_finished" in event_types, events
    assert any(item.get("generated_file_relpath", "").startswith("generated/step_") for item in events)


def test_workspace_sandbox_env_strips_sensitive_variables_and_locks(tmp_path: Path):
    project_home = tmp_path / "project_home"
    project_home.mkdir()
    object.__setattr__(settings, "project_root_dir", str(project_home))
    object.__setattr__(settings, "shared_venv_dir", "")

    workspace_dir = tmp_path / "workspace-root"
    sandbox = resolve_workspace_sandbox(workspace_dir)
    python_path = resolve_workspace_python(workspace_dir)

    assert sandbox.meta_dir.exists()
    assert python_path.exists()

    shared_venv_root = python_path.parent.parent
    child_env = build_sandbox_env(
        python_path,
        base_env={
            "PATH": "C:\\Windows\\System32",
            "HOME": str(tmp_path),
            "OPENAI_API_KEY": "secret",
            "TMP": str(tmp_path / "tmp"),
        },
    )
    assert child_env["VIRTUAL_ENV"] == str(shared_venv_root)
    assert "OPENAI_API_KEY" not in child_env
    assert str(python_path.parent) in child_env["PATH"]

    with acquire_env_mutation_lock(
        workspace_dir=workspace_dir,
        workspace_id="workspace-1",
        session_id="session-a",
        reason="pip install",
    ):
        lock_payload = read_env_mutation_lock(workspace_dir)
        assert lock_payload is not None
        assert lock_payload["session_id"] == "session-a"
        with pytest.raises(AppError) as exc_info:
            with acquire_env_mutation_lock(
                workspace_dir=workspace_dir,
                workspace_id="workspace-1",
                session_id="session-b",
                reason="pip install",
            ):
                pass
        assert exc_info.value.code == "WORKSPACE_ENV_BUSY"

    assert read_env_mutation_lock(workspace_dir) is None
