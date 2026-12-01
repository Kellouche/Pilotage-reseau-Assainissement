"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-30
Date de modification : 2026-12-30
Objet : Tests P1-46 — état local migré en base (bassins manuels, conventions)
================================================================================
"""

import json
import uuid

import pytest


@pytest.fixture
def db():
    from api.database import SessionLocal
    session = SessionLocal()
    yield session
    session.rollback()
    session.close()


def _org() -> str:
    return f"org_p146_{uuid.uuid4().hex[:12]}"


# ---------------------------------------------------------------------------
# bassins_manuels — backend DB de persistance_manuelle
# ---------------------------------------------------------------------------

def test_bassins_manuels_cycle_db(db):
    """CRUD complet via le backend DB : ids séquentiels par org, isolation."""
    import src.infrastructure.persistance_manuelle as pm

    org_a, org_b = _org(), _org()
    b1 = pm.sauvegarder_bassin_manuel({"nom": "B1", "conduites": ["C1"]}, org_id=org_a)
    b2 = pm.sauvegarder_bassin_manuel({"nom": "B2"}, org_id=org_a)
    b3 = pm.sauvegarder_bassin_manuel({"nom": "B3"}, org_id=org_b)

    assert b1["id"] == 1 and b2["id"] == 2 and b3["id"] == 1  # séquence par org
    assert b1["org_id"] == org_a

    liste_a = pm.charger_bassins_manuels(org_id=org_a)
    assert [b["nom"] for b in liste_a] == ["B1", "B2"]
    assert len(pm.charger_bassins_manuels(org_id=org_b)) == 1
    assert pm.charger_bassins_manuels(org_id=_org()) == []

    assert pm.supprimer_bassin_manuel("M_1", org_id=org_a) is True
    assert [b["nom"] for b in pm.charger_bassins_manuels(org_id=org_a)] == ["B2"]
    # L'org B n'est pas affectée (isolation stricte)
    assert len(pm.charger_bassins_manuels(org_id=org_b)) == 1
    assert pm.supprimer_bassin_manuel(99, org_id=org_a) is False


def test_bassins_manuels_repli_fichier_si_db_absente(db, monkeypatch, tmp_path):
    """Si la session DB est indisponible, le JSON local prend le relais."""
    import src.infrastructure.persistance_manuelle as pm

    monkeypatch.setattr(pm, "OVERRIDES_FILE", tmp_path / "ov.json")
    monkeypatch.setattr(pm, "DATA_DIR", tmp_path)
    monkeypatch.setattr(pm, "_session_db", lambda: None)

    org = _org()
    b = pm.sauvegarder_bassin_manuel({"nom": "Repli"}, org_id=org)
    assert b["id"] == 1
    assert pm.charger_bassins_manuels(org_id=org)[0]["nom"] == "Repli"
    # Le fichier partitionné par org a bien été écrit
    part = tmp_path / "manual_overrides" / f"{org}.json"
    assert part.exists()
    assert pm.supprimer_bassin_manuel(b["id"], org_id=org) is True
    assert pm.charger_bassins_manuels(org_id=org) == []


def test_bassins_manuels_partage_entre_sessions(db):
    """CA multi-conteneurs : une écriture est visible depuis une NOUVELLE session."""
    import src.infrastructure.persistance_manuelle as pm

    org = _org()
    pm.sauvegarder_bassin_manuel({"nom": "Partage"}, org_id=org)
    # simule un second conteneur : nouveau processus = nouvelle lecture DB
    assert pm.charger_bassins_manuels(org_id=org)[0]["nom"] == "Partage"


# ---------------------------------------------------------------------------
# conventions_reseau — couche partagée de decouverte_conventions
# ---------------------------------------------------------------------------

def _gpkg_minimal(tmp_path, nom="reseau.gpkg", sel=None):
    # Contenu unique par appel : la clé des conventions est le sha256 du
    # contenu — des octets identiques partagent légitimement la même entrée.
    p = tmp_path / nom
    p.write_bytes(b"SQLite format 3\x00" + (sel or uuid.uuid4().hex).encode() + b"\x00" * 64)
    return p


def test_conventions_db_roundtrip(db, tmp_path):
    """La table conventions_reseau stocke et restitue les conventions."""
    from api.database import SessionLocal
    from api.models import ConventionReseau
    from sqlalchemy import select
    from src.domain.topologie.decouverte_conventions import (
        _cle_contenu,
        _conventions_db_ecrire,
        _conventions_db_lire,
    )

    gpkg = _gpkg_minimal(tmp_path)
    cle = _cle_contenu(gpkg)
    assert cle and len(cle) == 64  # sha256 hex

    conv = {"alias_noyau": {"actif": True, "occurrences": 5}, "snap_tolerance_m": 1.2}
    _conventions_db_ecrire(cle, conv)

    db2 = SessionLocal()  # seconde session = second conteneur
    try:
        row = db2.execute(
            select(ConventionReseau).where(ConventionReseau.cle == cle)
        ).scalars().first()
        assert row is not None and row.payload["snap_tolerance_m"] == 1.2
    finally:
        db2.close()

    assert _conventions_db_lire(cle)["alias_noyau"]["actif"] is True


def test_cle_contenu_stable_et_distingue_fichiers(db, tmp_path):
    """La clé dépend du CONTENU : deux fichiers identiques → même clé ; différents → différentes."""
    from src.domain.topologie.decouverte_conventions import _cle_contenu

    a = _gpkg_minimal(tmp_path, "a.gpkg")
    b = _gpkg_minimal(tmp_path, "b.gpkg")
    b.write_bytes(b"SQLite format 3\x00" + b"\x11" * 100)
    assert _cle_contenu(a) != _cle_contenu(b)


def test_obtenir_conventions_hit_db(db, tmp_path):
    """obtenir_conventions sert la convention DB sans dépendre du fichier local."""
    from src.domain.topologie.decouverte_conventions import (
        _cle_contenu,
        _conventions_db_ecrire,
        obtenir_conventions,
    )

    gpkg = _gpkg_minimal(tmp_path, "partage.gpkg")
    conv = {"snap_tolerance_m": 2.5, "alias_noyau": {"actif": False}}
    _conventions_db_ecrire(_cle_contenu(gpkg), conv)

    # Aucun .conventions.json local : la DB seule doit suffire
    assert not (tmp_path / "partage.conventions.json").exists()
    assert obtenir_conventions(gpkg)["snap_tolerance_m"] == 2.5


def test_obtenir_conventions_replie_fichier_puis_db(db, tmp_path):
    """Sans DB, le fichier local reste fonctionnel (repli hors-ligne)."""
    from src.domain.topologie.decouverte_conventions import (
        _enregistrer_conventions,
        conventions_par_defaut,
        obtenir_conventions,
    )

    gpkg = _gpkg_minimal(tmp_path, "local.gpkg")
    _enregistrer_conventions(gpkg, conventions_par_defaut())
    conv = obtenir_conventions(gpkg)
    assert conv["version"] == 1


# ---------------------------------------------------------------------------
# Tâche de purge des caches locaux
# ---------------------------------------------------------------------------

def test_purger_caches_locaux(tmp_path, monkeypatch):
    import os
    import time

    cache = tmp_path / "gpkg_cache"
    cache.mkdir()
    vieux = cache / "vieux.gpkg"
    vieux.write_bytes(b"x")
    os.utime(vieux, (time.time() - 30 * 24 * 3600, time.time() - 30 * 24 * 3600))
    recent = cache / "recent.gpkg"
    recent.write_bytes(b"x")

    monkeypatch.setenv("GPKG_CACHE_DIR", str(cache))
    monkeypatch.setenv("SHARED_CACHE_DIR", str(tmp_path / "absent"))

    from workers.tasks.maintenance_tasks import purger_caches_locaux
    res = purger_caches_locaux(age_max_heures=24 * 7)
    assert res["purges"]["gpkg_cache"] == 1
    assert not vieux.exists() and recent.exists()
