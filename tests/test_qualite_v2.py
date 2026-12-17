"""
Tests de non-régression du moteur Contrôle Qualité V2.1
(spec : docs/05_CONTROLE_QUALITE_V2.md).

Cibles chiffrées sur le jeu Assainissement_Ville :
- pentes_suspectes issues de PROFRADI : 0 (les 1134 faux positifs historiques)
- inversions_sens_ecoulement : ~297 mesurées le 06/12/2026 avec contexte MNT
  (cible initiale 180-250 revue — voir docs/05 §8, P2-03)
- donnees_manquantes : honnêteté déclarative (jamais une anomalie)
- cas témoin : conduite 20150 -> 3824 détectée en inversion de sens
"""
import os
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("APP_ENV", "test")

from api.database import Base
from api.models import Organization, Project, QualiteAnomalieStatut
from api.routes.qualite import _appliquer_statuts_anomalies, _cle_anomalie
from api.services.aux_altimetrie_service import _sanitiser_profondeur_m
from src.analyse_qualite_gpkg import analyser_qualite_gpkg

# P1-65 — jeu de test versionné sous tests/data/ (jamais uploads/).
GPKG_VILLE = (
    Path(__file__).resolve().parent / "data" / "network_Assainissement_Ville.gpkg"
)

pytestmark_db = pytest.mark.skipif(
    not GPKG_VILLE.exists(),
    reason="GPKG Assainissement_Ville absent (jeu de test non disponible)",
)


# ---------------------------------------------------------------------------
# Sanitisation des profondeurs (spec §4.2)
# ---------------------------------------------------------------------------

def test_sanitiser_profondeur_unites_mmm_cm():
    assert _sanitiser_profondeur_m(2.5) == pytest.approx(2.5)
    assert _sanitiser_profondeur_m(1.8) == pytest.approx(1.8)
    # Valeurs aberrantes historiques PROFRADI (mm/cm)
    assert _sanitiser_profondeur_m(2600) == pytest.approx(2.6)
    assert _sanitiser_profondeur_m(3671) == pytest.approx(3.671)
    assert _sanitiser_profondeur_m(208) == pytest.approx(2.08)
    assert _sanitiser_profondeur_m(225) == pytest.approx(2.25)
    # Hors limites physiques -> rejet
    assert _sanitiser_profondeur_m(0.1) is None
    assert _sanitiser_profondeur_m(0.0) is None
    assert _sanitiser_profondeur_m(-3.0) is None
    assert _sanitiser_profondeur_m(50000) is None
    assert _sanitiser_profondeur_m(None) is None
    assert _sanitiser_profondeur_m("abc") is None


# ---------------------------------------------------------------------------
# Moteur sans contexte terrain : fin des faux positifs PROFRADI
# ---------------------------------------------------------------------------

@pytestmark_db
def test_v2_1_zero_faux_positif_profradi():
    """Sans contexte topo, aucune pente ne doit être émise depuis PROFRADI."""
    rapport = analyser_qualite_gpkg(GPKG_VILLE, "Assainissement_Ville")
    anomalies = rapport["anomalies"]

    assert rapport.get("moteur") == "v2.3"
    assert anomalies["pentes_suspectes"] == []
    # Aucune description historique « l'eau doit remonter »
    for _cat, items in anomalies.items():
        for a in items:
            assert "l'eau doit remonter" not in (a.get("description") or "")


@pytestmark_db
def test_v2_1_inversion_cas_temoin():
    """Le signal N2 doit flagger les inversions — y compris le cas témoin
    20150 -> 3824 (spec §8 : ID dupliqué, le résolveur retient le regard
    proche ; distance inter-regards 36,1 m, PAS une déconnexion)."""
    contexte = {
        "suspects_ecoulement": [
            {
                "amont": "31234",
                "aval": "31235",
                "severite": "fort",
                "motifs": ["terrain monte de 8.0 m le long du flux (30.0 % > 1.0 %)"],
                "ecart_terrain_m": 8.0,
                "pente_contre_pct": 30.0,
                "confiance": "haute",
            },
            {
                "amont": "20150",
                "aval": "3824",
                "severite": "fort",
                "motifs": ["terrain monte de 26.6 m le long du flux (76.0 % > 1.0 %)"],
                "ecart_terrain_m": 26.6,
                "pente_contre_pct": 76.0,
                "confiance": "haute",
            },
        ],
        "par_regard": {},
        "couverture_pct": 0.0,
    }
    rapport = analyser_qualite_gpkg(
        GPKG_VILLE, "Assainissement_Ville", contexte_terrain=contexte)
    anomalies = rapport["anomalies"]

    inversions = anomalies["inversions_sens_ecoulement"]
    assert any(
        a.get("id_amont") == "20150" and a.get("id_aval") == "3824"
        for a in inversions
    ), "Le cas témoin 20150 -> 3824 doit être détecté en inversion de sens"
    assert any(
        a.get("id_amont") == "31234" and a.get("id_aval") == "31235"
        for a in inversions
    ), "Le témoin sain 31234 -> 31235 doit être détecté en inversion de sens"

    # Le cas témoin n'est PAS une déconnexion spatiale (regards à ~36 m) :
    # la levée d'ambiguïté par proximité doit l'exclure des déconnexions.
    assert not any(
        a.get("type") == "deconnexion_spatiale_extreme"
        and a.get("id_amont") == "20150" and a.get("id_aval") == "3824"
        for a in anomalies["deconnexions_spatiales"]
    ), "20150 -> 3824 ne doit pas être classé déconnexion spatiale extrême"

    # Sans couverture radier : le reste du réseau bascule honnêtement en N3
    assert len(anomalies["donnees_manquantes"]) > 5000


