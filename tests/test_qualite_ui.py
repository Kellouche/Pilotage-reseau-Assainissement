"""
Tests de validation de l'interface Cockpit Qualité Réseau V2.1 (Lot 4).
Spec : docs/05_CONTROLE_QUALITE_V2.md §6/§7.
"""
from api.core.auth import create_access_token
from api.database import SessionLocal
from api.main import app
from api.models import Membership, Organization, User
from fastapi.testclient import TestClient


def _client_qualite_authentifie():
    """P1-65 — client authentifié sur un locataire DÉDIÉ (ordre aléatoire :
    ne dépend plus de la présence d'un user vérifié laissé par un autre
    test dans la base partagée)."""
    db = SessionLocal()
    try:
        org = db.query(Organization).filter_by(id="org_qualite_ui").first()
        if not org:
            org = Organization(id="org_qualite_ui", name="Org Qualite UI",
                               slug="org-qualite-ui", is_active=True)
            db.add(org)
            db.flush()
        user = db.query(User).filter_by(id="user_qualite_ui").first()
        if not user:
            user = User(id="user_qualite_ui", email="qualite_ui@test.fr",
                        is_active=True, email_verified=True,
                        password_hash="dummy")
            db.add(user)
            db.flush()
        if not db.query(Membership).filter_by(
                user_id=user.id, org_id=org.id).first():
            db.add(Membership(user_id=user.id, org_id=org.id, role="engineer"))
        db.commit()
        token = create_access_token({"sub": user.id, "type": "access"})
    finally:
        db.close()
    client = TestClient(app)
    client.cookies.set("access_token", token)
    return client


def test_qualite_ui_redirection_anonyme():
    """Un utilisateur non authentifié est redirigé vers /login."""
    client = TestClient(app)
    resp = client.get("/qualite", follow_redirects=False)
    assert resp.status_code == 302
    assert "/login" in resp.headers.get("location", "")


def test_qualite_ui_structure_et_contrat():
    """L'UI V2.1 contient tous les composants interactifs et les contrats d'API."""
    client = _client_qualite_authentifie()
    resp = client.get("/qualite")
    assert resp.status_code == 200
    html = resp.text

    # Le JS est externalisé (docs/CONVENTIONS_CODE.md — découpage 600
    # lignes) : les contrats d'API et fonctions vivent dans les modules
    # statiques, plus dans le HTML. On concatène pour le contrat.
    js_qualite = ""
    for _src in (
        "/static/js/qualite/qualite_etat_carte.js",
        "/static/js/qualite/qualite_file_fiche.js",
        "/static/js/qualite/qualite_table_modals.js",
    ):
        assert _src in html, f"script {_src} non référencé"
        _r = client.get(_src)
        assert _r.status_code == 200, f"{_src} -> {_r.status_code}"
        js_qualite += _r.text
    html += js_qualite

    # 1. Bibliothèques cartographiques
    assert "leaflet.js" in html.lower()
    assert "leaflet.markercluster" in html.lower()

    # 2. Conteneurs majeurs Split-Screen V2.1
    assert 'id="map"' in html
    assert 'id="queue-stepper-bar"' in html
    assert 'id="fiche-container"' in html
    assert 'id="anom-table-tbody"' in html
    assert 'id="kpi-verdict"' in html
    assert 'id="kpi-score-topo"' in html
    assert 'id="kpi-score-alti"' in html
    assert 'id="chk-toggle-n3"' in html

    # 3. Routes API référencées dans le script client
    assert "/api/v1/qualite" in html
    assert "/synthese" in html
    assert "/anomalies.geojson" in html
    assert "/statut" in html

    # 4. Fonction de retour cockpit et actions de correction directe
    assert "retournerCockpit" in html
    assert "modal-edit-conduite" in html
    assert "btn-edit-attr" in html
    assert "inverserSensEcoulement" in html
