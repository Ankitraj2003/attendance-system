"""Add Document Management & PDF Automation tables and additive columns.

Revision ID: 0011_doc_mgmt_pdf_automation
Revises: 0010_perf_composite_indexes
Create Date: 2026-12-25
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "0011_doc_mgmt_pdf_automation"
down_revision: Union[str, None] = "0010_perf_composite_indexes"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "document_categories" not in existing_tables:
        op.create_table(
            "document_categories",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("code", sa.String(length=60), nullable=False),
            sa.Column("name", sa.String(length=150), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("is_system", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )
        op.create_index("ix_document_categories_code", "document_categories", ["code"], unique=True)

    if "document_company_settings" not in existing_tables:
        op.create_table(
            "document_company_settings",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("company_name", sa.String(length=200), nullable=False, server_default="Expandit"),
            sa.Column("company_address", sa.Text(), nullable=False, server_default=""),
            sa.Column("company_email", sa.String(length=255), nullable=False, server_default=""),
            sa.Column("company_phone", sa.String(length=50), nullable=False, server_default=""),
            sa.Column("company_website", sa.String(length=255), nullable=False, server_default=""),
            sa.Column("default_signatory_name", sa.String(length=150), nullable=False, server_default="HR Director"),
            sa.Column("default_signatory_designation", sa.String(length=150), nullable=False, server_default="Authorized Signatory"),
            sa.Column("document_number_prefix", sa.String(length=20), nullable=False, server_default="EXP"),
            sa.Column("updated_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        )

    if "document_template_fields" not in existing_tables:
        op.create_table(
            "document_template_fields",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("template_id", sa.Integer(), sa.ForeignKey("document_templates.id", ondelete="CASCADE"), nullable=False),
            sa.Column("template_version", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("placeholder_name", sa.String(length=100), nullable=False),
            sa.Column("field_label", sa.String(length=150), nullable=False),
            sa.Column("field_type", sa.String(length=40), nullable=False, server_default="TEXT"),
            sa.Column("data_source", sa.String(length=30), nullable=False, server_default="MANUAL"),
            sa.Column("database_field_mapping", sa.String(length=100), nullable=True),
            sa.Column("required", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("editable", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("default_value", sa.Text(), nullable=True),
            sa.Column("dropdown_options", sa.Text(), nullable=True),
            sa.Column("display_order", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.UniqueConstraint("template_id", "placeholder_name", name="uq_doc_tpl_field_placeholder"),
        )
        op.create_index("ix_document_template_fields_template_id", "document_template_fields", ["template_id"])

    if "document_audit_logs" not in existing_tables:
        op.create_table(
            "document_audit_logs",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("document_id", sa.Integer(), sa.ForeignKey("generated_documents.id", ondelete="CASCADE"), nullable=True),
            sa.Column("template_id", sa.Integer(), sa.ForeignKey("document_templates.id", ondelete="SET NULL"), nullable=True),
            sa.Column("action", sa.String(length=60), nullable=False),
            sa.Column("performed_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("performed_by_username", sa.String(length=100), nullable=False),
            sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("additional_details", sa.Text(), nullable=True),
        )
        op.create_index("ix_document_audit_logs_document_id", "document_audit_logs", ["document_id"])
        op.create_index("ix_document_audit_logs_timestamp", "document_audit_logs", ["timestamp"])

    if "document_templates" in existing_tables:
        tpl_cols = {c["name"] for c in inspector.get_columns("document_templates")}
        if "category_id" not in tpl_cols:
            op.add_column("document_templates", sa.Column("category_id", sa.Integer(), sa.ForeignKey("document_categories.id", ondelete="SET NULL"), nullable=True))
            op.create_index("ix_document_templates_category_id", "document_templates", ["category_id"])
        if "description" not in tpl_cols:
            op.add_column("document_templates", sa.Column("description", sa.Text(), nullable=True))
        if "template_group_key" not in tpl_cols:
            op.add_column("document_templates", sa.Column("template_group_key", sa.String(length=100), nullable=True))
            op.create_index("ix_document_templates_group_key", "document_templates", ["template_group_key"])

    if "generated_documents" in existing_tables:
        gen_cols = {c["name"] for c in inspector.get_columns("generated_documents")}
        if "docx_storage_path" not in gen_cols:
            op.add_column("generated_documents", sa.Column("docx_storage_path", sa.String(length=500), nullable=True))
        if "pdf_storage_path" not in gen_cols:
            op.add_column("generated_documents", sa.Column("pdf_storage_path", sa.String(length=500), nullable=True))
        if "pdf_sha256_checksum" not in gen_cols:
            op.add_column("generated_documents", sa.Column("pdf_sha256_checksum", sa.String(length=64), nullable=True))
        if "job_status" not in gen_cols:
            op.add_column("generated_documents", sa.Column("job_status", sa.String(length=30), nullable=True, server_default="COMPLETED"))
            op.create_index("ix_generated_documents_job_status", "generated_documents", ["job_status"])
        if "job_error" not in gen_cols:
            op.add_column("generated_documents", sa.Column("job_error", sa.Text(), nullable=True))
        if "idempotency_key" not in gen_cols:
            op.add_column("generated_documents", sa.Column("idempotency_key", sa.String(length=120), nullable=True))
            op.create_index("ix_generated_documents_idempotency_key", "generated_documents", ["idempotency_key"])


def downgrade() -> None:
    pass
