"""Add users, analysis ownership and recovery throttling."""

import sqlalchemy as sa
from sqlalchemy.engine import make_url

from agentic_data_analyst.config import settings
from alembic import op

revision = "b734e09c1601"
down_revision = "9f2cf6a1ee56"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "email = lower(trim(email))", name="ck_users_normalized_email"
        ),
        schema="app",
    )
    op.execute("REVOKE ALL ON SCHEMA app FROM PUBLIC")
    op.execute("REVOKE ALL ON app.users, app.analyses FROM PUBLIC")
    # Default privileges can grant a login access even on a newly created table.
    # Target only the configured analytical login. Refuse inherited access that
    # would require changing unrelated role memberships or database ownership.
    if settings.agent_database_url:
        role = make_url(settings.agent_database_url.get_secret_value()).username
        if role:
            op.execute(
                sa.select(sa.func.set_config("app.migration_reader", role, True))
            )
            op.execute("""
                DO $acl$
                DECLARE reader text := current_setting('app.migration_reader');
                BEGIN
                    IF EXISTS (SELECT FROM pg_roles WHERE rolname = reader) THEN
                        EXECUTE format('REVOKE ALL ON SCHEMA app FROM %I', reader);
                        EXECUTE format('REVOKE ALL ON app.users, app.analyses FROM %I', reader);
                        IF EXISTS (
                            SELECT FROM pg_roles r WHERE pg_has_role(reader, r.oid, 'SET')
                            AND (r.rolsuper OR r.rolcreaterole OR
                        r.oid = (SELECT datdba FROM pg_database WHERE datname = current_database()) OR
                        r.oid = (SELECT nspowner FROM pg_namespace WHERE nspname = 'app') OR
                        EXISTS (SELECT FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                                WHERE n.nspname = 'app' AND c.relowner = r.oid) OR
                                 has_schema_privilege(r.oid, 'app', 'USAGE') OR
                                 has_any_column_privilege(r.oid, 'app.users', 'SELECT') OR
                                 has_any_column_privilege(r.oid, 'app.analyses', 'SELECT'))
                        ) THEN
                            RAISE EXCEPTION 'Use a restricted analytical login without application privileges';
                        END IF;
                    END IF;
                END $acl$
            """)
    op.add_column(
        "analyses",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("app.users.id")),
        schema="app",
    )
    op.add_column(
        "analyses",
        sa.Column("last_recovery_at", sa.DateTime(timezone=True)),
        schema="app",
    )
    op.create_index(
        "ix_analyses_owner_history",
        "analyses",
        ["user_id", "created_at", "id"],
        schema="app",
    )


def downgrade():
    op.drop_index("ix_analyses_owner_history", table_name="analyses", schema="app")
    op.drop_column("analyses", "last_recovery_at", schema="app")
    op.drop_column("analyses", "user_id", schema="app")
    op.drop_table("users", schema="app")
