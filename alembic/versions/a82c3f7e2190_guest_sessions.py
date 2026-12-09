"""Temporary guest credentials and bounded expiry scans."""

import sqlalchemy as sa

from alembic import op

revision = "a82c3f7e2190"
down_revision = "b734e09c1601"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users", sa.Column("guest_expires_at", sa.DateTime(timezone=True)), schema="app"
    )
    for column in ("email", "password_hash"):
        op.alter_column("users", column, nullable=True, schema="app")
    op.create_check_constraint(
        "ck_users_credentials",
        "users",
        "(guest_expires_at IS NULL AND email IS NOT NULL AND password_hash IS NOT NULL) OR "
        "(guest_expires_at IS NOT NULL AND email IS NULL AND password_hash IS NULL)",
        schema="app",
    )
    op.create_index(
        "ix_app_users_guest_expires_at", "users", ["guest_expires_at"], schema="app"
    )


def downgrade():
    # SET NOT NULL deliberately refuses a downgrade while guests exist.
    for column in ("email", "password_hash"):
        op.alter_column("users", column, nullable=False, schema="app")
    op.drop_constraint("ck_users_credentials", "users", schema="app")
    op.drop_index("ix_app_users_guest_expires_at", table_name="users", schema="app")
    op.drop_column("users", "guest_expires_at", schema="app")
