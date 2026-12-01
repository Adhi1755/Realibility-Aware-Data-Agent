"""local accounts and dataset ownership

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-11
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: Union[str, None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("email"),
    )
    # Nullable: datasets uploaded before accounts existed have no owner until the first account adopts them.
    op.add_column("datasets", sa.Column("owner_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_datasets_owner_id_users", "datasets", "users", ["owner_id"], ["id"], ondelete="CASCADE")
    op.create_index("ix_datasets_owner_id", "datasets", ["owner_id"])


def downgrade() -> None:
    op.drop_index("ix_datasets_owner_id", table_name="datasets")
    op.drop_constraint("fk_datasets_owner_id_users", "datasets", type_="foreignkey")
    op.drop_column("datasets", "owner_id")
    op.drop_table("users")
