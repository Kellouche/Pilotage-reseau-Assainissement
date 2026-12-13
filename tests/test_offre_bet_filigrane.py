"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : Test D-04 (audit offre BET) — filigrane des 5 exports (.inp, .rpt,
        PDF ordre de mission, rapport diagnostic, extraction pochoir) pour
        les 3 plans : absent pour BET, présent pour Académique et Démo.
================================================================================
"""

import base64
import io
import json
import re
import zipfile
import zlib
from types import SimpleNamespace

import pytest
from api.core.watermark import WATERMARK_ACADEMIQUE, WATERMARK_EVALUATION
from api.main import app
from api.routes import simulations as sim_routes
from starlette.testclient import TestClient

from tests.test_extraction_pochoir import (  # noqa: F401
    POLYGONE,
    _creer_contexte,
    _creer_gpkg_reseau,
    _h,
    _supprimer_contexte,
    _uid,
)
from tests.test_extraction_pochoir import db as db_pochoir  # noqa: F401
from tests.test_rapport_pdf_expert import _sim as _donnees_rapport
from tests.test_resolution_simulation_courante import (  # noqa: F401
    _nettoyer,
    _org,
    _projet,
    _sim,
    db,
    env,
)

# plan -> filigrane attendu (None = aucun)
PLANS = [
    pytest.param("bet", None, id="bet"),
    pytest.param("education", WATERMARK_ACADEMIQUE, id="academique"),
    pytest.param("demo", WATERMARK_EVALUATION, id="demo"),
]
# Fragment commun aux deux filigranes, ASCII, utilisé pour les PDF
MARQUEUR_PDF = "NON CONTRACTUEL"


def _texte_pdf(pdf: bytes) -> str:
    """Texte brut des flux de contenu d'un PDF ReportLab (ASCII85 + Flate),
    sans dépendance à PyMuPDF (absent de la CI)."""
    morceaux = []
    for flux in re.findall(rb"stream\r?\n(.*?)endstream", pdf, flags=re.S):
        brut = flux.strip()
        try:
            if brut.endswith(b"~>"):
                brut = base64.a85decode(brut[:-2])
            brut = zlib.decompress(brut)
        except Exception:
            pass
        morceaux.append(brut.decode("latin-1", errors="ignore"))
    return "\n".join(morceaux)


@pytest.fixture
def contexte_sim(db, env):  # noqa: F811
    """Fabrique : organisation du plan donné + projet + simulation exportable."""
    crees = {"orgs": [], "projs": [], "sims": []}

    def _fabriquer(plan):
        org = _org(db)
        org.billing_plan = plan
        org.billing_status = "active"  # abonné (l'essai est borné au périmètre Démo)
        proj = _projet(db, org, tmp=env)
        data = _donnees_rapport()
        data["meta"]["cluster_id"] = 1
        data["rpt_content"] = "RAPPORT SWMM DE TEST\n"
        sim = _sim(db, org, proj, data, env, nom_suffix=plan)
        crees["orgs"].append(org)
        crees["projs"].append(proj)
        crees["sims"].append(sim)
        db.commit()
        return SimpleNamespace(org_id=org.id, org=org)

    yield _fabriquer
    _nettoyer(db, crees["orgs"], crees["projs"], crees["sims"])


def _verifier_texte(contenu, attendu):
    if attendu is None:
        assert "FILIGRANE" not in contenu
        assert WATERMARK_ACADEMIQUE not in contenu
        assert WATERMARK_EVALUATION not in contenu
    else:
        assert attendu in contenu


def _verifier_pdf(pdf, attendu):
    assert pdf.startswith(b"%PDF")
    texte = _texte_pdf(pdf)
    # garde-fou : l'extraction doit produire de vrais opérateurs de texte,
    # sinon l'absence du marqueur ne prouverait rien
    assert "Tj" in texte or "TJ" in texte, "extraction du texte PDF non concluante"
    if attendu is None:
        assert MARQUEUR_PDF not in texte
    else:
        assert MARQUEUR_PDF in texte


@pytest.mark.parametrize("plan,attendu", PLANS)
def test_export_inp(db, contexte_sim, plan, attendu):  # noqa: F811
    tenant = contexte_sim(plan)
    r = sim_routes.download_latest_inp(db=db, tenant=tenant)
    assert r.status_code == 200
    _verifier_texte(r.body.decode("utf-8"), attendu)


@pytest.mark.parametrize("plan,attendu", PLANS)
def test_export_rpt(db, contexte_sim, plan, attendu):  # noqa: F811
    tenant = contexte_sim(plan)
    r = sim_routes.download_latest_rpt(db=db, tenant=tenant)
    assert r.status_code == 200
    _verifier_texte(r.body.decode("utf-8"), attendu)


@pytest.mark.parametrize("plan,attendu", PLANS)
def test_export_pdf_ordre_mission(db, contexte_sim, plan, attendu):  # noqa: F811
    tenant = contexte_sim(plan)
    r = sim_routes.telecharger_ordre_mission_bms_pdf(db=db, tenant=tenant)
    assert r.status_code == 200
    _verifier_pdf(r.body, attendu)


@pytest.mark.parametrize("plan,attendu", PLANS)
def test_export_rapport_diagnostic(db, contexte_sim, plan, attendu):  # noqa: F811
    tenant = contexte_sim(plan)
    r = sim_routes.telecharger_rapport_diagnostic_pdf(db=db, tenant=tenant)
    assert r.status_code == 200
    _verifier_pdf(r.body, attendu)


@pytest.mark.parametrize("plan,attendu", PLANS)
def test_export_extraction_pochoir(db_pochoir, tmp_path, plan, attendu):  # noqa: F811
    sfx = _uid()
    gpkg = tmp_path / f"reseau_{sfx}.gpkg"
    _creer_gpkg_reseau(gpkg)
    ctx = _creer_contexte(db_pochoir, gpkg, sfx, billing_plan=plan)
    ctx["org"].billing_status = "active"
    db_pochoir.commit()
    try:
        client = TestClient(app)
        r = client.post(
            f"/api/v1/projets/{ctx['proj'].id}/extraction-pochoir",
            json={"nom": f"Filigrane_{plan}", "geojson": POLYGONE,
                  "inclure_reseau": True, "aux_layer_ids": []},
            headers=_h(ctx["token"]))
        assert r.status_code == 200, r.text
        url = r.json()["extraction"]["url_download"]
        rz = client.get(url, headers=_h(ctx["token"]))
        assert rz.status_code == 200
        zf = zipfile.ZipFile(io.BytesIO(rz.content))
        manifeste = json.loads(zf.read("manifeste.json").decode("utf-8"))
        if attendu is None:
            assert "filigrane" not in manifeste
            assert "LISEZMOI.txt" not in zf.namelist()
        else:
            assert manifeste["filigrane"] == attendu
            assert attendu in zf.read("LISEZMOI.txt").decode("utf-8")
    finally:
        _supprimer_contexte(db_pochoir, ctx)


# ---------------------------------------------------------------------------
# Constat annexe : l'export .inp du réseau (/network/export/inp) est une
# 6e voie d'export .inp, distincte de /simulations/download/inp.
# ---------------------------------------------------------------------------

_RAISON_D04B = (
    "D-04b : /network/export/inp (network_geo.export_network_inp) ne passe pas "
    "par apply_inp_watermark : un plan Académique ou Démo obtient le .inp du "
    "réseau sans filigrane.")
PLANS_INP_RESEAU = [
    pytest.param("bet", None, id="bet"),
    pytest.param("education", WATERMARK_ACADEMIQUE, id="academique",
                 marks=pytest.mark.xfail(strict=True, reason=_RAISON_D04B)),
    pytest.param("demo", WATERMARK_EVALUATION, id="demo",
                 marks=pytest.mark.xfail(strict=True, reason=_RAISON_D04B)),
]


@pytest.mark.parametrize("plan,attendu", PLANS_INP_RESEAU)
def test_export_inp_reseau_voie_network(db_pochoir, tmp_path, plan, attendu):  # noqa: F811
    sfx = _uid()
    gpkg = tmp_path / f"reseau_{sfx}.gpkg"
    _creer_gpkg_reseau(gpkg)
    gpkg.with_suffix(".inp").write_text("[TITLE]\nReseau de test\n", encoding="utf-8")
    ctx = _creer_contexte(db_pochoir, gpkg, sfx, billing_plan=plan)
    ctx["org"].billing_status = "active"
    db_pochoir.commit()
    try:
        r = TestClient(app).get("/api/v1/network/export/inp", headers=_h(ctx["token"]))
        assert r.status_code == 200, r.text[:300]
        _verifier_texte(r.text, attendu)
    finally:
        _supprimer_contexte(db_pochoir, ctx)
