from __future__ import annotations

import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from .command_history import (
    append_workspace_command_event,
    create_workspace_command_event,
    persist_command_finished_metadata,
    persist_command_started_metadata,
)
from .docker_executor import ensure_execution_backend_ready, execute_python_in_docker
from .sandbox_env import (
    build_sandbox_env,
    is_safe_pip_package_token,
    normalize_pip_package_name,
    parse_missing_pip_module,
    resolve_workspace_python,
    run_pip_install,
)
from .workspace import (
    build_download_url,
    build_v1_workspace_download_url,
    register_generated_paths,
    uniquify_path,
)
from ..errors import AppError, map_exception
from ..settings import IMAGE_EXTENSIONS, settings


def _safe_step_label(step_label: str) -> str:
    raw = "".join(ch.lower() if ch.isalnum() else "_" for ch in (step_label or "analysis"))
    cleaned = "_".join(segment for segment in raw.split("_") if segment)
    return cleaned or "analysis"


def _next_step_script_number(generated_root: Path) -> int:
    max_index = 0
    for candidate in generated_root.glob("step_*_*.py"):
        parts = candidate.stem.split("_", 2)
        if len(parts) < 3:
            continue
        try:
            max_index = max(max_index, int(parts[1]))
        except ValueError:
            continue
    return max_index + 1


def persist_step_script(
    code_str: str,
    workspace_dir: str,
    session_id: str,
    *,
    step_label: str = "analysis",
) -> Path:
    workspace_root = Path(workspace_dir).resolve()
    generated_root = workspace_root / "generated"
    generated_root.mkdir(parents=True, exist_ok=True)

    step_number = _next_step_script_number(generated_root)
    script_path = uniquify_path(
        generated_root / f"step_{step_number:02d}_{_safe_step_label(step_label)}.py"
    )
    script_path.write_text(code_str.rstrip() + "\n", encoding="utf-8")

    rel_path = script_path.relative_to(workspace_root).as_posix()
    register_generated_paths(str(workspace_root), [rel_path])
    append_workspace_command_event(
        workspace_dir,
        create_workspace_command_event(
            event_type="script_generated",
            session_id=session_id,
            command_text=str(script_path.name),
            command_kind="python",
            generated_file_relpath=rel_path,
            status="completed",
            finished_at=datetime.now(timezone.utc).isoformat(),
        ),
    )
    return script_path


def _relative_to_workspace(path: Path, workspace_root: Path) -> str:
    try:
        return path.resolve().relative_to(workspace_root.resolve()).as_posix()
    except Exception:
        return path.name


def _excerpt(text: str | None, max_chars: int = 4000) -> str | None:
    if text is None:
        return None
    if len(text) <= max_chars:
        return text
    return f"{text[:max_chars]}…"


