"""Add additive company_assets, asset_assignments, and exit_cases tables.

Revision ID: 0009_assets_and_exit_mgmt
Revises: 0008_leave_policies_balances
Create Date: 2026-12-14
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "0009_assets_and_exit_mgmt"
down_revision: Union[str, None] = "0008_leave_policies_balances"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing = set(inspector.get_table_names())

    if "company_assets" not in existing:
        op.create_table(
            "company_assets",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("asset_tag", sa.String(length=64), nullable=False),
            sa.Column("category", sa.String(length=50), nullable=False),
            sa.Column("brand_model", sa.String(length=150), nullable=False),
            sa.Column("serial_number", sa.String(length=120), nullable=True),
            sa.Column("status", sa.String(length=30), nullable=False, server_default="AVAILABLE"),
            sa.Column("assigned_employee_id", sa.String(length=50), sa.ForeignKey("employees.employee_id", ondelete="SET NULL"), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_company_assets_asset_tag", "company_assets", ["asset_tag"], unique=True)
        op.create_index("ix_company_assets_assigned_employee_id", "company_assets", ["assigned_employee_id"])

    if "asset_assignments" not in existing:
        op.create_table(
            "asset_assignments",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("asset_id", sa.Integer(), sa.ForeignKey("company_assets.id", ondelete="CASCADE"), nullable=False),
            sa.Column("employee_id", sa.String(length=50), sa.ForeignKey("employees.employee_id", ondelete="CASCADE"), nullable=False),
            sa.Column("assigned_date", sa.Date(), nullable=False),
            sa.Column("returned_date", sa.Date(), nullable=True),
            sa.Column("condition_on_issue", sa.String(length=100), nullable=False, server_default="GOOD"),
            sa.Column("condition_on_return", sa.String(length=100), nullable=True),
            sa.Column("status", sa.String(length=30), nullable=False, server_default="ASSIGNED"),
            sa.Column("assigned_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("returned_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_asset_assignments_asset_id", "asset_assignments", ["asset_id"])
        op.create_index("ix_asset_assignments_employee_id", "asset_assignments", ["employee_id"])

    if "exit_cases" not in existing:
        op.create_table(
            "exit_cases",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("employee_id", sa.String(length=50), sa.ForeignKey("employees.employee_id", ondelete="CASCADE"), nullable=False),
            sa.Column("resignation_date", sa.Date(), nullable=False),
            sa.Column("last_working_date", sa.Date(), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False),
            sa.Column("status", sa.String(length=30), nullable=False, server_default="CLEARANCE_PENDING"),
            sa.Column("assets_cleared", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("it_access_revoked", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("knowledge_transfer_done", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("hr_exit_interview_done", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("remarks", sa.Text(), nullable=True),
            sa.Column("initiated_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("completed_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_exit_cases_employee_id", "exit_cases", ["employee_id"])


def downgrade() -> None:
    pass
