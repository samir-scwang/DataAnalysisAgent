# Backend `services/` — boundaries & extension points

This folder contains the backend “service layer”: stateless (or narrowly stateful) functions that implement domain logic used by the FastAPI routes.

The goal of this README is to help a new contributor answer: **“I want to change X — which file/function should I touch?”**

## Map (what lives where)

- **Chat + streaming + tool-like execution**
  - `chat.py`
    - Builds runtime config (provider/model/api base/key, temperature)
    - Parses/streams structured tags (`<Analyze>`, `<Code>`, `<Answer>`, …)
    - Orchestrates “execute code” loop by calling `execution.py`

- **Code execution (local vs docker) + artifacts**
  - `execution.py`
    - `execute_code_safe(...)`: the single entry for running Python code
    - `persist_step_script(...)`: writes each execution step as a runnable script under `generated/`
    - `collect_artifact_paths(...)` + `build_file_block(...)`: determines generated artifacts and returns `<File>` block pointing at downloadable URLs
  - `sandbox_env.py`
    - Resolves the workspace-local `.sandbox/venv`
    - Builds sanitized subprocess environments
    - Provides workspace env mutation locks for future `pip install` / env updates
  - `command_history.py`
    - Append-only structured command/event helpers (`command_started`, `command_finished`, `script_generated`, etc.)
    - Session-scoped command history loading from workspace metadata
  - `docker_executor.py`
    - Docker execution backend (image/container lifecycle, running python inside container)

- **Workspace filesystem + preview + tree**
  - `workspace.py`
    - Session workspace root resolution (`get_session_workspace`, `resolve_workspace_root`, …)
    - Preview/download URL building (`build_preview_url`, `build_download_url`)
    - File listing + tree building + upload/move/delete/clear
    - File type + preview payload building (tables, sqlite, text, etc.)
    - “Generated artifacts index” (`.deepanalyze_generated.json`) for marking AI-generated files

- **Export**
  - `exporter.py`
    - Extracts `<Analyze>/<Code>/...` sections from messages
    - Generates Markdown and (optionally) PDF via Pandoc/XeLaTeX

- **Auth / sessions**
  - `auth_service.py`, `jwt_service.py`, `passwords.py`, `auth_rate_limit.py`
    - Registration/login, password hashing, JWT minting, rate-limits
  - `session_store.py`
    - Redis-backed session metadata + messages persistence

## Common “how do I…” recipes

### Add a new workspace preview type (new file extension / renderer)

Start in `workspace.py`:

- **File type classification**: search for `classify_file_type(`.
- **Preview response construction**: search for `preview_workspace_file(` / `get_workspace_file_response(`.
- **Icon mapping**: search for `get_file_icon(`.

Typical workflow:

- Add extension to the allowlist (see `backend_app/settings.py`, search `PREVIEWABLE_EXTENSIONS`).
- Extend classification/preview builder to produce a JSON payload that the frontend preview UI already understands, or add a new payload shape and then update the frontend preview renderer.

### Change where “generated files” are tracked

Start in `workspace.py`:

- The generated index file is `GENERATED_INDEX_FILENAME = ".deepanalyze_generated.json"`.
- Registration entry: `register_generated_paths(session_id, rel_paths)`.

`execution.py` writes generated artifacts into `generated/` and updates the index via `register_generated_paths(...)`.

### Change execution mode behavior (local vs docker)

Start in `execution.py`:

- Main entry: `execute_code_safe(...)`.
- Docker fork: `settings.use_docker_execution` toggles `docker_executor.py` path.
- Workspace-local python/env resolution: `sandbox_env.py`
- Structured command event log: `command_history.py`

If you need different runtime dependencies or container behavior, the extension point is `docker_executor.py` (image name, volumes, execution command, etc.).

### Adjust structured tag parsing / streaming behavior

Start in `chat.py`:

- Tag vocabulary: `STRUCTURED_TAG_NAMES`
- Open-tag detection: `STRUCTURED_OPEN_TAG_RE`
- Stop sequences: `REMOTE_STOP_SEQUENCES`

When adding a new tag, you must update both backend parsing and the frontend streaming renderer (see `frontend/components/three-panel-interface.tsx`, search `AnalysisSection`).

### Change export (Markdown/PDF)

Start in `exporter.py`:

- Extraction: `extract_sections_from_messages(...)`
- PDF details: search `PDF_EXPORT_BASE_ARGS`, `_classify_pdf_export_failure(...)`

If export needs to include new “artifact types”, ensure `execution.py` produces the correct `<File>` block and that the exporter preserves it in markdown.

## “Big boundaries” (what should *not* live here)

- **HTTP route wiring / request validation**: should be in the FastAPI routers/controllers (outside `services/`).
- **Database repositories / SQL**: should stay in repositories/models (outside `services/`), with `services/` composing them.
- **Frontend rendering concerns**: do not encode UI-specific formatting here unless it is part of a stable protocol (e.g., the structured tag contract).

