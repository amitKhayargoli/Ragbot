from alembic import context

from ragbot.settings import get_settings

config = context.config
config.set_main_option("sqlalchemy.url", get_settings().migration_database_url)


def run_migrations_online() -> None:
    raise RuntimeError("Migrations require PostgreSQL infrastructure; deferred from local setup")


run_migrations_online()
