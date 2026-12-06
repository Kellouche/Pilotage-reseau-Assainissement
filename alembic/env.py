import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from alembic.script import ScriptDirectory
from sqlalchemy import engine_from_config, pool
from sqlalchemy import inspect as sa_inspect
from sqlalchemy import text as sa_text

# Injecter le répertoire racine pour importer les modules api et config
root_dir = Path(__file__).resolve().parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from api.database import Base
from config.settings import DATABASE_URL

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Dynamiquement assigner la configuration DB URL
effective_url = os.getenv("DATABASE_URL", DATABASE_URL)
if effective_url.startswith("postgres://"):
    effective_url = effective_url.replace("postgres://", "postgresql+psycopg2://", 1)
config.set_main_option("sqlalchemy.url", effective_url)

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Métadonnées déclaratives cibles pour autogénérer les migrations
target_metadata = Base.metadata


def _include_object(object, name, type_, reflected, compare_to):
    """Ne comparer que les tables gérées par le metadata ORM.

    Les bases PostgreSQL hébergent des tables techniques hors ORM
    (spatial_ref_sys, tables tiger/postgis_tiger_geocoder…) : sans ce
    filtre, `alembic check`/autogenerate voulait les supprimer.
    """
    if type_ == "table":
        return name in target_metadata.tables
    return True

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
        include_object=_include_object,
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

    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata,
            include_object=_include_object,
        )

        # P1-35 — base vide : les migrations historiques supposent des tables
        # legacy pré-existantes et ne peuvent pas construire un schéma from
        # scratch. Le metadata ORM est la source de vérité (identique à
        # init_db/create_all utilisé en dev et dans les tests) : on crée
        # toutes les tables puis on estampille head.
        # « Base vide » = aucune table applicative : les images PostGIS
        # contiennent toujours spatial_ref_sys, ce qui invaliderait un
        # test get_table_names() == [].
        _tables = set(sa_inspect(connection).get_table_names())
        _APP_TABLES = {"organizations", "users", "projects", "audit_logs",
                       "alembic_version"}
        if not (_tables & _APP_TABLES):
            target_metadata.create_all(connection)
            _heads = ScriptDirectory.from_config(config).get_heads()
            connection.execute(sa_text(
                "CREATE TABLE IF NOT EXISTS alembic_version "
                "(version_num VARCHAR(32) NOT NULL PRIMARY KEY)"))
            for _h in _heads:
                connection.execute(
                    sa_text("INSERT INTO alembic_version (version_num) VALUES (:v)"),
                    {"v": _h})
            connection.commit()
            return

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
