# Frontend `components/` — extension points (with `ThreePanelInterface`)

This folder contains UI components. The app entry (`frontend/app/page.tsx`) renders **`ThreePanelInterface`**, which is the main “large file” that coordinates:

- left panel (sessions/workspace/config)
- middle panel (chat + streaming blocks)
- right panel (code editor + execution/output + preview dialogs)

The goal of this README is to let a new contributor quickly answer: **“I want to change feature X — where do I edit?”**

## Where the “three panels” come from

- Entry page: `frontend/app/page.tsx` renders `ThreePanelInterface`.
- Main file: `frontend/components/three-panel-interface.tsx`
  - Exports `ThreePanelInterface()`
  - Also defines a few “subcomponents” inside the same file, such as:
    - `CodeBlockView` (code rendering + copy/edit)
    - `ChatMessageItem` (one chat bubble, virtualized-ish rendering)
    - Streaming render helpers (`StreamingMarkdownBlock`, etc.)

## Big-file boundaries inside `three-panel-interface.tsx` (how to navigate)

Use these **search terms** (more stable than line numbers) to jump to the right area:

- **Types / protocol**
  - Search `interface Message` for chat message shape.
  - Search `type WorkspaceNode` for workspace tree nodes.
  - Search `interface AnalysisSection` for streaming-tag section types.

- **API wiring**
  - Search `apiFetch(` to find all backend calls.
  - Search `API_URLS` / `API_CONFIG` to see endpoint names and how URLs are built.
  - Shared fetch wrapper is `frontend/lib/api-client.ts` (adds `Authorization` header if token exists).

- **Theme / persistence**
  - Search `localStorage.getItem("theme")` for theme load.
  - Search `collapsedSections:` / `manualLocks:` for per-session UI state persistence.

- **Sessions**
  - Search `API_URLS.SESSIONS` for session list/create/rename/delete and message persistence calls.

- **Workspace files & tree**
  - Search `API_URLS.WORKSPACE_FILES` for polling and list UI.
  - Search `API_URLS.WORKSPACE_TREE` for tree fetch and default expansion logic.
  - Search `WORKSPACE_UPLOAD` / `WORKSPACE_MOVE` / `WORKSPACE_DELETE` (by `API_URLS.` usage) for file ops.

- **Preview**
  - Search `previewType` / `previewPayload` for the preview dialog state.
  - Search `setIsPreviewOpen` for open/close flows.

- **Export**
  - Search `EXPORT_REPORT` for report export request + error handling.

## Common “how do I…” recipes

### Add a new backend endpoint call

- Add/adjust endpoint config in `frontend/lib/config.ts` (search `API_URLS` / `ENDPOINTS`).
- Call it from `three-panel-interface.tsx` via `apiFetch(...)`.

If the endpoint requires auth, the token injection happens in `frontend/lib/api-client.ts`.

### Add a new streaming section type (new tag)

Current supported tag list lives on the backend (`backend_app/services/chat.py`, `STRUCTURED_TAG_NAMES`) and the frontend maps those tags to UI sections.

Frontend extension points:

- Search `AnalysisSection` (type union) and extend it.
- Search where the assistant message is parsed into sections (keywords: `Analyze`, `Understand`, `Code`, `Execute`, `Answer`).
- Update the step navigator / collapse logic if the new section should appear there.

Important: you must update backend + frontend together, otherwise the new tag will render as plain text.

### Add a new workspace preview renderer

This is a **backend + frontend contract**:

- Backend decides preview JSON shape (see `backend_app/services/workspace.py`, search `preview_workspace_file`).
- Frontend decides how to display that shape (search `previewType` / `previewPayload`).

Workflow:

- Implement backend preview payload.
- In the frontend, extend the preview renderer switch/branch that decides how to show the payload.

### Add a new “generated artifact” UI behavior

Generated artifacts are tracked on the backend and surfaced in file list/tree responses as `is_generated`.

Frontend places to look:

- Search `is_generated` in `three-panel-interface.tsx` to see how generated files are labeled/grouped.
- Bundle downloads live in the left panel; search `bundleDownload` in `textLabels`.

## Why this file is big (and the safe extension style)

`three-panel-interface.tsx` is intentionally a composition root for the demo: it owns cross-panel state (session id, workspace lists, streaming state, preview dialogs).

Safe changes follow this pattern:

- Prefer adding **small pure helpers** (e.g. parsing, mapping) near where they’re used.
- When adding a new feature, implement the backend contract first, then wire a single UI entry point in `ThreePanelInterface`.
- Avoid spreading new state across many nested components unless the feature is stable; this keeps the demo easy to grep.