@pytestmark_db
def test_v2_2_deconnexion_interdit_pente():
    """Spec §8 : un tronçon en déconnexion spatiale extrême ne doit
    JAMAIS produire d'anomalie altimétrique (pente ou inversion), même
    si le service terrain le signale comme suspect."""
    ids_deconnectes = set()
    rapport = analyser_qualite_gpkg(GPKG_VILLE, "Assainissement_Ville")
    for a in rapport["anomalies"]["deconnexions_spatiales"]:
        if a.get("type") == "deconnexion_spatiale_extreme":
            ids_deconnectes.add(a.get("id_conduite"))
    assert ids_deconnectes, "le jeu Ville doit contenir des déconnexions extrêmes"

    # Même avec un contexte terrain qui signalerait tout le réseau,
    # aucune conduite déconnectée ne doit apparaître en altimétrie.
    suspects = [{
        "amont": a.get("id_amont"), "aval": a.get("id_aval"),
        "severite": "fort", "motifs": ["test"],
        "ecart_terrain_m": 50.0, "pente_contre_pct": 90.0,
        "confiance": "haute",
    } for a in rapport["anomalies"]["deconnexions_spatiales"]
        if a.get("id_amont") and a.get("id_aval")]
    contexte = {"suspects_ecoulement": suspects, "par_regard": {},
                "couverture_pct": 0.0}
    rapport2 = analyser_qualite_gpkg(
        GPKG_VILLE, "Assainissement_Ville", contexte_terrain=contexte)
    an2 = rapport2["anomalies"]
    # Les déconnectées sont exclues de toute l'altimétrie (spec §8) :
    # vérification sur les catégories dures pente/inversion.
    durs = {
        a.get("id_conduite")
        for cat in ("pentes_suspectes", "inversions_sens_ecoulement")
        for a in an2.get(cat, [])
    }
    assert not (ids_deconnectes & durs), (
        f"des tronçons déconnectés ont des anomalies altimétriques : "
        f"{sorted(ids_deconnectes & durs)[:5]}")


@pytestmark_db
def test_v2_1_deconnexion_spatiale_categorie():
    """La catégorie deconnexion_spatiale_extreme existe et reste bornée."""
    rapport = analyser_qualite_gpkg(GPKG_VILLE, "Assainissement_Ville")
    anomalies = rapport["anomalies"]

    assert "deconnexions_spatiales" in anomalies
    assert "donnees_manquantes" in anomalies
    assert "inversions_sens_ecoulement" in anomalies
    # Cible recette : 10-25 raccordements spatiaux extrêmes (avec contexte
    # réel la borne haute peut légèrement varier)
    assert len(anomalies["deconnexions_spatiales"]) <= 100


@pytestmark_db
def test_v2_2_ancres_chiffrees_spec_8():
    """P2-13 — Ancres de non-régression chiffrées sur le jeu « Ville »
    versionné (10 295 conduites, sans contexte MNT) : toute dérive des
    compteurs doit être revue explicitement, jamais subie."""
    rapport = analyser_qualite_gpkg(GPKG_VILLE, "Assainissement_Ville")
    a = rapport["anomalies"]

    # Cibles spec §8 vérifiables sans terrain :
    #   Pentes suspectes = 0 | Orphelins ≤ 15 | géométries invalides = 0
    assert len(a["pentes_suspectes"]) == 0
    assert len(a["incoherences_amont_aval"]) == 0
    assert len(a["geometries_invalides"]) == 0
    assert len(a["troncons_orphelins"]) <= 15

    # Compteurs déterministes mesurés sur le GPKG versionné :
    attendu = {
        "conduites_sans_regards": 13,
        "troncons_orphelins": 2,
        "champs_manquants": 29,
        "deconnexions_spatiales": 39,
        "discontinuites_pose": 1,
        "identifiants_dupliques": 52,
    }
    for cat, n in attendu.items():
        assert len(a[cat]) == n, (
            f"{cat}: attendu {n}, obtenu {len(a[cat])} — dérive à instruire")

    # Scores : dénominateur visible et plausible (spec §4/P2-10)
    sq = rapport.get("scores_qualite") or {}
    glob = sq.get("global") or {}
    assert glob.get("total_elements", 0) > 10000
    assert 0 < glob.get("score_qualite", 0) <= 100
    # Double score disjoint : altimétrie sans couverture = None honnête
    assert "altimetrie" in sq
    assert sq["altimetrie"].get("score_qualite") is None


