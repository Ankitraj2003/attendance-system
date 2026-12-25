"""Add additive document_templates and generated_documents tables for letterhead & letter management.

Revision ID: 0007_letter_templates_and_documents
Revises: 0006_recruitment_onboarding
Create Date: 2026-12-14 12:00:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "0007_letter_templates_docs"
down_revision: Union[str, None] = "0006_recruitment_onboarding"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing = set(inspector.get_table_names())

    if "document_templates" not in existing:
        op.create_table(
            "document_templates",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("name", sa.String(length=200), nullable=False),
            sa.Column("document_type", sa.String(length=50), nullable=False),
            sa.Column("target_audience", sa.String(length=30), server_default="BOTH", nullable=False),
            sa.Column("version", sa.Integer(), server_default="1", nullable=False),
            sa.Column("original_filename", sa.String(length=255), nullable=False),
            sa.Column("stored_filename", sa.String(length=255), unique=True, nullable=False),
            sa.Column("storage_path", sa.String(length=500), nullable=False),
            sa.Column("sha256_checksum", sa.String(length=64), nullable=False),
            sa.Column("detected_placeholders", sa.Text(), nullable=True),
            sa.Column("is_active", sa.Boolean(), server_default=sa.false(), nullable=False),
            sa.Column("uploaded_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("approved_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_document_templates_document_type", "document_templates", ["document_type"])
        op.create_index("ix_document_templates_is_active", "document_templates", ["is_active"])

    if "generated_documents" not in existing:
        op.create_table(
            "generated_documents",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("document_number", sa.String(length=80), unique=True, nullable=False),
            sa.Column("document_type", sa.String(length=50), nullable=False),
            sa.Column("template_id", sa.Integer(), sa.ForeignKey("document_templates.id", ondelete="SET NULL"), nullable=True),
            sa.Column("template_version", sa.Integer(), server_default="1", nullable=False),
            sa.Column("employee_id", sa.String(length=50), sa.ForeignKey("employees.employee_id", ondelete="CASCADE"), nullable=True),
            sa.Column("candidate_id", sa.Integer(), sa.ForeignKey("candidates.id", ondelete="CASCADE"), nullable=True),
            sa.Column("recipient_name", sa.String(length=150), nullable=False),
            sa.Column("recipient_email", sa.String(length=255), nullable=True),
            sa.Column("status", sa.String(length=30), server_default="DRAFT", nullable=False),
            sa.Column("placeholder_values", sa.Text(), nullable=True),
            sa.Column("stored_filename", sa.String(length=255), unique=True, nullable=True),
            sa.Column("storage_path", sa.String(length=500), nullable=True),
            sa.Column("mime_type", sa.String(length=100), nullable=True),
            sa.Column("sha256_checksum", sa.String(length=64), nullable=True),
            sa.Column("authorized_signatory", sa.String(length=150), nullable=True),
            sa.Column("referee_name", sa.String(length=150), nullable=True),
            sa.Column("remarks", sa.Text(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("approved_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_generated_documents_document_number", "generated_documents", ["document_number"], unique=True)
        op.create_index("ix_generated_documents_document_type", "generated_documents", ["document_type"])
        op.create_index("ix_generated_documents_employee_id", "generated_documents", ["employee_id"])
        op.create_index("ix_generated_documents_candidate_id", "generated_documents", ["candidate_id"])
        op.create_index("ix_generated_documents_status", "generated_documents", ["status"])


def downgrade() -> None:
    bind = op.get_bind()
    existing = set(inspect(bind).get_table_names())
    for tbl in ("generated_documents", "document_templates"):
        if tbl in existing:
            op.drop_table(tbl)
