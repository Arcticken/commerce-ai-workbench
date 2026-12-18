"""Add AI assistant chat messages and daily quota fields

Revision ID: b7d2e9f41c05
Revises: c4f8a1e27b93
Create Date: 2026-12-17 00:00:00.000000

"""
import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "b7d2e9f41c05"
down_revision = "c4f8a1e27b93"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "user",
        sa.Column(
            "daily_chat_count", sa.Integer(), nullable=False, server_default="0"
        ),
    )
    op.add_column("user", sa.Column("last_chat_date", sa.Date(), nullable=True))

    op.create_table(
        "chatmessage",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "role", sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False
        ),
        sa.Column("content", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_chatmessage_owner_id"), "chatmessage", ["owner_id"], unique=False
    )


def downgrade():
    op.drop_index(op.f("ix_chatmessage_owner_id"), table_name="chatmessage")
    op.drop_table("chatmessage")
    op.drop_column("user", "last_chat_date")
    op.drop_column("user", "daily_chat_count")
