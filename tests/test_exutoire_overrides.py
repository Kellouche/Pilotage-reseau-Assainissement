"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-03
Date de modification : 2026-12-03
Objet : Tests des overrides manuels d'exutoires (P2-21) — exclusions,
        exutoires secondaires, inventaire API et snap spatial.
================================================================================
"""
import networkx as nx
import pytest
from api.services.exutoire_overrides_service import (
    lister_exutoires,
    normaliser_overrides,
    snap_noeud_proche,
)
from src.domain.detecteur_exutoires import trouver_exutoires_physiques


def _graphe_simple():
    """A (regard) → B (rejet) : B est l'exutoire physique détecté."""
    G = nx.DiGraph()
    G.add_node("A", type="regard", nom="Regard A", x=0.0, y=0.0)
    G.add_node("B", type="rejet", nom="Rejet B", x=100.0, y=0.0)
    G.add_node("C", type="regard", nom="Regard C", x=50.0, y=50.0)
    G.add_edge("A", "B", type="canalisation")
    G.add_edge("C", "A", type="canalisation")
    return G


def test_exutoire_detecte_sans_override():
    G = _graphe_simple()
    ex = trouver_exutoires_physiques(G, inclure_exutoires_implicites=True)
    assert "B" in ex
    assert ex["B"]["type"] == "rejet"


def test_exclusion_retire_exutoire_meme_implicite():
    G = _graphe_simple()
    ex = trouver_exutoires_physiques(
        G, inclure_exutoires_implicites=True, exclus=["B"])
    # B est exclu : ni physique ni promu exutoire implicite.
    assert "B" not in ex


def test_secondaire_promut_noeud_generique():
    G = _graphe_simple()
    ex = trouver_exutoires_physiques(
        G, inclure_exutoires_implicites=True, secondaires=["C"])
    assert "C" in ex
    assert ex["C"]["type"] == "exutoire_secondaire"
    assert ex["C"]["exutoire_secondaire"] is True
    assert "B" in ex  # l'exutoire détecté est conservé


def test_exclusion_prime_sur_secondaire():
    G = _graphe_simple()
    ex = trouver_exutoires_physiques(
        G, inclure_exutoires_implicites=True,
        exclus=["B"], secondaires=["B"])
    assert "B" not in ex


def test_secondaire_inconnu_ignore():
    G = _graphe_simple()
    ex = trouver_exutoires_physiques(
        G, inclure_exutoires_implicites=True, secondaires=["INEXISTANT"])
    assert "INEXISTANT" not in ex


def test_normaliser_overrides_dedoublonne():
    out = normaliser_overrides({"exclus": ["B", "B", " A "], "secondaires": ["C"]})
    assert out["exclus"] == ["B", "A"]
    assert out["secondaires"] == ["C"]


def test_normaliser_overrides_rejette_non_liste():
    with pytest.raises(ValueError):
        normaliser_overrides({"exclus": "B"})


def test_lister_exutoires_annote_overrides():
    G = _graphe_simple()
    res = lister_exutoires(G, {"exclus": ["B"], "secondaires": ["C"]})
    par_id = {e["id"]: e for e in res["exutoires"]}
    assert par_id["B"]["exclu"] is True
    assert par_id["C"]["secondaire"] is True
    assert res["overrides"]["exclus"] == ["B"]


def test_snap_noeud_proche_wgs84():
    G = _graphe_simple()
    G.graph["crs"] = "EPSG:2154"
    # Convertit les coords Lambert (0,0)/(100,0) projetées → WGS84 pour le clic.
    from pyproj import Transformer
    tr = Transformer.from_crs("EPSG:2154", "EPSG:4326", always_xy=True)
    lng, lat = tr.transform(100.0, 0.0)  # position du nœud B
    noeud = snap_noeud_proche(G, lng, lat, tolerance_m=5.0)
    assert noeud is not None
    assert noeud["id"] == "B"
    assert noeud["type"] == "rejet"


def test_snap_noeud_proche_hors_tolerance():
    G = _graphe_simple()
    G.graph["crs"] = "EPSG:2154"
    # Point WGS84 très éloigné des nœuds projetés.
    assert snap_noeud_proche(G, 3.0, 46.0, tolerance_m=1.0) is None


def test_resoudre_contexte_exutoires(tmp_path):
    """Le projet est résolu via source_gpkg_key et l'empreinte change
    avec les overrides — elle entre dans la clé de cache de sectorisation
    et dans celle du moteur (filtrage_bassin / apports)."""
    import uuid

    from api.core.auth import hash_password
    from api.database import SessionLocal
    from api.models import Membership, Organization, Project, User
    from api.services.exutoire_overrides_service import (
        resoudre_contexte_exutoires,
    )

    db_session = SessionLocal()

    gpkg = tmp_path / "reseau_ovr.gpkg"
    gpkg.write_bytes(b"gpkg-placeholder")

    sfx = uuid.uuid4().hex[:8]
    org = Organization(id=f"ovro_{sfx}", name="Org Ovr",
                       slug=f"org-ovr-{sfx}")
    user = User(id=f"ovru_{sfx}", email=f"ovr_{sfx}@test.dz",
                password_hash=hash_password("OvrPass2026!"),
                full_name="User Ovr", email_verified=True)
    mem = Membership(org_id=org.id, user_id=user.id, role="admin")
    proj = Project(id=f"ovrp_{sfx}", org_id=org.id,
                   name=f"Projet Ovr {sfx}", slug=f"proj-ovr-{sfx}",
                   is_archived=False, source_gpkg_key=str(gpkg),
                   exutoire_overrides={"exclus": ["15"], "secondaires": []})
    db_session.add_all([org, user, mem, proj])
    db_session.commit()
    try:
        p_cible, exclus, secondaires, emp = resoudre_contexte_exutoires(
            db_session, str(gpkg))
        assert p_cible is not None and p_cible.id == proj.id
        assert exclus == ["15"] and secondaires == []
        assert emp

        # Sans overrides → empreinte vide (cache historique préservé).
        proj.exutoire_overrides = {}
        db_session.commit()
        _, e2, s2, emp2 = resoudre_contexte_exutoires(db_session, str(gpkg))
        assert e2 == [] and s2 == [] and emp2 == ""

        # GPKG inconnu → aucun projet résolu.
        p_inconnu, *_ = resoudre_contexte_exutoires(
            db_session, str(tmp_path / "inconnu.gpkg"))
        assert p_inconnu is None
    finally:
        db_session.query(Project).filter(Project.id == proj.id).delete(
            synchronize_session=False)
        db_session.query(Membership).filter(
            Membership.org_id == org.id).delete(synchronize_session=False)
        db_session.query(User).filter(User.id == user.id).delete(
            synchronize_session=False)
        db_session.query(Organization).filter(
            Organization.id == org.id).delete(synchronize_session=False)
        db_session.commit()
        db_session.close()
