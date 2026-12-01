"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-11-08
Objet : Fixtures Pytest globales, base de données de test et client HTTP
================================================================================
"""

import os

import pytest

os.environ["APP_ENV"] = "test"  # P1-67 — seul canal de détection (Settings.app_env)
# P1-18 : TEST_DATABASE_URL permet de jouer la suite sur PostgreSQL (CI) ;
# par défaut, base SQLite de test dédiée.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "sqlite:///./test_swmm_platform.db"
)
# P1-38 : POST /simulations/run est asynchrone par défaut ; la suite
# conserve le chemin synchrone historique (les tests async dédiés
# désactivent ce drapeau via monkeypatch).
os.environ["SIM_SYNC_FOR_TESTS"] = "true"
# P1-65 — herméticité : le limiteur de débit bascule sur Redis dès que
# localhost:6379 répond (backend partagé P1-44) ; les tests injectent le
# repli mémoire. On force une URL injoignable pour garantir ce repli.
os.environ["REDIS_URL"] = "redis://127.0.0.1:6390/15"

from api.database import Base, engine
from api.models import *  # noqa: F401, F403


@pytest.fixture(scope="session", autouse=True)
def setup_test_database():
    """Initialise automatiquement les tables dans la base SQLite de test."""
    Base.metadata.create_all(bind=engine)
    # Migration douce : colonnes ajoutées après la création initiale de la base de test
    from sqlalchemy import text
    with engine.connect() as conn:
        for ddl in (
            "ALTER TABLE clusters ADD COLUMN bassin_ref VARCHAR(120)",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_cluster_network_bassin_ref ON clusters (network_id, bassin_ref)",
            "CREATE TABLE IF NOT EXISTS gpkg_versions (id VARCHAR(36) PRIMARY KEY, org_id VARCHAR(36) NOT NULL, project_id VARCHAR(36) NOT NULL, sha256 VARCHAR(64) NOT NULL, size_bytes BIGINT NOT NULL, storage_kind VARCHAR(16) NOT NULL, storage_ref VARCHAR(512) NOT NULL, filename_original VARCHAR(255), nb_regards INTEGER, nb_conduites INTEGER, created_at DATETIME NOT NULL, created_by_id VARCHAR(36), CONSTRAINT uq_gpkgver_project_sha UNIQUE (project_id, sha256), CONSTRAINT uq_gpkgver_id_project UNIQUE (id, project_id))",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_gpkgver_project_sha ON gpkg_versions (project_id, sha256)",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_gpkgver_id_project ON gpkg_versions (id, project_id)",
            "ALTER TABLE projects ADD COLUMN gpkg_version_id VARCHAR(36)",
            "ALTER TABLE simulations ADD COLUMN gpkg_version_id VARCHAR(36)",
            "ALTER TABLE simulations ADD COLUMN gpkg_sha256 VARCHAR(64)",
            "ALTER TABLE simulations ADD COLUMN bassin_ref VARCHAR(120)",
            "ALTER TABLE simulations ADD COLUMN exutoire_noeud VARCHAR(100)",
            # LOT P1.4 — estampillage GPKG des apports DWF
            "ALTER TABLE apports_dwf ADD COLUMN gpkg_version_id VARCHAR(36)",
            "ALTER TABLE apports_dwf ADD COLUMN gpkg_sha256 VARCHAR(64)",
            # LOT A1-DWF — Clé métier unique par projet
            "ALTER TABLE apports_dwf ADD COLUMN code_apport VARCHAR(50)",
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_apports_dwf_project_code ON apports_dwf (project_id, code_apport)",
            # Paramétrage garde-fou par projet (JSON nullable)
            "ALTER TABLE projects ADD COLUMN garde_fou_config JSON",
            # Paramétrage audit qualité par projet (JSON nullable)
            "ALTER TABLE projects ADD COLUMN qualite_config JSON",
            # LOT P6.1 — historique métier des apports DWF
            "CREATE TABLE IF NOT EXISTS apports_dwf_history (id VARCHAR(36) PRIMARY KEY, org_id VARCHAR(36) NOT NULL, project_id VARCHAR(36) NOT NULL, apport_id VARCHAR(36) NOT NULL, action VARCHAR(30) NOT NULL, changed_fields JSON, previous_state JSON, new_state JSON, changed_by_id VARCHAR(36), created_at DATETIME NOT NULL)",
            "CREATE INDEX IF NOT EXISTS ix_apports_dwf_hist_org_proj ON apports_dwf_history (org_id, project_id)",
            "CREATE INDEX IF NOT EXISTS ix_apports_dwf_hist_apport_created ON apports_dwf_history (apport_id, created_at)",
            "CREATE INDEX IF NOT EXISTS ix_apports_dwf_hist_org_created ON apports_dwf_history (org_id, created_at)",
        ):
            try:
                conn.execute(text(ddl))
                conn.commit()
            except Exception:
                pass
    yield



