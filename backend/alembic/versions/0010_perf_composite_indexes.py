"""Add composite B-tree performance indexes for 5,000-employee scalability.

Revision ID: 0010_perf_composite_indexes
Revises: 0009_assets_and_exit_mgmt
Create Date: 2026-12-14
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = "0010_perf_composite_indexes"
down_revision: Union[str, None] = "0009_assets_and_exit_mgmt"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


INDEXES = [
    ("ix_attendance_emp_date", "attendance_records", ["employee_id", "attendance_date"]),
    ("ix_attendance_date_status", "attendance_records", ["attendance_date", "attendance_classification"]),
    ("ix_leaves_emp_status_dates", "leave_requests", ["employee_id", "status", "start_date", "end_date"]),
    ("ix_notifications_recipient_read", "notifications", ["recipient_role", "recipient_id", "is_read", "created_at"]),
    ("ix_audit_logs_entity_ts", "audit_logs", ["entity_type", "timestamp"]),
    ("ix_employees_dept_status", "employees", ["department", "account_status"]),
]


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    for idx_name, table_name, columns in INDEXES:
        if table_name not in existing_tables:
            continue
        existing_idxs = {ix["name"] for ix in inspector.get_indexes(table_name)}
        if idx_name not in existing_idxs:
            op.create_index(idx_name, table_name, columns, unique=False)


def downgrade() -> None:
    pass
