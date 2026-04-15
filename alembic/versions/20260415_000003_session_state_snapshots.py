from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision = "20260415_000003"
down_revision = "20260414_000002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "session_state_snapshots",
        sa.Column("snapshot_id", sa.String(length=36), primary_key=True, nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("session_id", sa.String(length=128), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False, server_default="redis_messages"),
        sa.Column("message_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.user_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.workspace_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["session_id"], ["sessions.session_id"], ondelete="CASCADE"),
    )
    op.create_index("ix_session_state_snapshots_user_id", "session_state_snapshots", ["user_id"])
    op.create_index(
        "ix_session_state_snapshots_workspace_id", "session_state_snapshots", ["workspace_id"]
    )
    op.create_index("ix_session_state_snapshots_session_id", "session_state_snapshots", ["session_id"])
    op.create_index("ix_session_state_snapshots_source", "session_state_snapshots", ["source"])


def downgrade() -> None:
    op.drop_index("ix_session_state_snapshots_source", table_name="session_state_snapshots")
    op.drop_index("ix_session_state_snapshots_session_id", table_name="session_state_snapshots")
    op.drop_index("ix_session_state_snapshots_workspace_id", table_name="session_state_snapshots")
    op.drop_index("ix_session_state_snapshots_user_id", table_name="session_state_snapshots")
    op.drop_table("session_state_snapshots")

