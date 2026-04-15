from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

from backend_app.services.execution import execute_code_safe
from backend_app.services.sandbox_env import (
    is_safe_pip_package_token,
    normalize_pip_package_name,
    parse_missing_pip_module,
)
from backend_app.settings import settings


def test_parse_missing_pip_module_finds_seaborn() -> None:
    tb = "Traceback (most recent call last):\n  ...\nModuleNotFoundError: No module named 'seaborn'\n"
    assert parse_missing_pip_module(tb) == "seaborn"


def test_parse_missing_pip_module_import_error() -> None:
    text = "ImportError: No module named 'yaml'"
    assert parse_missing_pip_module(text) == "yaml"


def test_normalize_sklearn_alias() -> None:
    assert normalize_pip_package_name("sklearn") == "scikit-learn"
    assert normalize_pip_package_name("sklearn.pipeline") == "scikit-learn"


def test_is_safe_pip_package_token_rejects_injection() -> None:
    assert is_safe_pip_package_token("seaborn") is True
    assert is_safe_pip_package_token("foo-bar") is True
    assert is_safe_pip_package_token("../evil") is False
    assert is_safe_pip_package_token("-rrequirements") is False


def test_execute_retries_after_auto_pip(tmp_path: Path) -> None:
    project_home = tmp_path / "project_home"
    project_home.mkdir()
    object.__setattr__(settings, "project_root_dir", str(project_home))
    object.__setattr__(settings, "shared_venv_dir", "")
    object.__setattr__(settings, "auto_pip_install_on_import_error", True)
    object.__setattr__(settings, "auto_pip_install_max_rounds", 3)

    ws = tmp_path / "ws"
    ws.mkdir()

    fail_proc = subprocess.CompletedProcess(
        ["py", "script.py"],
        1,
        "",
        "ModuleNotFoundError: No module named 'seaborn'\n",
    )
    ok_proc = subprocess.CompletedProcess(
        ["py", "script.py"],
        0,
        "ok\n",
        "",
    )
    calls: list[int] = []

    def run_side_effect(*_a, **_kw):
        calls.append(1)
        return fail_proc if len(calls) == 1 else ok_proc

    pip_ok = subprocess.CompletedProcess([], 0, "Installed.\n", "")

    with (
        patch(
            "backend_app.services.execution.subprocess.run",
            side_effect=run_side_effect,
        ),
        patch(
            "backend_app.services.execution.run_pip_install",
            return_value=pip_ok,
        ) as mock_pip,
    ):
        result = execute_code_safe(
            "import seaborn",
            str(ws),
            "session-1",
            workspace_id="ws-1",
        )

    mock_pip.assert_called_once()
    assert mock_pip.call_args.kwargs["packages"] == ["seaborn"]
    assert "[auto-pip]" in result
    assert "ok" in result
