## ADR 0001: Session persistence boundary and LangGraph adoption plan

### Status

Accepted (2026-04-15)

### Context

The backend currently has two session entrypoints:

- `backend_app/services/session_store.py` (legacy): **Redis** stores session metadata + chat messages.
- `backend_app/services/workspace_session_store.py` (workspace): **MySQL** stores workspace/session metadata (`workspaces`, `sessions`), but chat messages are still stored in **Redis** using the legacy message key.

In parallel, the product roadmap includes adopting **LangGraph** persistence primitives:

- **Checkpointer**: durable checkpointing of graph execution state for resume/replay.
- **Store**: long-term memory / key-value document store (semantic memories, user profile, etc.).

Risk: if we introduce LangGraph checkpointer/store without explicitly defining ownership, we can end up with two (or more) “truth sources”:

- Redis message list used for UI display
- MySQL session metadata used for ordering/title
- LangGraph graph state used for resume
- LangGraph store used for long-term memory

This ADR clarifies ownership and sets a minimal transition plan that keeps behavior stable while enabling observability and rollback.

### Decision

#### Ownership (what is the truth source for what)

- **Session metadata (title, updated_at, workspace binding)**:
  - **Truth source**: **MySQL** tables `workspaces` + `sessions`.
  - **Write path**: `workspace_session_store.*` (via repositories).
  - **Read path**: workspace APIs (`/v1/workspaces/...`).

- **Message display history (what the frontend shows in the chat transcript)**:
  - **Short-term truth source**: **Redis** message list keyed by `session_id`.
  - **Reason**: current frontend contract expects “messages[]” and current services already normalize message shape.
  - **Boundary**: UI transcript ≠ graph internal state; it’s a display log.

- **Graph execution state (resumability, tool loop state, in-flight nodes, etc.)**:
  - **Short-term**: **not yet present** in this repo; avoid introducing a second truth source silently.
  - **Long-term truth source**: **LangGraph checkpointer** (backed by a DB that supports transactional writes).
  - **Rule**: graph state is *not* read by the UI directly; it’s operational state.

- **Long-term memory (durable “facts”, preferences, extracted knowledge)**:
  - **Long-term truth source**: **LangGraph Store** (or a dedicated memory DB), **not Redis messages**.
  - **Rule**: memory is derived from messages/graph outcomes, not the transcript itself.

#### Dual-write policy

- **Short-term**: do **not** dual-write “truth” across Redis and a future LangGraph checkpointer/store.
- Instead, implement a **one-way projection** for observability:
  - keep Redis as the *UI transcript truth source* for now
  - append a MySQL snapshot row for each message-save to create an audit trail and make future migrations safer

This avoids attempting multi-store atomicity (Redis + MySQL) as “truth” while still giving us durability and debuggability.

#### Long-term target

When LangGraph is introduced:

- **Graph state** becomes the sole truth for resumability, tool execution, and agent state.
- **UI transcript** remains an append-only display log (could still be stored in DB, but does not drive execution).
- **Memory** lives in Store and is explicitly managed (summarization/extraction pipeline).

### Migration boundary (what changes where)

Current boundaries:

- `session_store.py`:
  - Redis-only sessions (no workspace).
  - Treat as legacy compatibility. Do not entangle with LangGraph persistence.

- `workspace_session_store.py`:
  - MySQL: session meta (title, timestamps, workspace binding).
  - Redis: messages list (UI transcript).
  - This is the correct integration point to add “projection snapshots” and later LangGraph checkpointer wiring.

- `command_events` (`backend_app/services/command_history.py`, `backend_app/repositories/command_events.py`):
  - MySQL + optional workspace-local jsonl.
  - It is **execution telemetry**, not message truth.
  - Should remain append-only; can be correlated via `(user_id, workspace_id, session_id)`.

### Minimal transition (implemented now)

We add a new MySQL table `session_state_snapshots` and write a snapshot on:

- `create_workspace_session`
- `save_workspace_session_messages`

Properties:

- **Write-only** from message save path (projection).
- **Not used on reads** (no behavior change).
- **Purpose**: observability, forensics, migration safety, and rollback.

### Recovery & rollback

#### Recovery scenarios

- Redis data loss / eviction:
  - Impact: UI transcript missing.
  - Mitigation: latest `session_state_snapshots` can be used to reconstruct Redis messages (manual or future automated restore job).

- MySQL unavailable but Redis available:
  - Impact: snapshot writes fail; UI still works.
  - Current behavior: request will fail if the route requires DB session; for workspace routes, MySQL is already required.

#### Rollback plan

- To revert the transition:
  - Stop writing snapshots (remove calls).
  - Keep the `session_state_snapshots` table (harmless) or drop via alembic downgrade.

#### Consistency risks (explicitly accepted)

- Snapshot write and Redis write are **not atomic across stores**.
  - Accepted because snapshots are *not truth* and not used for reads.
  - Expected failure mode: missing snapshot rows or snapshots that lag Redis by one write.

### Consequences

- Team clarity: “session meta vs UI transcript vs graph state vs memory” are owned by different systems with explicit truth sources.
- We gain a durable audit trail for message writes without forcing premature LangGraph decisions.
- When LangGraph lands, we can choose:
  - DB-backed checkpointer + store as execution/memory truth
  - keep transcript as display log (Redis or DB), without conflating it with execution state

