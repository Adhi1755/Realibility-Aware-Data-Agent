"""analysis_runs and multiverse columns on analyses

Revision ID: 0003
Revises: 0002
Create Date: 2026-10-09
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "analyses",
        sa.Column(
            "multiverse_status",
            sa.Enum("not_started", "running", "completed", "failed", "cancelled", native_enum=False, length=20),
            server_default="not_started",
            nullable=False,
        ),
    )
    op.add_column("analyses", sa.Column("multiverse_config", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("analyses", sa.Column("multiverse_started_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("analyses", sa.Column("multiverse_finished_at", sa.DateTime(timezone=True), nullable=True))

    op.create_table(
        "analysis_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("run_index", sa.Integer(), nullable=False),
        sa.Column("is_baseline", sa.Boolean(), nullable=False),
        sa.Column("spec_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.Enum("queued", "running", "completed", "failed", "audited", "rejected", native_enum=False, length=20),
            nullable=False,
        ),
        sa.Column("specification", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("error_details", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("duration_ms", sa.Float(), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["analysis_id"], ["analyses.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("analysis_id", "spec_hash", name="uq_analysis_runs_analysis_spec"),
    )
    op.create_index("ix_analysis_runs_analysis_id_status", "analysis_runs", ["analysis_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_analysis_runs_analysis_id_status", table_name="analysis_runs")
    op.drop_table("analysis_runs")
    for col in ("multiverse_finished_at", "multiverse_started_at", "multiverse_config", "multiverse_status"):
        op.drop_column("analyses", col)
