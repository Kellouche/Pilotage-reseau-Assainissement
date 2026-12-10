"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-02
Date de modification : 2026-12-10
Objet : Paramétrage hydrologique par projet (P2-14) — Horton (f0, fc, k),
        taux d'imperméabilisation, pente et largeur des sous-bassins,
        buffer. Persisté sur projects.hydro_config ; les défauts du moteur
        restent tagués « par défaut — à valider » dans l'interface, le
        rapport PDF et la provenance de chaque simulation.
================================================================================
"""

import inspect
from typing import Any, Dict, Optional, Tuple

from src.domain.hydrologie import GenerateurHydrologie

# Clés exposées au paramétrage projet — mapping cle API -> paramètre moteur.
PARAMETRES_HYDRO: Dict[str, str] = {
    "horton_f0": "f0_horton",
    "horton_fc": "fc_horton",
    "horton_k": "k_horton",
    "imperv_pct": "imperv_defaut",
    "pente_sous_bassin_pct": "pente_sous_bassin_pct",
    "largeur_m": "largeur_m",
    "buffer_m": "tampon_buffer_m",
}

_BORNES = {
    "horton_f0": (0.0, 500.0),
    "horton_fc": (0.0, 100.0),
    "horton_k": (0.0, 50.0),
    "imperv_pct": (0.0, 100.0),
    "pente_sous_bassin_pct": (0.0, 20.0),
    "largeur_m": (1.0, 5000.0),
    "buffer_m": (0.0, 500.0),
}


def _defauts_moteur() -> Dict[str, float]:
    """Valeurs par défaut lues dans la signature de GenerateurHydrologie."""
    params = inspect.signature(GenerateurHydrologie.__init__).parameters
    return {
        cle_api: float(params[nom].default)
        for cle_api, nom in PARAMETRES_HYDRO.items()
        if nom in params and params[nom].default is not inspect.Parameter.empty
        and params[nom].default is not None
    }


DEFAUTS_HYDRO: Dict[str, float] = _defauts_moteur()
# Invariance : le pipeline d'assemblage utilise 65 % comme repli
# d'imperméabilisation (et non le défaut brut du générateur, 70 %).
# Le catalogue « par défaut — à valider » doit refléter la valeur
# réellement appliquée quand rien n'est configuré.
DEFAUTS_HYDRO["imperv_pct"] = 65.0


def catalogue() -> Dict[str, Any]:
    """Catalogue exposé à l'interface : défaut, bornes, libellé."""
    libelles = {
        "horton_f0": "Horton — capacité d'infiltration initiale f0 (mm/h)",
        "horton_fc": "Horton — infiltration finale fc (mm/h)",
        "horton_k": "Horton — constante de décroissance k (1/h)",
        "imperv_pct": "Taux d'imperméabilisation par défaut (%)",
        "pente_sous_bassin_pct": "Pente des sous-bassins — repli (%)",
        "largeur_m": "Largeur des sous-bassins SWMM (m, vide = √surface)",
        "buffer_m": "Buffer de délimitation des sous-bassins (m)",
    }
    return {
        cle: {
            "defaut": DEFAUTS_HYDRO.get(cle),
            "bornes": list(_BORNES.get(cle, (None, None))),
            "libelle": libelles.get(cle, cle),
        }
        for cle in PARAMETRES_HYDRO
    }