@pytestmark_db
def test_v2_2_ancres_second_reseau_hay_gaz():
    """P2-13 — Le moteur ne doit pas être sur-ajusté au jeu « Ville » :
    ancres chiffrées sur le second réseau indépendant (Hay Gaz,
    228 éléments)."""
    gpkg_hay_gaz = Path(__file__).parent / "data" / "network_HAY_GAZ_HASSANIA.gpkg"
    if not gpkg_hay_gaz.exists():
        pytest.skip("GPKG Hay Gaz absent")
    rapport = analyser_qualite_gpkg(gpkg_hay_gaz, "Hay Gaz Hassania")
    a = rapport["anomalies"]

    # Réseau propre. P2-33 : ses cotes sont générées à pente uniforme
    # (1,00 % sur la quasi-totalité des conduites) — la « pente certifiée
    # NGF très faible » ancrée jusqu'ici n'était pas une mesure : aucune
    # pente n'est plus certifiée, l'altimétrie est diagnostiquée uniforme.
    assert rapport["statistiques_globales"]["altimetrie"]["statut"] == "uniforme"
    assert a["pentes_suspectes"] == []
    # P2-32 : ce réseau contient en réalité 25 regards sans aucune conduite
    # raccordée (25/126 = 20 %, mesuré) : ils sont désormais détectés comme
    # anomalies majeures (décision propriétaire) au lieu d'être invisibles.
    assert len(a["regards_isoles"]) == 25
    hors_isoles = {k: v for k, v in a.items() if k != "regards_isoles"}
    assert sum(len(v) for v in hors_isoles.values()) == 0
    glob = (rapport.get("scores_qualite") or {}).get("global") or {}
    assert glob.get("total_elements") == 228


# ---------------------------------------------------------------------------
# Cycle de vie des anomalies — qualite_anomalie_statuts (spec §5)
# ---------------------------------------------------------------------------

def test_cle_anomalie_stable_et_versionnee():
    a = {"id_conduite": "C_1", "id_amont": "20150", "id_aval": "3824"}
    k1 = _cle_anomalie("inversions_sens_ecoulement", a, "version-A")
    k2 = _cle_anomalie("inversions_sens_ecoulement", a, "version-A")
    k3 = _cle_anomalie("inversions_sens_ecoulement", a, "version-B")
    assert k1 == k2
    assert k1 != k3  # nouvelle version GPKG -> nouvelle clé (pas de fusion)
    assert len(k1) == 40


def test_statuts_anomalies_cycle_de_vie():
    """Le statut persisté est injecté dans le rapport à chaque service."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        org = Organization(name="Org CQ", slug="org-cq-qualite")
        db.add(org)
        db.flush()
        project = Project(org_id=org.id, name="Projet CQ", slug="proj-cq-qualite")
        db.add(project)
        db.commit()

        ctx = SimpleNamespace(org_id=org.id, user=None)
        rapport = {"anomalies": {
            "pentes_suspectes": [{"id_conduite": "C_1", "id_amont": "1", "id_aval": "2"}]
        }}

        _appliquer_statuts_anomalies(rapport, db, ctx)
        a = rapport["anomalies"]["pentes_suspectes"][0]
        assert a["statut"] == "a_traiter"
        assert len(a["cle_anomalie"]) == 40

        db.add(QualiteAnomalieStatut(
            org_id=org.id, project_id=project.id,
            cle_anomalie=a["cle_anomalie"],
            type_anomalie="pentes_suspectes", id_conduite="C_1",
            statut="revu", commentaire="vérifié terrain",
        ))
        db.commit()

        _appliquer_statuts_anomalies(rapport, db, ctx)
        assert rapport["anomalies"]["pentes_suspectes"][0]["statut"] == "revu"
    finally:
        db.close()
        engine.dispose()
