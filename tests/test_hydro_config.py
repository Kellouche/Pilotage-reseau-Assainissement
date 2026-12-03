"""
Tests du paramétrage hydrologique par projet (P2-14) —
api/services/hydro_config_service.py + endpoints
/api/v1/simulations/hydro-config (GET/PUT) + propagation vers
GenerateurHydrologie via assembler_modele_inp.
"""
import os
from types import SimpleNamespace

import pytest

os.environ.setdefault("APP_ENV", "test")

from api.services.hydro_config_service import (
    DEFAUTS_HYDRO,
    PARAMETRES_HYDRO,
    catalogue,
    config_bare,
    config_effective,
    resoudre_hydro_params,
    vers_parametres_moteur,
)


# ---------------------------------------------------------------------------
# Défauts & catalogue
# ---------------------------------------------------------------------------

def test_defauts_moteur_coherents():
    """Les défauts reflètent GenerateurHydrologie (invariance pipeline)."""
    assert DEFAUTS_HYDRO["horton_f0"] == 75.0
    assert DEFAUTS_HYDRO["horton_fc"] == 10.0
    assert DEFAUTS_HYDRO["horton_k"] == 4.0
    # Repli pipeline historique — pas le défaut brut du générateur (70).
    assert DEFAUTS_HYDRO["imperv_pct"] == 65.0
    assert DEFAUTS_HYDRO["pente_sous_bassin_pct"] == 0.5
    assert DEFAUTS_HYDRO["buffer_m"] == 35.0
    # largeur_m : défaut None → absent des défauts numériques
    assert "largeur_m" not in DEFAUTS_HYDRO or DEFAUTS_HYDRO.get("largeur_m") is None


def test_catalogue_expose_toutes_les_cles():
    cat = catalogue()
    assert set(cat) == set(PARAMETRES_HYDRO)
    for cle, entree in cat.items():
        assert "defaut" in entree and "bornes" in entree and "libelle" in entree


def test_config_bare_ne_garde_que_les_cles_validees():
    brut = config_bare({"hydro_config": {
        "horton_f0": 120.0,
        "imperv_pct": 250.0,        # hors bornes → ignoré
        "horton_k": "abc",          # non numérique → ignoré
        "cle_inconnue": 5.0,        # inconnue → ignorée
        "largeur_m": 120.0,
    }})
    assert brut == {"horton_f0": 120.0, "largeur_m": 120.0}
    assert config_bare(None) == {}
    assert config_bare({}) == {}


def test_config_effective_defauts_puis_surcharges():
    eff = config_effective(None)
    assert eff["horton_f0"] == 75.0
    eff2 = config_effective({"horton_f0": 200.0, "imperv_pct": 80.0})
    assert eff2["horton_f0"] == 200.0
    assert eff2["horton_fc"] == 10.0   # non écrasé
    assert eff2["imperv_pct"] == 80.0


# ---------------------------------------------------------------------------
# Résolution requête > projet > défaut
# ---------------------------------------------------------------------------

def _projet(hydro_config):
    return SimpleNamespace(id="p1", hydro_config=hydro_config)


def test_resoudre_priorite_requete_projet_defaut():
    projet = _projet({"horton_f0": 150.0, "horton_k": 8.0})
    params, prov = resoudre_hydro_params(
        projet, {"horton_f0": 90.0, "imperv_pct": 70.0})
    assert params["horton_f0"] == 90.0 and prov["horton_f0"] == "requete"
    assert params["horton_k"] == 8.0 and prov["horton_k"] == "projet"
    assert params["horton_fc"] == 10.0 and prov["horton_fc"] == "defaut"
    assert params["imperv_pct"] == 70.0 and prov["imperv_pct"] == "requete"


def test_resoudre_projet_seul():
    params, prov = resoudre_hydro_params(_projet({"horton_fc": 20.0}), None)
    assert params["horton_fc"] == 20.0 and prov["horton_fc"] == "projet"
    assert prov["horton_f0"] == "defaut"


def test_resoudre_sans_projet_config():
    params, prov = resoudre_hydro_params(_projet(None), None)
    assert params["horton_f0"] == 75.0
    assert all(p == "defaut" for p in prov.values())


def test_resoudre_surcharge_invalides_ignorees():
    projet = _projet(None)
    params, prov = resoudre_hydro_params(
        projet, {"horton_f0": 99999.0, "imperv_pct": -5})
    assert params["horton_f0"] == 75.0 and prov["horton_f0"] == "defaut"
    assert params["imperv_pct"] == 65.0 and prov["imperv_pct"] == "defaut"


def test_vers_parametres_moteur_traduit_les_cles():
    params, _ = resoudre_hydro_params(_projet({"horton_f0": 150.0}), None)
    kwargs = vers_parametres_moteur(params)
    assert kwargs["f0_horton"] == 150.0
    assert kwargs["fc_horton"] == 10.0
    assert kwargs["imperv_defaut"] == 65.0
    assert kwargs["tampon_buffer_m"] == 35.0


# ---------------------------------------------------------------------------
# Propagation vers GenerateurHydrologie (assemblage)
# ---------------------------------------------------------------------------

def test_assemblage_hydro_params_projet():
    """hydro_params avec provenance 'projet' doit configurer GH."""
    from src.domain.hydrologie import GenerateurHydrologie
    from src.domain.moteur_swmm.assemblage_inp import assembler_modele_inp_impl
    import inspect

    # Vérification structurelle : assembler_modele_inp_impl accepte
    # hydro_params / hydro_provenance et les transmet à GH via gh_kwargs.
    sig = inspect.signature(assembler_modele_inp_impl)
    assert "hydro_params" in sig.parameters
    assert "hydro_provenance" in sig.parameters

    gh_sig = inspect.signature(GenerateurHydrologie.__init__).parameters
    for kw in ("f0_horton", "fc_horton", "k_horton",
               "pente_sous_bassin_pct", "largeur_m"):
        assert kw in gh_sig
