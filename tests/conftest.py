"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-11
Objet : Fixtures Pytest globales, base de données de test et client HTTP
================================================================================
"""

import os
import tempfile
from pathlib import Path

import pytest

os.environ["APP_ENV"] = "test"  # P1-67 — seul canal de détection (Settings.app_env)
# P1-18 : TEST_DATABASE_URL permet de jouer la suite sur PostgreSQL (CI).
# P1-65 : sans elle, base SQLite de test FRAÎCHE à chaque session
# (fichier temporaire dédié — plus d'état résiduel entre exécutions).
if "TEST_DATABASE_URL" in os.environ:
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
else:
    _db_tmp = Path(tempfile.mkdtemp(prefix="swmm_testdb_")) / "test.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{_db_tmp.as_posix()}"
# P1-38 : POST /simulations/run est asynchrone par défaut ; la suite
# conserve le chemin synchrone historique (les tests async dédiés
# désactivent ce drapeau via monkeypatch).
os.environ["SIM_SYNC_FOR_TESTS"] = "true"
# P1-65 — herméticité : le limiteur de débit bascule sur Redis dès que
# localhost:6379 répond (backend partagé P1-44) ; les tests injectent le
# repli mémoire. On force une URL injoignable pour garantir ce repli.
os.environ["REDIS_URL"] = "redis://127.0.0.1:6390/15"
# P3-31 — herméticité : le cache disque partagé (graphes pickle, P1-45)
# est redirigé vers un dossier temporaire. Sans cela, les tests qui
# appellent POST /clusters/graph/rebuild purgeaient le vrai cache
# data/.shared_cache, et le serveur local devait reconstruire le graphe
# du réseau (≈16 s sur 11 000 nœuds) à la simulation suivante.
import api.core.shared_cache as _shared_cache  # noqa: E402

_shared_cache._RACINE = Path(tempfile.mkdtemp(prefix="swmm_shared_cache_"))
# P3-31 — pas de préchauffage du graphe au démarrage de l'app de test
# (TestClient déclenche le lifespan) : tests hermétiques et rapides.
os.environ["GRAPH_PREWARM_PROJECTS"] = "0"

from api.database import Base, engine
from api.models import *  # noqa: F401, F403

# P1-65 — jeu de test redistribuable : le GPKG « Ville » est versionné
# sous tests/data/ (diffusion autorisée, décision §2.4 de la roadmap).
# Les tests ne doivent PLUS jamais chercher dans uploads/ ni sur un
# chemin absolu local.
GPKG_VILLE = (
    Path(__file__).resolve().parent / "data" / "network_Assainissement_Ville.gpkg"
)


@pytest.fixture(scope="session")
def gpkg_ville() -> Path:
    """Chemin du GPKG « Ville » de test — toujours présent, jamais modifié
    en place : les tests qui écrivent doivent d'abord le copier dans
    tmp_path."""
    assert GPKG_VILLE.exists(), f"Jeu de test absent : {GPKG_VILLE}"
    return GPKG_VILLE


@pytest.fixture(scope="session", autouse=True)
def _garde_depot_propre():
    """P1-65 — la suite ne doit modifier AUCUN fichier versionné.

    Compare `git status --porcelain` avant/après : tout changement
    (nouveau ou aggravé) fait échouer la session. Les fichiers ignorés
    (.gitignore : uploads/, caches, logs, *.db) n'apparaissent pas.
    """
    import hashlib
    import subprocess

    racine = Path(__file__).resolve().parents[1]

    def _statut() -> set:
        try:
            res = subprocess.run(
                ["git", "-C", str(racine), "status", "--porcelain"],
                capture_output=True, text=True, timeout=60,
            )
        except Exception:
            return set()
        return set(res.stdout.splitlines()) if res.returncode == 0 else set()

    # Empreintes du jeu de test versionné : `git status` ne détecte pas
    # la mutation d'un fichier non encore commité (??) — le sha256 si.
    # Les caches dérivés écrits à côté des GPKG (*.conventions.json,
    # *.qualite_cache.json…) sont ignorés : contenu déterministe recalculé
    # depuis le GPKG, jamais une mutation de la fixture.
    dossier_data = Path(__file__).resolve().parent / "data"
    suffixes_cache = (".conventions.json", ".qualite_cache.json",
                      ".clusters_cache.json", ".subcatchments_cache.json")

    def _empreintes() -> dict:
        return {
            str(p.relative_to(dossier_data)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(dossier_data.rglob("*"))
            if p.is_file() and not p.name.endswith(suffixes_cache)
        }

    avant = _statut()
    empreintes_avant = _empreintes()
    yield
    apres = _statut()
    nouveaux = sorted(apres - avant)
    empreintes_apres = _empreintes()
    modifies = sorted(
        k for k in set(empreintes_avant) | set(empreintes_apres)
        if empreintes_avant.get(k) != empreintes_apres.get(k)
    )
    assert not nouveaux and not modifies, (
        "La suite de tests a modifié des fichiers du dépôt :\n  "
        + "\n  ".join(nouveaux + [f"tests/data/{m}" for m in modifies])
    )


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
            # Paramétrage hydrologique par projet (P2-14, JSON nullable)
            "ALTER TABLE projects ADD COLUMN hydro_config JSON",
            # Overrides manuels d'exutoires par projet (P2-21, JSON nullable)
            "ALTER TABLE projects ADD COLUMN exutoire_overrides JSON",
            # LOT P6.1 — historique métier des apports DWF
            "CREATE TABLE IF NOT EXISTS apports_dwf_history (id VARCHAR(36) PRIMARY KEY, org_id VARCHAR(36) NOT NULL, project_id VARCHAR(36) NOT NULL, apport_id VARCHAR(36) NOT NULL, action VARCHAR(30) NOT NULL, changed_fields JSON, previous_state JSON, new_state JSON, changed_by_id VARCHAR(36), created_at DATETIME NOT NULL)",
            "CREATE INDEX IF NOT EXISTS ix_apports_dwf_hist_org_proj ON apports_dwf_history (org_id, project_id)",
            "CREATE INDEX IF NOT EXISTS ix_apports_dwf_hist_apport_created ON apports_dwf_history (apport_id, created_at)",
            "CREATE INDEX IF NOT EXISTS ix_apports_dwf_hist_org_created ON apports_dwf_history (org_id, created_at)",
            # P0-21 — la base de test SQLite (./test_swmm_platform.db) persiste
            # d'une session à l'autre : colonnes ajoutées par la migration m3n4o5p6q7r8
            "ALTER TABLE users ADD COLUMN mot_de_passe_provisoire BOOLEAN NOT NULL DEFAULT 0",
            "ALTER TABLE memberships ADD COLUMN invitation_en_attente BOOLEAN NOT NULL DEFAULT 0",
            # P0-22 — la base de test SQLite (./test_swmm_platform.db) persiste
            # d'une session à l'autre : colonne ajoutée par la migration n4o5p6q7r8s9
            "ALTER TABLE organizations ADD COLUMN modules_souscrits JSON",
            # P2-44 — base de test persistante : colonnes de la migration o5p6q7r8s9t0
            "ALTER TABLE projects ADD COLUMN couches_config JSON",
            "ALTER TABLE gpkg_versions ADD COLUMN couches_config JSON",
        ):
            try:
                conn.execute(text(ddl))
                conn.commit()
            except Exception:
                pass
    yield



