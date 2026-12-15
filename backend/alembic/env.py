"""Alembic environment configuration."""
from logging.config import fileConfig
import os
from sqlalchemy import engine_from_config
from sqlalchemy import pool
from sqlalchemy.engine import make_url
from alembic import context
import re
import sys
from pathlib import Path

# Add parent directory to path to import app modules
sys.path.append(str(Path(__file__).resolve().parents[1]))

from app.database import Base
import app.models  # noqa: F401
from app.config import settings

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Allow an explicit URL for commands such as `alembic -x database_url=...`.
x_args = context.get_x_argument(as_dictionary=True)
configured_url = config.get_main_option("sqlalchemy.url")
if x_args.get("database_url"):
    database_url = x_args["database_url"]
elif configured_url and configured_url != "driver://user:pass@localhost/dbname":
    database_url = configured_url
else:
    if (
        x_args.get("target_env") == "production"
        or os.environ.get("ENVIRONMENT", "").strip().lower() == "production"
    ):
        env_db_url = os.environ.get("DATABASE_URL", "").strip()
        if not env_db_url:
            raise RuntimeError(
                "Production Alembic execution requires an explicit -x database_url=... or DATABASE_URL env var."
            )
        database_url = env_db_url
    else:
        database_url = settings.DATABASE_URL

if (
    x_args.get("target_env") == "production"
    or os.environ.get("ENVIRONMENT", "").strip().lower() == "production"
):
    parsed_db_name = (make_url(database_url).database or "").strip().casefold()
    if parsed_db_name == "leadgen_db":
        raise RuntimeError(
            "Refusing production Alembic execution targeting development database 'leadgen_db'."
        )

config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))

_SCHEMA_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")
target_schema = x_args.get("schema")
if target_schema is not None and not _SCHEMA_IDENTIFIER.fullmatch(target_schema):
    raise ValueError("Invalid Alembic -x schema identifier.")

# add your model's MetaData object here
# for 'autogenerate' support
target_metadata = Base.metadata

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    try:
        with connectable.connect() as connection:
            configure_kwargs: dict[str, object] = {
                "connection": connection,
                "target_metadata": target_metadata,
            }
            if target_schema:
                quoted_schema = connection.dialect.identifier_preparer.quote(target_schema)
                connection.exec_driver_sql(f"SET search_path TO {quoted_schema}")
                connection.commit()
                configure_kwargs["version_table_schema"] = target_schema

            context.configure(**configure_kwargs)

            with context.begin_transaction():
                context.run_migrations()
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