def config_bare(payload: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Ne conserve que les clés connues, numériques et dans les bornes."""
    brut = (payload or {}).get("hydro_config", payload) or {}
    out: Dict[str, Any] = {}
    for cle, (lo, hi) in _BORNES.items():
        if cle not in brut or brut[cle] is None:
            continue
        try:
            v = float(brut[cle])
        except (TypeError, ValueError):
            continue
        if lo <= v <= hi:
            out[cle] = v
    return out


def config_effective(brut: Optional[Dict[str, Any]]) -> Dict[str, float]:
    """Défauts moteur + surcharges projet (valeurs numériques seulement)."""
    eff = dict(DEFAUTS_HYDRO)
    for cle, v in (brut or {}).items():
        if cle in PARAMETRES_HYDRO:
            try:
                eff[cle] = float(v)
            except (TypeError, ValueError):
                continue
    return eff


def resoudre_hydro_params(
    projet: Any,
    surcharge_requete: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, float], Dict[str, str]]:
    """
    Résout les paramètres hydrologiques effectifs d'une simulation.

    Priorité : surcharge de la requête > config projet > défauts moteur.
    Retourne (params_effectifs, provenance_par_cle) où la provenance vaut
    « requete » | « projet » | « defaut » — tracée dans meta de la
    simulation et le rapport PDF (« par défaut — à valider »).
    """
    brut = getattr(projet, "hydro_config", None) or {}
    surcharge = config_bare({"hydro_config": surcharge_requete or {}})
    # Clés issues d'un import .inp dont la valeur est restée identique —
    # provenance dédiée « inp_import » (tag « importé — à valider »).
    source_inp = brut.get("source_inp") or {}
    hydro_importes = source_inp.get("hydro") or {}
    params: Dict[str, float] = {}
    provenance: Dict[str, str] = {}
    for cle in PARAMETRES_HYDRO:
        if cle in surcharge:
            params[cle] = surcharge[cle]
            provenance[cle] = "requete"
        elif cle in brut:
            try:
                params[cle] = float(brut[cle])
            except (TypeError, ValueError):
                params[cle] = DEFAUTS_HYDRO.get(cle, 0.0)
                provenance[cle] = "defaut"
            else:
                try:
                    valeur_brute = hydro_importes.get(cle)
                    if valeur_brute is None:
                        raise TypeError("valeur importée absente")
                    valeur_importee = float(valeur_brute)
                    identique_import = abs(params[cle] - valeur_importee) < 1e-9
                except (TypeError, ValueError):
                    identique_import = False
                provenance[cle] = "inp_import" if identique_import else "projet"
        else:
            params[cle] = DEFAUTS_HYDRO.get(cle, 0.0)
            provenance[cle] = "defaut"
    return params, provenance


def vers_parametres_moteur(
    params: Dict[str, float],
) -> Dict[str, Any]:
    """Traduit les clés API en kwargs de GenerateurHydrologie."""
    return {
        PARAMETRES_HYDRO[cle]: params[cle]
        for cle in PARAMETRES_HYDRO
        if cle in params and params[cle] is not None
    }


def fusionner_params_inp(
    projet: Any,
    parametres_inp: Optional[Dict[str, Any]],
) -> bool:
    """
    Injecte les paramètres hydro issus d'un fichier .inp dans
    projects.hydro_config, avec traçabilité « importé — à valider ».

    Règles :
    - Les clés hydro (horton_*) importées ne remplacent PAS une surcharge
      saisie par l'utilisateur : une clé est considérée « utilisateur »
      si elle est présente dans hydro_config sans figurer dans le
      source_inp.hydro précédent (ré-import .inp) ;
    - `source_inp` conserve les métadonnées complètes (unités, méthode,
      valeurs par sous-bassin) pour la provenance et la phase 2 ;
    - Les clés inconnues de hydro_config (source_inp inclus) sont
      ignorées par config_bare/config_effective — aucun impact calcul.

    Retourne True si hydro_config a été modifié.
    """
    if not parametres_inp:
        return False

    hc = dict(getattr(projet, "hydro_config", None) or {})
    source_prec = hc.get("source_inp") or {}
    hydro_importes_prec = source_prec.get("hydro") or {}
    hydro_nouveaux = parametres_inp.get("hydro") or {}

    for cle, val in hydro_nouveaux.items():
        if cle in hc:
            # La clé n'est ré-importable que si sa valeur est restée
            # identique à l'import précédent — sinon c'est une surcharge
            # utilisateur qu'on ne doit pas écraser.
            prec = hydro_importes_prec.get(cle)
            try:
                encore_import = (
                    prec is not None
                    and abs(float(hc[cle]) - float(prec)) < 1e-9
                )
            except (TypeError, ValueError):
                encore_import = False
            if not encore_import:
                continue
        hc[cle] = val

    # Métadonnées complètes pour la provenance (hors clés hydro fusionnées)
    hc["source_inp"] = {
        k: v for k, v in parametres_inp.items() if k != "hydro"
    }
    # Valeurs importées par clé — permet à l'UI de distinguer
    # « importé inchangé » de « modifié depuis l'import ».
    hc["source_inp"]["hydro"] = hydro_nouveaux

    projet.hydro_config = hc
    return True
