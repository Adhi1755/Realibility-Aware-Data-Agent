"""audit_results

Revision ID: 0004
Revises: 0003
Create Date: 2026-10-10
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

VERDICTS = ("PASS", "PASS_WITH_WARNING", "FAIL")


def upgrade() -> None:
    op.create_table(
        "audit_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("analysis_id", sa.Uuid(), nullable=False),
        sa.Column("verdict", sa.Enum(*VERDICTS, native_enum=False, length=20), nullable=False),
        sa.Column("deterministic_verdict", sa.Enum(*VERDICTS, native_enum=False, length=20), nullable=False),
        sa.Column("checks", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("reproducibility", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("llm_status", sa.String(length=20), nullable=False),
        sa.Column("llm_model", sa.String(length=100), nullable=True),
        sa.Column("llm_review", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("llm_error", sa.Text(), nullable=True),
        sa.Column("failure_reasons", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("warnings", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["analysis_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["analysis_id"], ["analyses.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("run_id", name="uq_audit_results_run"),
    )
    op.create_index("ix_audit_results_analysis_id", "audit_results", ["analysis_id"])


def downgrade() -> None:
    op.drop_index("ix_audit_results_analysis_id", table_name="audit_results")
    op.drop_table("audit_results")
