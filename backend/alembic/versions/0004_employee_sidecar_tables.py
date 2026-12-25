"""Add additive employee sidecar tables (profile, emergency contacts, education, previous employment, history).

Revision ID: 0004_employee_sidecar_tables
Revises: 0003_rbac_and_account_linking
Create Date: 2026-12-14 10:32:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "0004_employee_sidecar_tables"
down_revision: Union[str, None] = "0003_rbac_and_account_linking"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing = set(inspector.get_table_names())

    if "employee_profile_details" not in existing:
        op.create_table(
            "employee_profile_details",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("employee_id", sa.String(length=50), sa.ForeignKey("employees.employee_id", ondelete="CASCADE"), unique=True, nullable=False),
            sa.Column("phone_number", sa.String(length=30), nullable=True),
            sa.Column("personal_email", sa.String(length=255), nullable=True),
            sa.Column("date_of_birth", sa.Date(), nullable=True),
            sa.Column("gender", sa.String(length=30), nullable=True),
            sa.Column("current_address", sa.Text(), nullable=True),
            sa.Column("permanent_address", sa.Text(), nullable=True),
            sa.Column("blood_group", sa.String(length=15), nullable=True),
            sa.Column("bio", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_employee_profile_details_employee_id", "employee_profile_details", ["employee_id"], unique=True)

    if "employee_emergency_contacts" not in existing:
        op.create_table(
            "employee_emergency_contacts",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("employee_id", sa.String(length=50), sa.ForeignKey("employees.employee_id", ondelete="CASCADE"), nullable=False),
            sa.Column("contact_name", sa.String(length=150), nullable=False),
            sa.Column("relationship_type", sa.String(length=60), nullable=False),
            sa.Column("phone_number", sa.String(length=30), nullable=False),
            sa.Column("alternate_phone", sa.String(length=30), nullable=True),
            sa.Column("is_primary", sa.Boolean(), server_default=sa.true(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_employee_emergency_contacts_employee_id", "employee_emergency_contacts", ["employee_id"])

    if "employee_education_records" not in existing:
        op.create_table(
            "employee_education_records",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("employee_id", sa.String(length=50), sa.ForeignKey("employees.employee_id", ondelete="CASCADE"), nullable=False),
            sa.Column("qualification", sa.String(length=150), nullable=False),
            sa.Column("institution", sa.String(length=200), nullable=False),
            sa.Column("field_of_study", sa.String(length=150), nullable=True),
            sa.Column("graduation_year", sa.Integer(), nullable=True),
            sa.Column("verification_status", sa.String(length=30), server_default="PENDING", nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_employee_education_records_employee_id", "employee_education_records", ["employee_id"])

    if "employee_previous_employment" not in existing:
        op.create_table(
            "employee_previous_employment",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("employee_id", sa.String(length=50), sa.ForeignKey("employees.employee_id", ondelete="CASCADE"), nullable=False),
            sa.Column("employer_name", sa.String(length=200), nullable=False),
            sa.Column("designation", sa.String(length=150), nullable=False),
            sa.Column("start_date", sa.Date(), nullable=True),
            sa.Column("end_date", sa.Date(), nullable=True),
            sa.Column("verification_status", sa.String(length=30), server_default="PENDING", nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_employee_previous_employment_employee_id", "employee_previous_employment", ["employee_id"])

    if "employment_history" not in existing:
        op.create_table(
            "employment_history",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("employee_id", sa.String(length=50), sa.ForeignKey("employees.employee_id", ondelete="CASCADE"), nullable=False),
            sa.Column("change_type", sa.String(length=50), nullable=False),
            sa.Column("department", sa.String(length=100), nullable=False),
            sa.Column("designation", sa.String(length=100), nullable=False),
            sa.Column("manager_employee_id", sa.String(length=50), sa.ForeignKey("employees.employee_id", ondelete="SET NULL"), nullable=True),
            sa.Column("employment_status", sa.String(length=50), nullable=False),
            sa.Column("effective_date", sa.Date(), nullable=False),
            sa.Column("remarks", sa.Text(), nullable=True),
            sa.Column("recorded_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_employment_history_employee_id", "employment_history", ["employee_id"])


def downgrade() -> None:
    bind = op.get_bind()
    existing = set(inspect(bind).get_table_names())
    for tbl in (
        "employment_history",
        "employee_previous_employment",
        "employee_education_records",
        "employee_emergency_contacts",
        "employee_profile_details",
    ):
        if tbl in existing:
            op.drop_table(tbl)
