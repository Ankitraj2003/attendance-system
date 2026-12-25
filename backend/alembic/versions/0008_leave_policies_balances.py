"""Add additive leave_policies, employee_leave_balances, and leave_balance_transactions tables.

Revision ID: 0008_leave_policies_balances
Revises: 0007_letter_templates_docs
Create Date: 2026-12-14 12:16:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "0008_leave_policies_balances"
down_revision: Union[str, None] = "0007_letter_templates_docs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing = set(inspector.get_table_names())

    if "leave_policies" not in existing:
        op.create_table(
            "leave_policies",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("leave_type", sa.String(length=50), unique=True, nullable=False),
            sa.Column("name", sa.String(length=120), nullable=False),
            sa.Column("annual_quota", sa.Float(), server_default="12.0", nullable=False),
            sa.Column("carry_forward_limit", sa.Float(), server_default="0.0", nullable=False),
            sa.Column("requires_document", sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_leave_policies_leave_type", "leave_policies", ["leave_type"], unique=True)

    if "employee_leave_balances" not in existing:
        op.create_table(
            "employee_leave_balances",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("employee_id", sa.String(length=50), sa.ForeignKey("employees.employee_id", ondelete="CASCADE"), nullable=False),
            sa.Column("leave_type", sa.String(length=50), nullable=False),
            sa.Column("year", sa.Integer(), nullable=False),
            sa.Column("opening_balance", sa.Float(), server_default="0.0", nullable=False),
            sa.Column("accrued_days", sa.Float(), server_default="0.0", nullable=False),
            sa.Column("used_days", sa.Float(), server_default="0.0", nullable=False),
            sa.Column("adjusted_days", sa.Float(), server_default="0.0", nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("employee_id", "leave_type", "year", name="uq_emp_leave_balance_year"),
        )
        op.create_index("ix_employee_leave_balances_employee_id", "employee_leave_balances", ["employee_id"])

    if "leave_balance_transactions" not in existing:
        op.create_table(
            "leave_balance_transactions",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("employee_id", sa.String(length=50), sa.ForeignKey("employees.employee_id", ondelete="CASCADE"), nullable=False),
            sa.Column("leave_type", sa.String(length=50), nullable=False),
            sa.Column("year", sa.Integer(), nullable=False),
            sa.Column("transaction_type", sa.String(length=30), nullable=False),
            sa.Column("days_delta", sa.Float(), nullable=False),
            sa.Column("related_leave_request_id", sa.Integer(), sa.ForeignKey("leave_requests.id", ondelete="SET NULL"), nullable=True),
            sa.Column("remarks", sa.Text(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_leave_balance_transactions_employee_id", "leave_balance_transactions", ["employee_id"])
        op.create_index("ix_leave_balance_transactions_leave_req_id", "leave_balance_transactions", ["related_leave_request_id"])
        op.create_index(
            "uq_leave_tx_request_type",
            "leave_balance_transactions",
            ["related_leave_request_id", "transaction_type"],
            unique=True,
            postgresql_where=sa.text("related_leave_request_id IS NOT NULL"),
            sqlite_where=sa.text("related_leave_request_id IS NOT NULL"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    existing = set(inspect(bind).get_table_names())
    for tbl in ("leave_balance_transactions", "employee_leave_balances", "leave_policies"):
        if tbl in existing:
            op.drop_table(tbl)
