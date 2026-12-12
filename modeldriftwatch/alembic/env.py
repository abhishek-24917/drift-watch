"""Alembic environment — URL from app settings, metadata from app models."""

import os
from logging.config import fileConfig

from modeldriftwatch.app.config import Settings
from modeldriftwatch.app.db.models import Base
from sqlalchemy import engine_from_config, pool

from alembic import context

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _database_url() -> str:
    # Always go through Settings so scheme normalization (postgresql:// -> +psycopg)
    # applies to env-provided URLs too (Render connection strings are bare postgresql://).
    env_url = os.environ.get("DRIFTWATCH_DATABASE_URL")
    return Settings().database_url if not env_url else Settings(database_url=env_url).database_url


def run_migrations_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _database_url()
    connectable = engine_from_config(section, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
