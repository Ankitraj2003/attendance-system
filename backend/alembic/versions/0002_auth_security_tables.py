"""Add auth security columns on users and auth_throttle_state, user_sessions, password_reset_tokens tables.

Revision ID: 0002_auth_security_tables
Revises: 0001_baseline_token_version
Create Date: 2026-12-14 10:15:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "0002_auth_security_tables"
down_revision: Union[str, None] = "0001_baseline_token_version"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "users" in existing_tables:
        user_cols = {c["name"] for c in inspector.get_columns("users")}
        if "email_verified_at" not in user_cols:
            op.add_column("users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True))
        if "must_change_password" not in user_cols:
            op.add_column(
                "users",
                sa.Column("must_change_password", sa.Boolean(), server_default=sa.false(), nullable=False),
            )
        if "password_changed_at" not in user_cols:
            op.add_column("users", sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True))
        if "last_login_at" not in user_cols:
            op.add_column("users", sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True))
        if "mfa_enabled" not in user_cols:
            op.add_column(
                "users",
                sa.Column("mfa_enabled", sa.Boolean(), server_default=sa.false(), nullable=False),
            )
        if "mfa_secret_enc" not in user_cols:
            op.add_column("users", sa.Column("mfa_secret_enc", sa.String(length=255), nullable=True))

    if "auth_throttle_state" not in existing_tables:
        op.create_table(
            "auth_throttle_state",
            sa.Column("subject_key_hash", sa.String(length=128), primary_key=True),
            sa.Column("failed_count", sa.Integer(), server_default="0", nullable=False),
            sa.Column("window_started_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )

    if "user_sessions" not in existing_tables:
        op.create_table(
            "user_sessions",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("session_id", sa.String(length=64), unique=True, nullable=False),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("refresh_token_hash", sa.String(length=128), unique=True, nullable=False),
            sa.Column("ip_address", sa.String(length=100), nullable=True),
            sa.Column("user_agent", sa.String(length=255), nullable=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_activity_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_user_sessions_session_id", "user_sessions", ["session_id"], unique=True)
        op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"], unique=False)
        op.create_index("ix_user_sessions_refresh_token_hash", "user_sessions", ["refresh_token_hash"], unique=True)

    if "password_reset_tokens" not in existing_tables:
        op.create_table(
            "password_reset_tokens",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("token_hash", sa.String(length=128), unique=True, nullable=False),
            sa.Column("initiated_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_password_reset_tokens_user_id", "password_reset_tokens", ["user_id"], unique=False)
        op.create_index("ix_password_reset_tokens_token_hash", "password_reset_tokens", ["token_hash"], unique=True)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "password_reset_tokens" in existing_tables:
        op.drop_table("password_reset_tokens")
    if "user_sessions" in existing_tables:
        op.drop_table("user_sessions")
    if "auth_throttle_state" in existing_tables:
        op.drop_table("auth_throttle_state")

    if "users" in existing_tables:
        user_cols = {c["name"] for c in inspector.get_columns("users")}
        for col in ("mfa_secret_enc", "mfa_enabled", "last_login_at", "password_changed_at", "must_change_password", "email_verified_at"):
            if col in user_cols:
                op.drop_column("users", col)
