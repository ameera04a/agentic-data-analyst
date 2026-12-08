from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from agentic_data_analyst.config import settings

engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    isolation_level="READ COMMITTED",
    hide_parameters=True,
    connect_args={"connect_timeout": 4},
)

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
)


def check_database_connection() -> str:
    with engine.connect() as connection:
        result = connection.execute(text("SELECT current_database();"))

        return result.scalar_one()


def check_pgvector_extension() -> str:
    with engine.connect() as connection:
        result = connection.execute(
            text(
                """
                SELECT extversion
                FROM pg_extension
                WHERE extname = 'vector';
                """
            )
        )

        return result.scalar_one()
