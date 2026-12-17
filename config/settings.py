"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-16
Objet : Configuration centralisée (pydantic-settings) — P1-10 / P1-13.
        Toutes les variables d'environnement applicatives sont déclarées ici ;
        les secrets acceptent la lecture via `<NOM>_FILE` (fichiers Docker
        secrets, systemd credentials).
================================================================================
"""

import os
from pathlib import Path
from typing import ClassVar, Literal

from dotenv import load_dotenv
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Répertoire racine du projet
ROOT_DIR = Path(__file__).parent.parent

# Charger le fichier .env si présent (compat ascendante : les variables non
# déclarées dans Settings restent visibles via os.environ pour les scripts
# tiers, ex. OPENBLAS_NUM_THREADS).
load_dotenv(dotenv_path=ROOT_DIR / ".env")


def is_test_runtime() -> bool:
    """Vrai si le processus tourne avec APP_ENV=test (P1-67).

    La détection passe exclusivement par la configuration (`Settings.app_env`)
    — plus aucune introspection de l'interpréteur (pytest, argv, env TESTING)
    dans le code de production.
    """
    return settings.app_env == "test"


class Settings(BaseSettings):
    """Configuration typée et validée au démarrage (P1-10).

    APP_ENV ∈ {development, test, production}. Les champs sans valeur par
    défaut sécurisée sont évalués par P1-11 (échec rapide en production).
    """

    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ------------------------------------------------------------------ app
    app_env: Literal["development", "test", "production"] = "development"
    # P6-01 : « demo » = déploiement mono-conteneur gratuit (SQLite sur volume,
    # Celery eager, stockage disque, sans PostgreSQL/Redis/SMTP). « full » = SaaS complet.
    app_mode: Literal["full", "demo"] = "full"
    demo_db_path: str = "data/demo.db"
    app_name: str = "SWMM Platform POC"
    app_version: str = "0.1.0"
    app_description: str = (
        "Plateforme collaborative de gestion du réseau d'assainissement"
    )
    app_canonical_host: str = "127.0.0.1"
    api_host: str = "127.0.0.1"
    api_port: int = 5004  # P1-69 : port de développement par défaut
    api_reload: bool = True
    cors_allowed_origins: str = ""
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    drainpilot_silent: bool = False
    # Mode démo explicite (LOT P0.1) : repli sur data/demo_reseau.gpkg pour
    # une organisation authentifiée sans projet actif. Jamais par défaut.
    drainpilot_mode_demo_reseau: bool = False
    # P2-44 : import accepté même si les noms de couches ne sont pas reconnus
    # (configuration « à valider », fenêtre de configuration ouverte après
    # l'import). Activé par défaut depuis M6 ; False rétablit le refus.
    couches_import_non_bloquant: bool = True
    sql_echo: bool = False

    # ------------------------------------------------------------------- db
    # Priorité : DATABASE_URL explicite > composition DB_HOST/PORT/NAME/USER/PASSWORD
    database_url: str = ""
    db_host: str = "localhost"
    db_port: str = "5432"
    db_name: str = "swmm_platform"
    db_user: str = "postgres"
    db_password: str = ""

    # ----------------------------------------------------------------- redis
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_url: str = ""

    # ---------------------------------------------------------------- celery
    celery_broker_url: str = ""
    celery_result_backend: str = ""
    celery_task_always_eager: bool = False

    # ------------------------------------------------------------------ s3
    storage_backend: str = "local"
    storage_local_root: str = "uploads/artifacts"
    s3_bucket_name: str = "swmm-platform-artifacts"
    s3_endpoint_url: str = ""
    s3_region_name: str = "eu-west-3"
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""

    # ------------------------------------------------------------------ auth
    jwt_secret_key: str = ""
    jwt_access_token_ttl_minutes: int = 60 * 24 * 7
    jwt_refresh_token_ttl_days: int = 30
    password_min_length: int = 10

    # --------------------------------------------------------------- licence
    license_private_key_b64: str = ""
    license_public_key_b64: str = ""

    # ------------------------------------------------------------------ smtp
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_tls: bool = True

    # ------------------------------------------------------------------ gpkg
    gpkg_path: Path = ROOT_DIR / "data" / "demo_reseau.gpkg"
    gpkg_cache_dir: Path = ROOT_DIR / "data" / ".gpkg_cache"
    # P3-31 — nombre de projets (les plus récemment simulés) dont le graphe
    # réseau est préchauffé au démarrage ; 0 désactive le préchauffage.
    graph_prewarm_projects: int = 3
    # P3-31 piste 3 — graphes réseau gardés en mémoire (LRU) ; au-delà, le
    # plus ancien est évincé et resservi depuis le cache disque partagé.
    graph_cache_max_memoire: int = 6

    # ---------------------------------------------------------------- divers
    target_crs: str = "EPSG:32631"  # UTM Zone 31N
    wgs84_crs: str = "EPSG:4326"
    max_clusters: int = 79  # nombre d'exutoires
    sync_delta_max_days: int = 30
    version_increment_on_update: bool = True

    # Seuls les champs reprenant un secret acceptent la lecture <NOM>_FILE
    # (Docker secrets / systemd credentials — P1-13).
    _SECRET_FILE_FIELDS: ClassVar[frozenset] = frozenset({
        "jwt_secret_key",
        "license_private_key_b64",
        "license_public_key_b64",
        "smtp_password",
        "aws_secret_access_key",
        "aws_access_key_id",
        "db_password",
    })

    @model_validator(mode="before")
    @classmethod
    def _charger_secrets_depuis_fichiers(cls, data):
        """P1-13 : <CHAMP>_FILE=/run/secrets/x → contenu du fichier comme valeur."""
        data = dict(data or {})
        for champ in cls._SECRET_FILE_FIELDS:
            env_file = os.environ.get(f"{champ.upper()}_FILE", "").strip()
            if env_file and not str(data.get(champ) or "").strip():
                try:
                    data[champ] = Path(env_file).read_text(
                        encoding="utf-8").strip()
                except OSError as exc:
                    raise ValueError(
                        f"{champ.upper()}_FILE={env_file} illisible : {exc}"
                    ) from exc
        return data

    @model_validator(mode="after")
    def _composer_urls(self):
        """Compose les URLs dérivées quand la variable explicite est absente."""
        if self.app_mode == "demo":
            # Mode démo : SQLite imposé (aucune base PostgreSQL à payer), les
            # tâches s'exécutent dans le processus (pas de Redis/worker).
            self.database_url = f"sqlite:///{self.demo_db_path}"
            self.storage_backend = "local"
            self.celery_task_always_eager = True
        if not self.database_url:
            self.database_url = (
                f"postgresql+psycopg2://{self.db_user}:{self.db_password}"
                f"@{self.db_host}:{self.db_port}/{self.db_name}"
            )
        if not self.redis_url:
            self.redis_url = f"redis://{self.redis_host}:{self.redis_port}/0"
        if not self.celery_broker_url:
            self.celery_broker_url = self.redis_url
        if not self.celery_result_backend:
            # Result backend sur la base Redis 1 (isolation broker/résultats)
            self.celery_result_backend = (
                self.redis_url.rsplit("/", 1)[0] + "/1"
            )
        return self

    @model_validator(mode="after")
    def _echec_rapide_production(self):
        """P1-11 : en APP_ENV=production, toute configuration dangereuse ou
        incomplète refuse le démarrage (ValueError → import de config.settings
        échoue → API et workers ne démarrent pas)."""
        if self.app_env != "production":
            return self

        problemes = []
        demo = self.app_mode == "demo"
        if not self.jwt_secret_key.strip():
            problemes.append("JWT_SECRET_KEY absent (openssl rand -hex 32)")
        elif len(self.jwt_secret_key.strip()) < 32:
            problemes.append("JWT_SECRET_KEY < 32 caractères")
        if not demo and not self.db_password:
            problemes.append("DB_PASSWORD absent")
        if not demo and not (self.smtp_host and self.smtp_user and self.smtp_password):
            problemes.append("SMTP incomplet (SMTP_HOST/USER/PASSWORD requis)")
        if self.storage_backend.lower() == "s3" and not (
            self.aws_access_key_id and self.aws_secret_access_key
        ):
            problemes.append("AWS_ACCESS_KEY_ID/AWS_SECRET_ACCESS_KEY requis (STORAGE_BACKEND=s3)")
        if self.api_reload:
            problemes.append("API_RELOAD=true interdit en production")
        if self.celery_task_always_eager and not demo:
            problemes.append("CELERY_TASK_ALWAYS_EAGER=true interdit en production")
        if self.drainpilot_mode_demo_reseau:
            problemes.append("DRAINPILOT_MODE_DEMO_RESEAU=true interdit en production")

        if problemes:
            raise ValueError(
                "[P1-11] Configuration de production invalide — démarrage refusé :\n  - "
                + "\n  - ".join(problemes)
            )
        return self

    # Alias pratiques pour les constantes historiques
    @property
    def est_mode_demo(self) -> bool:
        """Vrai pour le déploiement « Démo » (SQLite, offres masquées)."""
        return self.app_mode == "demo"

    @property
    def mode_demo_reseau(self) -> bool:
        return self.drainpilot_mode_demo_reseau


settings = Settings()


def env(name: str, default: str = "") -> str:
    """Lecture dynamique d'une variable d'environnement.

    Réservé aux réglages que les tests surchargent à chaud en cours de
    route (APP_ENV, COOKIE_SAMESITE, STORAGE_LOCAL_ROOT…) ou aux drapeaux
    positionnés par le lanceur avant import (DRAINPILOT_SILENT). La
    configuration statique passe exclusivement par `settings`.
    """
    return os.environ.get(name, default)

# ---------------------------------------------------------------------------
# Constantes historiques — ré-exportées pour compatibilité ascendante.
# Les nouveaux appels doivent passer par `settings` (config/settings.py est
# le SEUL module autorisé à lire os.environ pour la configuration).
# ---------------------------------------------------------------------------
API_HOST = settings.api_host
API_PORT = settings.api_port
API_RELOAD = settings.api_reload
GPKG_PATH = settings.gpkg_path
DATABASE_URL = settings.database_url
DB_HOST = settings.db_host
DB_PORT = settings.db_port
DB_NAME = settings.db_name
DB_USER = settings.db_user
DB_PASSWORD = settings.db_password
REDIS_HOST = settings.redis_host
REDIS_PORT = settings.redis_port
REDIS_URL = settings.redis_url
CELERY_BROKER_URL = settings.celery_broker_url
CELERY_RESULT_BACKEND = settings.celery_result_backend
APP_NAME = settings.app_name
APP_VERSION = settings.app_version
APP_DESCRIPTION = settings.app_description
APP_CANONICAL_HOST = settings.app_canonical_host
CORS_ALLOWED_ORIGINS = settings.cors_allowed_origins
COOKIE_SAMESITE = settings.cookie_samesite
DRAINPILOT_SILENT = settings.drainpilot_silent
MODE_DEMO_RESEAU = settings.drainpilot_mode_demo_reseau
TARGET_CRS = settings.target_crs
WGS84_CRS = settings.wgs84_crs
MAX_CLUSTERS = settings.max_clusters
SYNC_DELTA_MAX_DAYS = settings.sync_delta_max_days
VERSION_INCREMENT_ON_UPDATE = settings.version_increment_on_update
GPKG_CACHE_DIR = settings.gpkg_cache_dir
SQL_ECHO = settings.sql_echo
