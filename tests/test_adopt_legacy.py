from __future__ import annotations

from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from backend_app.app import create_app
from backend_app.db import init_models, reset_database_for_tests
from backend_app.settings import settings


@pytest.fixture()
async def client(tmp_path: Path):
    db_path = tmp_path / "adopt-legacy.sqlite3"
    object.__setattr__(settings, "mysql_url", f"sqlite+aiosqlite:///{db_path.as_posix()}")
    object.__setattr__(settings, "jwt_secret", "x" * 48)
    object.__setattr__(settings, "jwt_issuer", "deepanalyze-test")
    object.__setattr__(settings, "workspace_base_dir", str(tmp_path / "workspace"))

    await reset_database_for_tests()
    await init_models()

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as async_client:
        yield async_client

    await reset_database_for_tests()


@pytest.mark.asyncio
async def test_adopt_legacy_session_imports_files_and_workspace(client: AsyncClient, tmp_path: Path):
    reg = await client.post(
        "/v1/auth/register",
        headers={"x-forwarded-for": "10.0.0.1"},
        json={
            "username": "adopt_user",
            "email": "adopt@example.com",
            "password": "correct horse battery staple",
        },
    )
    assert reg.status_code == 201, reg.text
    token = reg.json()["access_token"]

    legacy = await client.post("/sessions", json={"name": "Legacy Chat"})
    assert legacy.status_code == 200, legacy.text
    session_id = legacy.json()["session"]["id"]

    legacy_root = Path(settings.workspace_base_dir) / session_id
    legacy_root.mkdir(parents=True, exist_ok=True)
    (legacy_root / "files").mkdir(parents=True, exist_ok=True)
    (legacy_root / "files" / "note.txt").write_text("hello adopt", encoding="utf-8")

    adopt = await client.post(
        "/v1/workspaces/adopt-legacy-session",
        headers={"Authorization": f"Bearer {token}"},
        json={"legacy_session_id": session_id, "workspace_name": "Imported WS"},
    )
    assert adopt.status_code == 200, adopt.text
    payload = adopt.json()
    assert "workspace" in payload and payload["workspace"].get("workspace_id")
    workspace_id = payload["workspace"]["workspace_id"]

    files = await client.get(
        f"/v1/workspaces/{workspace_id}/files",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert files.status_code == 200, files.text
    paths = [item["path"] for item in files.json().get("files", [])]
    assert any(p.endswith("files/note.txt") for p in paths), paths

    dup = await client.post(
        "/v1/workspaces/adopt-legacy-session",
        headers={"Authorization": f"Bearer {token}"},
        json={"legacy_session_id": session_id},
    )
    assert dup.status_code == 409, dup.text
