"""Alembic entry point: connects migrations to Dealdesk's settings and models.

alembic upgrade head               # dev database (dealdesk)
alembic -x db=test upgrade head    # test database (dealdesk_test)
alembic upgrade head --sql         # print the SQL instead of running it
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

import dealdesk.models  # noqa: F401  (registers every table on Base.metadata)
from dealdesk.config import get_settings
from dealdesk.db import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def database_url() -> str:
    settings = get_settings()
    if context.get_x_argument(as_dictionary=True).get("db") == "test":
        return settings.test_database_url
    return settings.database_url


def run_migrations_offline() -> None:
    """Write the SQL out without connecting, for reviewing a migration."""
    context.configure(
        url=database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Connect to the database and apply migrations inside one transaction."""
    engine = create_engine(database_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