def execute_code_safe(
    code_str: str,
    workspace_dir: str,
    session_id: str = "default",
    timeout_sec: int | None = None,
    *,
    workspace_id: str | None = None,
    user_id: str | None = None,
) -> str:
    timeout_sec = timeout_sec or settings.execution_timeout_sec
    exec_cwd = os.path.abspath(workspace_dir)
    os.makedirs(exec_cwd, exist_ok=True)
    workspace_root = Path(exec_cwd).resolve()
    command_scope_id = workspace_id or session_id
    step_script_path = persist_step_script(code_str, exec_cwd, session_id)
    rel_script_path = _relative_to_workspace(step_script_path, workspace_root)
    interpreter_path = ""
    command_text = ""
    try:
        if settings.use_docker_execution:
            ensure_execution_backend_ready(session_id)
            command_text = f"docker:{rel_script_path}"
        else:
            python_path = resolve_workspace_python(exec_cwd)
            interpreter_path = str(python_path)
            command_text = f"{python_path.name} {rel_script_path}"

        append_workspace_command_event(
            exec_cwd,
            create_workspace_command_event(
                event_type="command_started",
                session_id=session_id,
                workspace_id=command_scope_id,
                user_id=user_id or "",
                command_text=command_text,
                command_kind="python",
                cwd_relpath=".",
                interpreter_path=interpreter_path,
                status="running",
                generated_file_relpath=rel_script_path,
            ),
        )
        if user_id and workspace_id:
            persist_command_started_metadata(
                user_id=user_id,
                workspace_id=workspace_id,
                session_id=session_id,
                command_text=command_text,
                command_kind="python",
                cwd_relpath=".",
                interpreter_path=interpreter_path,
                metadata={"generated_file_relpath": rel_script_path},
            )
        if settings.use_docker_execution:
            execution_output = execute_python_in_docker(
                str(step_script_path),
                exec_cwd,
                timeout_sec,
                session_id,
            )
            append_workspace_command_event(
                exec_cwd,
                create_workspace_command_event(
                    event_type="command_finished",
                    session_id=session_id,
                    workspace_id=command_scope_id,
                    user_id=user_id or "",
                    command_text=command_text,
                    command_kind="python",
                    cwd_relpath=".",
                    interpreter_path=interpreter_path,
                    status="completed",
                    exit_code=0,
                    stdout_excerpt=_excerpt(execution_output),
                    generated_file_relpath=rel_script_path,
                    finished_at=datetime.now(timezone.utc).isoformat(),
                ),
            )
            if user_id and workspace_id:
                persist_command_finished_metadata(
                    user_id=user_id,
                    workspace_id=workspace_id,
                    session_id=session_id,
                    command_text=command_text,
                    command_kind="python",
                    cwd_relpath=".",
                    interpreter_path=interpreter_path,
                    status="completed",
                    exit_code=0,
                    stdout_excerpt=execution_output,
                    generated_file_relpath=rel_script_path,
                    metadata={"generated_file_relpath": rel_script_path},
                )
            return execution_output

        child_env = build_sandbox_env(Path(interpreter_path))

        max_subprocess_runs = 1
        if settings.auto_pip_install_on_import_error and not settings.use_docker_execution:
            max_subprocess_runs = 1 + max(0, settings.auto_pip_install_max_rounds)

        extra_pip_log = ""
        completed: subprocess.CompletedProcess[str] | None = None
        for attempt in range(max_subprocess_runs):
            completed = subprocess.run(
                [interpreter_path, str(step_script_path)],
                cwd=exec_cwd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec,
                env=child_env,
            )
            if completed.returncode == 0:
                break
            combined_err = (completed.stdout or "") + (completed.stderr or "")
            if attempt >= max_subprocess_runs - 1:
                break
            missing = parse_missing_pip_module(combined_err)
            if not missing or not is_safe_pip_package_token(missing):
                break
            pkg = normalize_pip_package_name(missing)
            if not is_safe_pip_package_token(pkg):
                break
            try:
                pip_res = run_pip_install(
                    workspace_dir=exec_cwd,
                    workspace_id=command_scope_id,
                    packages=[pkg],
                    session_id=session_id,
                )
            except AppError:
                break
            extra_pip_log += (
                f"\n[auto-pip] pip install {pkg} (exit {pip_res.returncode})\n"
                f"{pip_res.stdout or ''}{pip_res.stderr or ''}"
            )
            if pip_res.returncode != 0:
                break

        assert completed is not None
        stdout = completed.stdout or ""
        stderr = completed.stderr or ""
        if extra_pip_log:
            stdout = f"{extra_pip_log.strip()}\n{stdout}"
        append_workspace_command_event(
            exec_cwd,
            create_workspace_command_event(
                event_type="command_finished",
                session_id=session_id,
                workspace_id=command_scope_id,
                user_id=user_id or "",
                command_text=command_text,
                command_kind="python",
                cwd_relpath=".",
                interpreter_path=interpreter_path,
                status="completed" if completed.returncode == 0 else "failed",
                exit_code=completed.returncode,
                stdout_excerpt=_excerpt(stdout),
                stderr_excerpt=_excerpt(stderr),
                generated_file_relpath=rel_script_path,
                finished_at=datetime.now(timezone.utc).isoformat(),
            ),
        )
        if user_id and workspace_id:
            persist_command_finished_metadata(
                user_id=user_id,
                workspace_id=workspace_id,
                session_id=session_id,
                command_text=command_text,
                command_kind="python",
                cwd_relpath=".",
                interpreter_path=interpreter_path,
                status="completed" if completed.returncode == 0 else "failed",
                exit_code=completed.returncode,
                stdout_excerpt=stdout,
                stderr_excerpt=stderr,
                generated_file_relpath=rel_script_path,
                metadata={"generated_file_relpath": rel_script_path},
            )
        return stdout + stderr
    except subprocess.TimeoutExpired:
        append_workspace_command_event(
            exec_cwd,
            create_workspace_command_event(
                event_type="command_finished",
                session_id=session_id,
                workspace_id=command_scope_id,
                user_id=user_id or "",
                command_text=command_text or rel_script_path,
                command_kind="python",
                cwd_relpath=".",
                interpreter_path=interpreter_path,
                status="timeout",
                generated_file_relpath=rel_script_path,
                metadata={"timeout_sec": timeout_sec},
                finished_at=datetime.now(timezone.utc).isoformat(),
            ),
        )
        if user_id and workspace_id:
            persist_command_finished_metadata(
                user_id=user_id,
                workspace_id=workspace_id,
                session_id=session_id,
                command_text=command_text or rel_script_path,
                command_kind="python",
                cwd_relpath=".",
                interpreter_path=interpreter_path,
                status="timeout",
                generated_file_relpath=rel_script_path,
                metadata={"timeout_sec": timeout_sec, "generated_file_relpath": rel_script_path},
            )
        raise AppError(
            code="EXECUTION_TIMEOUT",
            message="代码执行超时。",
            hint=f"本次超时阈值为 {timeout_sec} 秒；请缩短代码运行时间或增大 `DEEPANALYZE_EXECUTION_TIMEOUT_SEC` 后重试。",
            status_code=504,
            retryable=True,
            details={"session_id": session_id, "timeout_sec": timeout_sec},
        )
    except Exception as exc:
        append_workspace_command_event(
            exec_cwd,
            create_workspace_command_event(
                event_type="execution_error",
                session_id=session_id,
                workspace_id=command_scope_id,
                user_id=user_id or "",
                command_text=command_text or rel_script_path,
                command_kind="python",
                cwd_relpath=".",
                interpreter_path=interpreter_path,
                status="failed",
                stderr_excerpt=_excerpt(str(exc)),
                generated_file_relpath=rel_script_path,
                finished_at=datetime.now(timezone.utc).isoformat(),
            ),
        )
        if user_id and workspace_id:
            persist_command_finished_metadata(
                user_id=user_id,
                workspace_id=workspace_id,
                session_id=session_id,
                command_text=command_text or rel_script_path,
                command_kind="python",
                cwd_relpath=".",
                interpreter_path=interpreter_path,
                status="failed",
                stderr_excerpt=str(exc),
                generated_file_relpath=rel_script_path,
                metadata={"generated_file_relpath": rel_script_path},
            )
        raise map_exception(exc, surface="executor", session_id=session_id) from exc


