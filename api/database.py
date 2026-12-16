"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-15
Objet : Gestionnaire de connexions PostgreSQL / PostGIS et SQLite local
================================================================================
"""

import logging
from pathlib import Path

from config.settings import DATABASE_URL, env, is_test_runtime, settings
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

logger = logging.getLogger("swmm_platform.db")


@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    """
    Active l'intégrité référentielle PRAGMA foreign_keys=ON pour SQLite.
    Ne s'applique jamais aux connexions PostgreSQL.
    """
    if dbapi_connection.__class__.__module__.startswith("sqlite3"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

_is_test = is_test_runtime()

# Bases de données SQLite locales : isolation stricte entre tests et développement
SQLITE_URL = "sqlite:///./swmm_platform.db"
TEST_SQLITE_URL = "sqlite:///./test_swmm_platform.db"

if _is_test:
    # Les tests automatiques utilisent la base de test : SQLite par défaut,
    # PostgreSQL quand TEST_DATABASE_URL est défini (CI multi-tenant, P1-18).
    _test_url = env("TEST_DATABASE_URL") or TEST_SQLITE_URL
    _is_sqlite_test = _test_url.startswith("sqlite")
    engine = create_engine(
        _test_url,
        echo=False,
        future=True,
        # timeout = busy_timeout SQLite : une connexion concurrente
        # (thread worker, session non refermée) ne fait plus échouer
        # les écritures immédiates par « database is locked ».
        connect_args={"check_same_thread": False, "timeout": 30}
        if _is_sqlite_test else {"connect_timeout": 2},
    )
else:
    # P1-34 : en production, PostgreSQL est OBLIGATOIRE — aucun repli
    # silencieux vers SQLite (démarrage refusé si la base est injoignable).
    # En development, repli SQLite avec avertissement visible.
    if settings.est_mode_demo:
        # P6-01 : mode Démo — SQLite direct sur volume persistant, sans
        # tentative PostgreSQL ni repli silencieux.
        Path(DATABASE_URL.replace("sqlite:///", "", 1)).parent.mkdir(
            parents=True, exist_ok=True)
        engine = create_engine(
            DATABASE_URL,
            echo=False,
            future=True,
            connect_args={"check_same_thread": False, "timeout": 30},
        )
        logger.info("Mode DEMO : SQLite %s", DATABASE_URL)
    elif settings.app_env == "production":
        engine = create_engine(
            DATABASE_URL,
            echo=settings.sql_echo,
            future=True,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=10,
            pool_recycle=1800,
            connect_args={"connect_timeout": 5} if "postgres" in DATABASE_URL else {},
        )
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        logger.info("PostgreSQL connecté (production)")
    else:
        # Tenter PostgreSQL avec un timeout court (2s), sinon fallback SQLite
        try:
            engine = create_engine(
                DATABASE_URL,
                echo=settings.sql_echo,
                future=True,
                pool_pre_ping=True,
                pool_size=5,
                max_overflow=10,
                connect_args={"connect_timeout": 2} if "postgres" in DATABASE_URL else {}
            )
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            logger.info("PostgreSQL connecté avec succès")
        except Exception:
            logger.warning(
                "PostgreSQL injoignable — repli sur SQLite local "
                "(INTERDIT en production, voir P1-34)."
            )
            engine = create_engine(
                SQLITE_URL,
                echo=False,
                future=True,
                connect_args={"check_same_thread": False, "timeout": 30}
            )

# SQLite : le listener "connect" ne couvre que les connexions physiques
# neuves. Une connexion rendue au pool avec foreign_keys=OFF (ex. un test
# qui bascule le pragma sans restauration sur exception) resterait
# contaminée pour tous les emprunts suivants. On ré-affirme donc le pragma
# à chaque checkout — c'est l'invariant voulu de toute façon.
if engine.dialect.name == "sqlite":
    @event.listens_for(engine.pool, "checkout")
    def _sqlite_fk_on_checkout(dbapi_connection, connection_record, connection_proxy):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    # WAL : les lecteurs ne bloquent plus l'unique écrivain et réciproquement —
    # élimine la majorité des « database is locked » sous threads concurrents
    # (workers Celery eager, sessions de test non refermées).
    with engine.connect() as _conn:
        _conn.execute(text("PRAGMA journal_mode=WAL"))
        _conn.commit()

# Session locale
SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    future=True
)

# Base déclarative SQLAlchemy 2.0
class Base(DeclarativeBase):
    """Classe de base déclarative pour SWMM Platform SaaS."""
    pass

def get_db():
    """Dépendance FastAPI pour obtenir une session DB."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def init_db():
    """Crée les tables si elles n'existent pas."""

    Base.metadata.create_all(bind=engine)

    # Migration douce pour les colonnes de code de vérification (SQLite & PG)
    with engine.connect() as conn:
        try:
            conn.execute(text("ALTER TABLE users ADD COLUMN verification_code VARCHAR(6)"))
            conn.commit()
        except Exception:
            pass
        try:
            conn.execute(text("ALTER TABLE users ADD COLUMN verification_code_expires_at TIMESTAMP"))
            conn.commit()
        except Exception:
            pass
        # Migration douce : référence métier stable des bassins (étape 3A)
        try:
            conn.execute(text("ALTER TABLE clusters ADD COLUMN bassin_ref VARCHAR(120)"))
            conn.commit()
        except Exception:
            pass
        try:
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_cluster_network_bassin_ref ON clusters (network_id, bassin_ref)"))
            conn.commit()
        except Exception:
            pass
        # Migration douce : versionnement immuable des GPKG (étape 3B)
        # SQLite : FK composites non enforceables sur tables existantes →
        # garantie tenant applicative (service) + index/contraintes simples.
        for ddl in (
            """CREATE TABLE IF NOT EXISTS gpkg_versions (
                id VARCHAR(36) PRIMARY KEY,
                org_id VARCHAR(36) NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
                project_id VARCHAR(36) NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
                sha256 VARCHAR(64) NOT NULL,
                size_bytes BIGINT NOT NULL,
                storage_kind VARCHAR(16) NOT NULL,
                storage_ref VARCHAR(512) NOT NULL,
                filename_original VARCHAR(255),
                nb_regards INTEGER,
                nb_conduites INTEGER,
                crs_source VARCHAR(32),
                unite_longueur VARCHAR(8),
                created_at DATETIME NOT NULL,
                created_by_id VARCHAR(36),
                CONSTRAINT uq_gpkgver_project_sha UNIQUE (project_id, sha256),
                CONSTRAINT uq_gpkgver_id_project UNIQUE (id, project_id)
            )""",
            "CREATE INDEX IF NOT EXISTS ix_gpkg_versions_org_id ON gpkg_versions (org_id)",
            "CREATE INDEX IF NOT EXISTS ix_gpkg_versions_project_id ON gpkg_versions (project_id)",
            "CREATE INDEX IF NOT EXISTS ix_gpkg_versions_sha256 ON gpkg_versions (sha256)",
            "CREATE INDEX IF NOT EXISTS ix_gpkg_versions_org_project ON gpkg_versions (org_id, project_id)",
            "ALTER TABLE projects ADD COLUMN gpkg_version_id VARCHAR(36)",
            "ALTER TABLE simulations ADD COLUMN gpkg_version_id VARCHAR(36)",
            "ALTER TABLE simulations ADD COLUMN gpkg_sha256 VARCHAR(64)",
            "ALTER TABLE simulations ADD COLUMN bassin_ref VARCHAR(120)",
            "ALTER TABLE simulations ADD COLUMN exutoire_noeud VARCHAR(100)",
            # LOT P1.4 — estampillage GPKG des apports DWF (migration douce)
            "ALTER TABLE apports_dwf ADD COLUMN gpkg_version_id VARCHAR(36)",
            "ALTER TABLE apports_dwf ADD COLUMN gpkg_sha256 VARCHAR(64)",
            # LOT A1-DWF — clé métier unique code_apport (migration douce)
            "ALTER TABLE apports_dwf ADD COLUMN code_apport VARCHAR(50)",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_apports_dwf_project_code ON apports_dwf (project_id, code_apport)",
            # Paramétrage garde-fou par projet (JSON nullable)
            "ALTER TABLE projects ADD COLUMN garde_fou_config JSON",
            # Paramétrage audit qualité par projet (JSON nullable)
            "ALTER TABLE projects ADD COLUMN qualite_config JSON",
            # Paramétrage hydrologique par projet (P2-14, JSON nullable)
            "ALTER TABLE projects ADD COLUMN hydro_config JSON",
            # Overrides manuels d'exutoires par projet (P2-21, JSON nullable)
            "ALTER TABLE projects ADD COLUMN exutoire_overrides JSON",
            # Cloisonnement couches SIG satellites par version GPKG
            "ALTER TABLE project_aux_layers ADD COLUMN gpkg_version_id VARCHAR(36)",
            # Mode local : provenance CRS de la version GPKG ('local' = sans
            # projection, affichage grille X/Y sans fond de carte)
            "ALTER TABLE gpkg_versions ADD COLUMN crs_source VARCHAR(32)",
            "ALTER TABLE gpkg_versions ADD COLUMN unite_longueur VARCHAR(8)",
            "CREATE INDEX IF NOT EXISTS ix_aux_layers_gpkg_version ON project_aux_layers (gpkg_version_id)",
            # P0-05 — code de vérification email : empreinte HMAC (64 car.)
            # + compteur de tentatives. SQLite ignore la précision VARCHAR.
            "ALTER TABLE users ADD COLUMN verification_attempts INTEGER NOT NULL DEFAULT 0",
            # P0-08 — révocation des refresh tokens émis avant le changement
            # de mot de passe (comparaison avec le claim iat).
            "ALTER TABLE users ADD COLUMN password_changed_at TIMESTAMP",
            "ALTER TABLE users ALTER COLUMN verification_code TYPE VARCHAR(64)",
            # P0-10 — jetons de licence signés SP-LIC2 (payload + signature
            # dépassent 128 car.) + liste de révocation.
            "ALTER TABLE purchase_orders ALTER COLUMN license_token TYPE VARCHAR(512)",
            """CREATE TABLE IF NOT EXISTS license_revocations (
                id VARCHAR(36) PRIMARY KEY,
                token_hash VARCHAR(64) NOT NULL,
                jti VARCHAR(64),
                org_id VARCHAR(36),
                reason VARCHAR(255) NOT NULL DEFAULT '',
                revoked_by_id VARCHAR(36),
                created_at DATETIME NOT NULL
            )""",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_license_revocations_hash ON license_revocations (token_hash)",
            "CREATE INDEX IF NOT EXISTS ix_license_revocations_jti ON license_revocations (jti)",
            # P2-23 — chaînage infalsifiable du journal d'audit (migration douce)
            # P0-21 — mot de passe provisoire et invitations en attente
            "ALTER TABLE users ADD COLUMN mot_de_passe_provisoire BOOLEAN NOT NULL DEFAULT false",
            "ALTER TABLE memberships ADD COLUMN invitation_en_attente BOOLEAN NOT NULL DEFAULT false",
            # P0-22 — modules souscrits (plan exploitation), NULL = tous
            "ALTER TABLE organizations ADD COLUMN modules_souscrits JSON",
            # P2-44 — configuration des couches GPKG (projet + copie par version)
            "ALTER TABLE projects ADD COLUMN couches_config JSON",
            "ALTER TABLE gpkg_versions ADD COLUMN couches_config JSON",
            "ALTER TABLE audit_logs ADD COLUMN chain_seq INTEGER",
            "ALTER TABLE audit_logs ADD COLUMN prev_hash VARCHAR(64)",
            "ALTER TABLE audit_logs ADD COLUMN entry_hash VARCHAR(64)",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_audit_logs_org_chain_seq ON audit_logs (org_id, chain_seq)",
        ):
            try:
                conn.execute(text(ddl))
                conn.commit()
            except Exception:
                pass
        try:
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_gpkgver_project_sha ON gpkg_versions (project_id, sha256)"))
            conn.commit()
        except Exception:
            pass
        try:
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS uq_gpkgver_id_project ON gpkg_versions (id, project_id)"))
            conn.commit()
        except Exception:
            pass
        # Backfill : rattache les couches satellites existantes à la
        # version GPKG courante de leur projet (NULL reste NULL).
        try:
            conn.execute(text(
                """UPDATE project_aux_layers SET gpkg_version_id = (
                    SELECT p.gpkg_version_id FROM projects p
                    WHERE p.id = project_aux_layers.project_id
                ) WHERE project_aux_layers.gpkg_version_id IS NULL"""))
            conn.commit()
        except Exception:
            pass

    # LOT A1-DWF — attribution des codes métiers aux apports existants
    try:
        from api.services.apports_dwf_service import backfill_codes_apports
        db_mig = SessionLocal()
        try:
            backfill_codes_apports(db_mig)
        finally:
            db_mig.close()
    except Exception:
        pass

    logger.info("Tables initialisées avec succès")
