"""Add RBAC tables, unique partial index on employees.user_id, and manager_employee_id.

Revision ID: 0003_rbac_and_account_linking
Revises: 0002_auth_security_tables
Create Date: 2026-12-14 10:25:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision: str = "0003_rbac_and_account_linking"
down_revision: Union[str, None] = "0002_auth_security_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "roles" not in existing_tables:
        op.create_table(
            "roles",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("name", sa.String(length=50), unique=True, nullable=False),
            sa.Column("description", sa.String(length=255), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_roles_name", "roles", ["name"], unique=True)

    if "permissions" not in existing_tables:
        op.create_table(
            "permissions",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("code", sa.String(length=100), unique=True, nullable=False),
            sa.Column("description", sa.String(length=255), nullable=True),
        )
        op.create_index("ix_permissions_code", "permissions", ["code"], unique=True)

    if "role_permissions" not in existing_tables:
        op.create_table(
            "role_permissions",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("role_id", sa.Integer(), sa.ForeignKey("roles.id", ondelete="CASCADE"), nullable=False),
            sa.Column("permission_id", sa.Integer(), sa.ForeignKey("permissions.id", ondelete="CASCADE"), nullable=False),
            sa.UniqueConstraint("role_id", "permission_id", name="uq_role_permission"),
        )
        op.create_index("ix_role_permissions_role_id", "role_permissions", ["role_id"])
        op.create_index("ix_role_permissions_permission_id", "role_permissions", ["permission_id"])

    if "user_role_assignments" not in existing_tables:
        op.create_table(
            "user_role_assignments",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("role_id", sa.Integer(), sa.ForeignKey("roles.id", ondelete="CASCADE"), nullable=False),
            sa.Column("assigned_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("user_id", "role_id", name="uq_user_role_assignment"),
        )
        op.create_index("ix_user_role_assignments_user_id", "user_role_assignments", ["user_id"])
        op.create_index("ix_user_role_assignments_role_id", "user_role_assignments", ["role_id"])

    if "employees" in existing_tables:
        emp_cols = {c["name"] for c in inspector.get_columns("employees")}
        if "manager_employee_id" not in emp_cols:
            op.add_column(
                "employees",
                sa.Column(
                    "manager_employee_id",
                    sa.String(length=50),
                    sa.ForeignKey("employees.employee_id", ondelete="SET NULL"),
                    nullable=True,
                ),
            )
            op.create_index("ix_employees_manager_employee_id", "employees", ["manager_employee_id"])

        existing_indexes = {idx["name"] for idx in inspector.get_indexes("employees")}
        if "uq_employees_user_id_not_null" not in existing_indexes:
            op.create_index(
                "uq_employees_user_id_not_null",
                "employees",
                ["user_id"],
                unique=True,
                postgresql_where=sa.text("user_id IS NOT NULL"),
                sqlite_where=sa.text("user_id IS NOT NULL"),
            )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "employees" in existing_tables:
        existing_indexes = {idx["name"] for idx in inspector.get_indexes("employees")}
        if "uq_employees_user_id_not_null" in existing_indexes:
            op.drop_index("uq_employees_user_id_not_null", table_name="employees")
        emp_cols = {c["name"] for c in inspector.get_columns("employees")}
        if "manager_employee_id" in emp_cols:
            op.drop_index("ix_employees_manager_employee_id", table_name="employees")
            op.drop_column("employees", "manager_employee_id")

    for tbl in ("user_role_assignments", "role_permissions", "permissions", "roles"):
        if tbl in existing_tables:
            op.drop_table(tbl)
