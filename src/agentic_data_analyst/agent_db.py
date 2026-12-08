from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine

from agentic_data_analyst.config import settings


def create_agent_engine() -> Engine:
    if settings.agent_database_url is None:
        raise RuntimeError("AGENT_DATABASE_URL is not configured.")

    engine = create_engine(
        settings.agent_database_url.get_secret_value(),
        pool_pre_ping=True,
    )

    @event.listens_for(engine, "connect")
    def verify_role(connection, record):
        # Refuse privileged credentials before executing any analytical query.
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT EXISTS (
                    SELECT FROM pg_roles r
                    WHERE pg_has_role(current_user, r.oid, 'SET') AND (
                        r.rolsuper OR r.rolcreaterole OR
                        r.oid = (SELECT datdba FROM pg_database WHERE datname = current_database()) OR
                        r.oid = (SELECT nspowner FROM pg_namespace WHERE nspname = 'app') OR
                        EXISTS (SELECT FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
                                WHERE n.nspname = 'app' AND c.relowner = r.oid) OR
                        has_schema_privilege(r.oid, 'app', 'USAGE') OR
                        EXISTS (SELECT FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                                WHERE n.nspname='app' AND c.relname IN ('users','analyses')
                                AND has_any_column_privilege(r.oid, c.oid, 'SELECT'))
                    )
                )
            """)
            unsafe = cursor.fetchone()[0]
        connection.rollback()
        if unsafe:
            raise RuntimeError("Analytical role has excessive database privileges.")

    return engine
