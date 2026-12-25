"""Add additive recruitment, onboarding, and intern management tables.

Revision ID: 0006_recruitment_onboarding
Revises: 0005_employee_documents
Create Date: 2026-12-14 11:53:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "0006_recruitment_onboarding"
down_revision: Union[str, None] = "0005_employee_documents"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing = set(inspector.get_table_names())

    if "job_openings" not in existing:
        op.create_table(
            "job_openings",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("title", sa.String(length=150), nullable=False),
            sa.Column("department", sa.String(length=100), nullable=False),
            sa.Column("employment_type", sa.String(length=50), server_default="FULL_TIME", nullable=False),
            sa.Column("vacancies", sa.Integer(), server_default="1", nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("status", sa.String(length=30), server_default="OPEN", nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_job_openings_department", "job_openings", ["department"])
        op.create_index("ix_job_openings_status", "job_openings", ["status"])

    if "candidates" not in existing:
        op.create_table(
            "candidates",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("full_name", sa.String(length=150), nullable=False),
            sa.Column("email", sa.String(length=255), nullable=False),
            sa.Column("phone", sa.String(length=30), nullable=True),
            sa.Column("candidate_type", sa.String(length=30), server_default="EMPLOYEE", nullable=False),
            sa.Column("source", sa.String(length=100), nullable=True),
            sa.Column("resume_filename", sa.String(length=255), nullable=True),
            sa.Column("resume_storage_path", sa.String(length=500), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_candidates_email", "candidates", ["email"])

    if "applications" not in existing:
        op.create_table(
            "applications",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("candidate_id", sa.Integer(), sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=False),
            sa.Column("job_opening_id", sa.Integer(), sa.ForeignKey("job_openings.id", ondelete="CASCADE"), nullable=False),
            sa.Column("stage", sa.String(length=30), server_default="APPLIED", nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("converted_employee_id", sa.String(length=50), sa.ForeignKey("employees.employee_id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_applications_candidate_id", "applications", ["candidate_id"])
        op.create_index("ix_applications_job_opening_id", "applications", ["job_opening_id"])
        op.create_index("ix_applications_stage", "applications", ["stage"])

    if "interviews" not in existing:
        op.create_table(
            "interviews",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
            sa.Column("interviewer_name", sa.String(length=150), nullable=False),
            sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("mode", sa.String(length=30), server_default="ONLINE", nullable=False),
            sa.Column("feedback", sa.Text(), nullable=True),
            sa.Column("rating", sa.Integer(), nullable=True),
            sa.Column("decision", sa.String(length=30), server_default="PENDING", nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_interviews_application_id", "interviews", ["application_id"])

    if "onboarding_tasks" not in existing:
        op.create_table(
            "onboarding_tasks",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("employee_id", sa.String(length=50), sa.ForeignKey("employees.employee_id", ondelete="CASCADE"), nullable=True),
            sa.Column("application_id", sa.Integer(), sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=True),
            sa.Column("task_title", sa.String(length=200), nullable=False),
            sa.Column("category", sa.String(length=50), server_default="ORIENTATION", nullable=False),
            sa.Column("status", sa.String(length=30), server_default="PENDING", nullable=False),
            sa.Column("due_date", sa.Date(), nullable=True),
            sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_onboarding_tasks_employee_id", "onboarding_tasks", ["employee_id"])
        op.create_index("ix_onboarding_tasks_application_id", "onboarding_tasks", ["application_id"])


def downgrade() -> None:
    bind = op.get_bind()
    existing = set(inspect(bind).get_table_names())
    for tbl in ("onboarding_tasks", "interviews", "applications", "candidates", "job_openings"):
        if tbl in existing:
            op.drop_table(tbl)