def snapshot_workspace_files(workspace_dir: str) -> dict[Path, tuple[int, int]]:
    try:
        return {
            path.resolve(): (path.stat().st_size, path.stat().st_mtime_ns)
            for path in Path(workspace_dir).rglob("*")
            if path.is_file()
        }
    except Exception:
        return {}


def collect_artifact_paths(
    before_state: dict[Path, tuple[int, int]],
    after_state: dict[Path, tuple[int, int]],
    generated_dir: str,
    workspace_dir: str,
) -> list[Path]:
    generated_root = Path(generated_dir).resolve()
    generated_root.mkdir(parents=True, exist_ok=True)
    workspace_root = generated_root.parent

    artifact_paths: list[Path] = []
    generated_index_updates: set[str] = set()
    added_paths = sorted([path for path in after_state if path not in before_state], key=str)
    modified_paths = sorted(
        [path for path in after_state if path in before_state and after_state[path] != before_state[path]],
        key=str,
    )

    for path in added_paths:
        try:
            if generated_root not in path.parents:
                dest_path = uniquify_path(generated_root / path.name)
                shutil.copy2(path, dest_path)
                artifact_paths.append(dest_path.resolve())
                generated_index_updates.add(path.resolve().relative_to(workspace_root).as_posix())
                generated_index_updates.add(dest_path.resolve().relative_to(workspace_root).as_posix())
            else:
                artifact_paths.append(path)
                generated_index_updates.add(path.resolve().relative_to(workspace_root).as_posix())
        except Exception:
            artifact_paths.append(path)

    for path in modified_paths:
        try:
            dest_name = f"{path.stem}_modified{path.suffix}"
            dest_path = uniquify_path(generated_root / dest_name)
            shutil.copy2(path, dest_path)
            artifact_paths.append(dest_path.resolve())
            generated_index_updates.add(path.resolve().relative_to(workspace_root).as_posix())
            generated_index_updates.add(dest_path.resolve().relative_to(workspace_root).as_posix())
        except Exception:
            continue

    if generated_index_updates:
        register_generated_paths(str(workspace_root), generated_index_updates)

    return artifact_paths


def build_file_block(
    artifact_paths: list[Path],
    workspace_dir: str,
    url_scope: str,
    *,
    v1_workspace_id: str | None = None,
) -> str:
    if not artifact_paths:
        return ""

    workspace_root = Path(workspace_dir).resolve()
    lines = ["<File>"]
    for path in artifact_paths:
        try:
            rel_path = path.relative_to(workspace_root).as_posix()
        except Exception:
            rel_path = path.name

        if v1_workspace_id:
            url = build_v1_workspace_download_url(v1_workspace_id, rel_path, download=True)
        else:
            url = build_download_url(f"{url_scope}/{rel_path}")
        name = path.name
        lines.append(f"- [{name}]({url})")
        if path.suffix.lower() in IMAGE_EXTENSIONS:
            lines.append(f"![{name}]({url})")
    lines.append("</File>")
    return "\n" + "\n".join(lines) + "\n"
