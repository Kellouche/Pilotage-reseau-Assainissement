"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-30
Date de modification : 2026-11-30
Objet : Tests P1-10/P1-11 — Settings centralisé et échec rapide en production.
================================================================================
"""

import pytest
from config.settings import Settings


def _prod_complet(monkeypatch):
    """Environnement production minimal valide pour isoler chaque cas."""
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("JWT_SECRET_KEY", "x" * 48)
    monkeypatch.setenv("DB_PASSWORD", "motdepasse-fort")
    monkeypatch.setenv("SMTP_HOST", "smtp.exemple.dz")
    monkeypatch.setenv("SMTP_USER", "noreply@exemple.dz")
    monkeypatch.setenv("SMTP_PASSWORD", "smtp-secret")
    monkeypatch.setenv("API_RELOAD", "false")
    monkeypatch.setenv("CELERY_TASK_ALWAYS_EAGER", "false")
    monkeypatch.setenv("DRAINPILOT_MODE_DEMO_RESEAU", "false")
    monkeypatch.setenv("STORAGE_BACKEND", "local")


def test_p1_10_settings_valide_app_env(monkeypatch):
    """APP_ENV hors énumération → erreur de validation à l'instanciation."""
    monkeypatch.setenv("APP_ENV", "bogus")
    with pytest.raises(Exception):
        Settings(_env_file=None)


def test_p1_10_settings_defauts_coherents(monkeypatch):
    """Sans surcharge, les URLs dérivées sont composées correctement."""
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)
    s = Settings(_env_file=None, app_env="development",
                 db_host="h", db_port="5432", db_name="n",
                 db_user="u", db_password="p",
                 redis_host="rh", redis_port=6379)
    assert s.database_url == "postgresql+psycopg2://u:p@h:5432/n"
    assert s.redis_url == "redis://rh:6379/0"
    assert s.celery_broker_url == "redis://rh:6379/0"
    assert s.celery_result_backend == "redis://rh:6379/1"


def test_p1_13_secret_lu_depuis_fichier(monkeypatch, tmp_path):
    """JWT_SECRET_KEY_FILE=/run/secrets/jwt → contenu du fichier comme valeur."""
    f = tmp_path / "jwt_secret"
    f.write_text("s" * 48, encoding="utf-8")
    monkeypatch.setenv("JWT_SECRET_KEY_FILE", str(f))
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    s = Settings(_env_file=None, app_env="development")
    assert s.jwt_secret_key == "s" * 48


def test_p1_11_prod_complete_acceptee(monkeypatch):
    """Configuration production complète → Settings instancié sans erreur."""
    _prod_complet(monkeypatch)
    s = Settings(_env_file=None)
    assert s.app_env == "production"


def test_p1_11_prod_sans_jwt_refusee(monkeypatch):
    """JWT_SECRET_KEY absent en production → ValueError explicite."""
    _prod_complet(monkeypatch)
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("JWT_SECRET_KEY_FILE", raising=False)
    with pytest.raises(Exception, match="JWT_SECRET_KEY"):
        Settings(_env_file=None)


def test_p1_11_prod_jwt_trop_court_refusee(monkeypatch):
    """JWT_SECRET_KEY < 32 caractères en production → refus."""
    _prod_complet(monkeypatch)
    monkeypatch.setenv("JWT_SECRET_KEY", "trop-court")
    with pytest.raises(Exception, match="32"):
        Settings(_env_file=None)


def test_p1_11_prod_sans_db_password_refusee(monkeypatch):
    """DB_PASSWORD absent en production → refus."""
    _prod_complet(monkeypatch)
    monkeypatch.delenv("DB_PASSWORD", raising=False)
    with pytest.raises(Exception, match="DB_PASSWORD"):
        Settings(_env_file=None)


def test_p1_11_prod_sans_smtp_refusee(monkeypatch):
    """SMTP incomplet en production → refus (emails transactionnels requis)."""
    _prod_complet(monkeypatch)
    monkeypatch.delenv("SMTP_PASSWORD", raising=False)
    with pytest.raises(Exception, match="SMTP"):
        Settings(_env_file=None)


def test_p1_11_prod_api_reload_refuse(monkeypatch):
    """API_RELOAD=true en production → refus."""
    _prod_complet(monkeypatch)
    monkeypatch.setenv("API_RELOAD", "true")
    with pytest.raises(Exception, match="API_RELOAD"):
        Settings(_env_file=None)


def test_p1_11_prod_celery_eager_refuse(monkeypatch):
    """CELERY_TASK_ALWAYS_EAGER=true en production → refus."""
    _prod_complet(monkeypatch)
    monkeypatch.setenv("CELERY_TASK_ALWAYS_EAGER", "true")
    with pytest.raises(Exception, match="CELERY_TASK_ALWAYS_EAGER"):
        Settings(_env_file=None)


def test_p1_11_prod_mode_demo_refuse(monkeypatch):
    """DRAINPILOT_MODE_DEMO_RESEAU=true en production → refus."""
    _prod_complet(monkeypatch)
    monkeypatch.setenv("DRAINPILOT_MODE_DEMO_RESEAU", "true")
    with pytest.raises(Exception, match="MODE_DEMO"):
        Settings(_env_file=None)


def test_p1_11_dev_incomplet_accepte(monkeypatch):
    """Hors production, une configuration incomplète reste tolérée."""
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.delenv("DB_PASSWORD", raising=False)
    s = Settings(_env_file=None)
    assert s.app_env == "development"
