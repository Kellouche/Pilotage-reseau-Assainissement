"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : P6-01 — mode Démo (APP_MODE=demo) : SQLite imposé, production acceptée
        sans PostgreSQL/SMTP, mode complet inchangé.
================================================================================
"""

import pytest
from config.settings import Settings

_SECRET = "s" * 40


def _reglages(**kw):
    # Valeurs explicites : le conftest injecte DATABASE_URL & co. dans l'environnement.
    base = dict(_env_file=None, jwt_secret_key=_SECRET, api_reload=False,
                database_url="", db_password="", smtp_host="", smtp_user="",
                smtp_password="", celery_task_always_eager=False)
    base.update(kw)
    return Settings(**base)


def test_mode_demo_impose_sqlite_et_eager():
    s = _reglages(app_mode="demo", demo_db_path="data/x.db",
                  database_url="postgresql+psycopg2://u:p@h/db")
    assert s.est_mode_demo
    assert s.database_url == "sqlite:///data/x.db"
    assert s.storage_backend == "local"
    assert s.celery_task_always_eager is True


def test_mode_demo_production_sans_postgres_ni_smtp():
    s = _reglages(app_mode="demo", app_env="production")
    assert s.database_url.startswith("sqlite:///")


def test_mode_demo_production_exige_toujours_un_secret_jwt():
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        _reglages(app_mode="demo", app_env="production", jwt_secret_key="")


def test_mode_complet_production_exige_toujours_db_et_smtp():
    with pytest.raises(ValueError) as exc:
        _reglages(app_mode="full", app_env="production")
    assert "DB_PASSWORD" in str(exc.value) and "SMTP" in str(exc.value)


def test_mode_complet_garde_postgres_par_defaut():
    s = _reglages(app_mode="full")
    assert s.database_url.startswith("postgresql")
    assert not s.est_mode_demo
