"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-16
Date de modification : 2026-12-16
Objet : P2-44, correctifs D5 et D6 issus des épreuves du fichier ville.
        D5 : chaque couche candidate affiche son nombre d'entités (fenêtre des
        couches refaite en P3-51) : on distingue 1 587 regards d'un leurre.
        D6 : le refus par quota nomme la couche comptée et, si elle n'a pas
        été reconnue avec certitude, dit pourquoi et comment corriger
        (fichier d'épreuve C : leurre de 2 841 points).
================================================================================
"""
import os

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

from pathlib import Path  # noqa: E402

import api.core.quotas as quotas  # noqa: E402
import pyogrio  # noqa: E402
import pytest  # noqa: E402
from api.services.couches_config_cycle import meta_import_detection  # noqa: E402

EPREUVES = Path("data/epreuves_mappage")


def _meta(nom):
    p = EPREUVES / nom
    return meta_import_detection(p, [n for n, _ in pyogrio.list_layers(p)])


@pytest.fixture
def org_demo(monkeypatch):
    """Organisation en essai Démo, plafond 2 000 regards (sans base de données)."""
    monkeypatch.setattr(quotas, "get_trial_status", lambda org: {"is_trial": True, "is_expired": False})
    monkeypatch.setattr(quotas, "plan_effectif", lambda org: {"name": "Démo", "max_nodes": 2000})
    return object()


# ---------------------------------------------------------------------------
# D5
# ---------------------------------------------------------------------------

def test_d5_cartes_de_couches_avec_nombre_d_entites():
    rendu = Path("static/js/app/configuration_couches_rendu.js").read_text(encoding="utf-8")
    assert "nb_entites} entités" in rendu
    assert "_meta(parNom[o.nom])" in rendu  # chaque carte candidate porte la méta de sa couche


# ---------------------------------------------------------------------------
# D6
# ---------------------------------------------------------------------------

def test_d6_meta_nomme_la_couche_comptee():
    c = _meta("C_piege_quota.gpkg")
    assert c["couche_quota"] == "Calque_P9" and c["nb_regards"] == 2841
    assert c["origine_quota"] != "certaine"
    a = _meta("A_couches_anonymes.gpkg")
    assert a["couche_quota"] == "Calque_P1" and a["nb_regards"] == 1587


def test_d6_message_de_refus_explicite(org_demo):
    c = _meta("C_piege_quota.gpkg")
    ok, msg = quotas.check_network_size_quota(org_demo, c["nb_regards"], c["couche_quota"], c["origine_quota"])
    assert not ok
    assert "« Calque_P9 » (2841 points)" in msg
    assert "retirez-la du fichier" in msg and "réimportez" in msg
    assert "votre réseau" not in msg  # les points comptés ne sont pas forcément le réseau


def test_d6_couche_certaine_sans_conseil(org_demo):
    ok, msg = quotas.check_network_size_quota(org_demo, 2500, "Regards", "certaine")
    assert not ok and "« Regards » (2500 points)." in msg
    assert "retirez-la" not in msg


def test_d6_repli_sur_la_plus_grande_couche(org_demo):
    ok, msg = quotas.check_network_size_quota(org_demo, 2500, "Calque_X", "repli")
    assert "plus grande couche de points" in msg


def test_d6_appel_historique_inchange(org_demo):
    ok, msg = quotas.check_network_size_quota(org_demo, 2500)
    assert not ok and "Décompte fait" not in msg
    assert quotas.check_network_size_quota(org_demo, 1500) == (True, None)


def test_d6_le_conseil_du_message_fonctionne(tmp_path, org_demo):
    """Renommer la couche des regards en « regards » suffit : elle est comptée, le quota passe."""
    src, dst = EPREUVES / "C_piege_quota.gpkg", tmp_path / "C_renomme.gpkg"
    for ancien, nouveau in (("Calque_P1", "regards"), ("Calque_L1", "Calque_L1"), ("Calque_P9", "Calque_P9")):
        df = pyogrio.read_dataframe(src, layer=ancien)
        options = {"FID": "fid_pk"} if "fid" in df.columns else {}
        pyogrio.write_dataframe(df, dst, layer=nouveau, driver="GPKG", layer_options=options)
    m = meta_import_detection(dst, [n for n, _ in pyogrio.list_layers(dst)])
    assert (m["couche_quota"], m["origine_quota"], m["nb_regards"]) == ("regards", "certaine", 1587)
    assert quotas.check_network_size_quota(org_demo, m["nb_regards"], m["couche_quota"], m["origine_quota"]) == (True, None)
