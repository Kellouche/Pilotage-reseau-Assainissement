"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-07
Objet : Référentiel pluviométrique (Montana, courbes IDF et pluies de projet)
================================================================================
"""

import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

_CHEMIN_REFERENTIEL_DEFAUT = Path(__file__).resolve().parent.parent.parent / "data" / "referentiel_pluviometrie_algerie.json"
_CACHE_REFERENTIEL: Optional[Dict[str, Any]] = None


def charger_referentiel(chemin_json: Optional[Path] = None) -> Dict[str, Any]:
    """Charge en cache mémoire le référentiel pluviométrique JSON local."""
    global _CACHE_REFERENTIEL
    if _CACHE_REFERENTIEL is not None and chemin_json is None:
        return _CACHE_REFERENTIEL

    path = chemin_json or _CHEMIN_REFERENTIEL_DEFAUT
    if not path.exists():
        logger.error("Fichier de référentiel pluviométrique introuvable : %s", path)
        return {"metadata": {}, "wilayas": {}}

    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
            if chemin_json is None:
                _CACHE_REFERENTIEL = data
            return data
    except Exception as e:
        logger.exception("Erreur lors de la lecture du référentiel pluviométrique : %s", e)
        return {"metadata": {}, "wilayas": {}}


def lister_wilayas() -> List[Dict[str, Any]]:
    """Retourne la liste des wilayas documentées dans le référentiel."""
    ref = charger_referentiel()
    wilayas = []
    for key, val in ref.get("wilayas", {}).items():
        wilayas.append({
            "key": key,
            "nom": val.get("nom", key),
            "code_wilaya": val.get("code_wilaya", ""),
            "bassin": val.get("bassin_hydrographique_national", ""),
            "pluvio_moyenne_an": val.get("pluviometrie_moyenne_annuelle_mm", 0.0),
            "nb_stations": len(val.get("stations", [])),
            "statut_validation": statut,
        })
    return wilayas


def obtenir_wilaya(nom_ou_code: str) -> Optional[Dict[str, Any]]:
    """Recherche une wilaya par sa clé, son nom ou son code officiel."""
    ref = charger_referentiel()
    q = nom_ou_code.strip().lower()
    for key, val in ref.get("wilayas", {}).items():
        if key.lower() == q or val.get("code_wilaya", "").lower() == q or q in val.get("nom", "").lower():
            return val
    return None


def lister_stations(wilaya_key: Optional[str] = None) -> List[Dict[str, Any]]:
    """Retourne toutes les stations ou celles d'une wilaya donnée."""
    ref = charger_referentiel()
    statut = ref.get("metadata", {}).get(
        "statut_validation", "provisoire_non_verifie"
    )
    stations = []
    for w_key, w_val in ref.get("wilayas", {}).items():
        if wilaya_key and w_key.lower() != wilaya_key.lower():
            continue
        for st in w_val.get("stations", []):
            st_copy = dict(st)
            st_copy["wilaya_key"] = w_key
            st_copy["wilaya_nom"] = w_val.get("nom", w_key)
            st_copy["statut_validation"] = ref.get("metadata", {}).get(
                "statut_validation", "provisoire_non_verifie"
            )
            stations.append(st_copy)
    return stations


def obtenir_station(station_id: str) -> Optional[Dict[str, Any]]:
    """Recherche une station par son identifiant unique ou son code ANRH."""
    stations = lister_stations()
    s_clean = station_id.strip().lower()
    for st in stations:
        if st.get("id", "").lower() == s_clean or st.get("code_anrh", "").lower() == s_clean:
            return st
    return None


def calculer_intensite_montana(
    station_id: str,
    duree_minutes: float,
    periode_retour: str = "T_10ans"
) -> float:
    """
    Calcule l'intensité de précipitation I(t) en mm/h selon la formule de Montana :
    I(mm/h) = 60 * a * t^(-b) pour t en minutes.
    """
    st = obtenir_station(station_id)
    if not st:
        raise ValueError(f"Station pluviométrique inconnue : {station_id}")

    cfg = st.get("coefficients_montana_uhbc_anrh", {}).get("parametres", {})
    if periode_retour not in cfg:
        raise ValueError(
            f"Période de retour {periode_retour} indisponible pour la station {station_id}"
        )

    params = cfg[periode_retour]
    if params.get("a") is None or params.get("b") is None:
        raise ValueError(
            f"Coefficients de Montana incomplets pour {periode_retour} à la station {station_id}"
        )
    a = float(params["a"])
    b = float(params["b"])

    # I en mm/min = a * t^(-b), converti en mm/h par multiplication par 60
    i_mmh = 60.0 * a * (max(duree_minutes, 1.0) ** (-b))
    return round(i_mmh, 2)


def _minutes_hhmm(temps: str) -> float:
    """Convertit un horodatage 'HH:MM' (ou 'HH:MM:SS') en minutes."""
    parts = str(temps).split(":")
    minutes = float(parts[0]) * 60.0 + float(parts[1])
    if len(parts) > 2:
        minutes += float(parts[2]) / 60.0
    return minutes


def _integrale_hyetogramme_mm(hyeto: List[Tuple[str, float]]) -> float:
    """Intégrale trapézoïdale de l'hyétogramme (mm) sur ses pas de temps."""
    total = 0.0
    for i in range(1, len(hyeto)):
        dt_h = (_minutes_hhmm(hyeto[i][0]) - _minutes_hhmm(hyeto[i - 1][0])) / 60.0
        if dt_h > 0:
            total += (hyeto[i - 1][1] + hyeto[i][1]) / 2.0 * dt_h
    return total


def _normaliser_hyetogramme(
    hyeto: List[Tuple[str, float]],
    cible_mm: float,
    pic_cible_mmh: Optional[float] = None,
) -> List[Tuple[str, float]]:
    """
    Recale l'aire de l'hyétogramme sur ``cible_mm``. Si une pointe cible est
    fournie, elle reste fixe et seules les autres ordonnées sont recalées.
    """
    if pic_cible_mmh is not None:
        if cible_mm <= 0 or pic_cible_mmh <= 0 or not hyeto:
            raise ValueError("Le cumul et la pointe cible doivent être positifs.")
        index_pic = max(range(len(hyeto)), key=lambda index: hyeto[index][1])
        profil_pic = [
            (temps, float(pic_cible_mmh) if index == index_pic else 0.0)
            for index, (temps, _) in enumerate(hyeto)
        ]
        profil_restant = [
            (temps, 0.0 if index == index_pic else valeur)
            for index, (temps, valeur) in enumerate(hyeto)
        ]
        aire_pic = _integrale_hyetogramme_mm(profil_pic)
        aire_restante = _integrale_hyetogramme_mm(profil_restant)
        if aire_restante <= 0 or cible_mm < aire_pic:
            raise ValueError(
                "Le cumul cible est incompatible avec la pointe et le pas de temps."
            )
        facteur = (float(cible_mm) - aire_pic) / aire_restante
        return [
            (
                temps,
                round(
                    float(pic_cible_mmh) if index == index_pic else valeur * facteur,
                    2,
                ),
            )
            for index, (temps, valeur) in enumerate(hyeto)
        ]

    if cible_mm <= 0:
        return hyeto
    aire = _integrale_hyetogramme_mm(hyeto)
    if aire <= 0:
        return hyeto
    k = float(cible_mm) / aire
    return [(t, round(v * k, 2)) for t, v in hyeto]


def generer_hyetogramme_chicago(
    station_id: str,
    periode_retour: str = "T_10ans",
    duree_heures: float = 4.0,
    pas_minutes: int = 15,
    r: float = 0.40
) -> List[Tuple[str, float]]:
    """
    Génère un profil synthétique de type Chicago centré.
    La décroissance synthétique utilise l'exposant Montana ``b``; la pointe
    i_max_15min_mmh et le cumul p_cumul_4h_mm restent ceux du référentiel.
    r : coefficient d'asymétrie du pic (généralement 0.35 à 0.45 pour les averses orageuses en Algérie).
    """
    st = obtenir_station(station_id)
    if not st:
        raise ValueError(f"Station pluviométrique inconnue : {station_id}")

    cfg = st.get("coefficients_montana_uhbc_anrh", {}).get("parametres", {})
    params = cfg.get(periode_retour)
    if not params:
        raise ValueError(
            f"Période de retour {periode_retour} indisponible pour la station {station_id}"
        )
    required = ("a", "b", "i_max_15min_mmh", "p_cumul_4h_mm")
    if any(params.get(key) is None for key in required):
        raise ValueError(
            f"Paramètres incomplets pour {periode_retour} à la station {station_id}"
        )
    b = float(params["b"])
    p_cible_mm = float(params["p_cumul_4h_mm"])
    i_max_cible = float(params["i_max_15min_mmh"])

    # Si la station possède déjà un profil explicite pré-calé pour T=10ans
    if periode_retour == "T_10ans" and st and "hyetogrammes_chicago" in st:
        pre_profil = st["hyetogrammes_chicago"].get("profil_10ans")
        if pre_profil:
            hyeto = [(item["temps"], float(item["intensite_mmh"])) for item in pre_profil]
            return _normaliser_hyetogramme(hyeto, p_cible_mm, i_max_cible)

    steps_count = int((duree_heures * 60) / pas_minutes)
    tp_min = duree_heures * 60.0 * r  # Temps d'occurrence du pic (ex: 96 min pour 4h à r=0.4)

    hyeto: List[Tuple[str, float]] = []
    for step in range(steps_count + 1):
        t_curr = step * pas_minutes
        h_str = f"{t_curr // 60:02d}:{t_curr % 60:02d}"

        dt = abs(t_curr - tp_min)
        if dt < (pas_minutes / 2.0):
            val = i_max_cible
        else:
            # Profil décroissant puissance Montana
            ratio = (15.0 / (dt + 15.0)) ** b
            val = round(i_max_cible * ratio, 2)

        hyeto.append((h_str, val))

    return _normaliser_hyetogramme(hyeto, p_cible_mm, i_max_cible)


def generer_scenarios_swmm_pour_station(station_id: str) -> Dict[str, Any]:
    """
    Génère le dictionnaire de scénarios SWMM 5.2 prêt à être injecté
    dans MoteurSWMM.SCENARIOS_PLUIE à partir de la station choisie.
    """
    st = obtenir_station(station_id)
    if not st:
        raise ValueError(f"Station pluviométrique inconnue : {station_id}")

    st_nom = st.get("nom", "Station non nommée")
    code_anrh = st.get("code_anrh", "")
    cfg_montana = st.get("coefficients_montana_uhbc_anrh", {}).get("parametres", {})
    pluies_p24 = st.get("pluie_journaliere_gumbel_mm", {})

    scenarios = {}
    periodes = (
        ("pluie_centennale", "T_100ans", "Pluie centennale", "100 ans"),
        ("pluie_cinquantennale", "T_50ans", "Pluie cinquantennale", "50 ans"),
        ("pluie_decennale", "T_10ans", "Pluie décennale", "10 ans"),
        ("pluie_biennale", "T_2ans", "Pluie biennale", "2 ans"),
    )
    statut_validation = "provisoire_non_verifie"
    source_non_verifiee = (
        "Référentiel local du projet; source primaire et validation indépendante "
        "non documentées."
    )
    for scenario_key, periode, libelle, periode_libelle in periodes:
        params = cfg_montana.get(periode)
        p24 = pluies_p24.get(periode)
        champs_requis = ("a", "b", "i_max_15min_mmh", "p_cumul_4h_mm")
        if (
            not params
            or p24 is None
            or any(params.get(champ) is None for champ in champs_requis)
        ):
            continue

        ts = generer_hyetogramme_chicago(
            station_id, periode, duree_heures=4.0, pas_minutes=15
        )
        pic = round(max(v for _, v in ts), 2)
        a = float(params["a"])
        b = float(params["b"])
        i_max_idf = float(params["i_max_15min_mmh"])
        p4h = float(params["p_cumul_4h_mm"])
        p24 = float(p24)
        scenarios[scenario_key] = {
            "nom": f"{st_nom} — {libelle} (T = {periode_libelle})",
            "station": f"{st_nom} (code déclaré {code_anrh})",
            "station_id": station_id,
            "periode_retour": f"T = {periode_libelle}",
            "intensite_max_defaut": pic,
            "duree_heures": 4.0,
            "formule_montana": f"I(t) = {a} · t^(-{b})",
            "coefficients_montana": {"a": a, "b": b},
            "hauteur_p24_mm": p24,
            "hauteur_totale_mm": p4h,
            "source": source_non_verifiee,
            "statut_validation": statut_validation,
            "description": (
                f"Données provisoires non confirmées pour {st_nom} "
                f"(T = {periode_libelle}; P24 déclaré = {p24} mm; "
                f"Imax IDF-15 min déclaré = {i_max_idf} mm/h; "
                f"pointe du profil = {pic} mm/h; cumul 4 h déclaré = {p4h} mm)."
            ),
            "timeseries": ts,
        }

    # Averse illustrative : aucune période de retour ni station n'est attribuée.
    ts_orage = _normaliser_hyetogramme([
        ("00:00", 0.0),
        ("00:10", 12.0),
        ("00:20", 38.0),
        ("00:30", 92.5),
        ("00:40", 55.0),
        ("00:50", 18.0),
        ("01:00", 4.0),
        ("02:00", 0.0)
    ], 45.0)
    pic20 = round(max(v for _, v in ts_orage), 2)
    scenarios["pluie_orage_2h"] = {
        "nom": f"Averse synthétique illustrative (2 h — Imax = {pic20} mm/h)",
        "station": "Profil synthétique interne non stationnel",
        "station_id": None,
        "periode_retour": "Non établie",
        "intensite_max_defaut": pic20,
        "duree_heures": 2.0,
        "formule_montana": "Profil synthétique interne non calibré",
        "coefficients_montana": {},
        "hauteur_p24_mm": None,
        "hauteur_totale_mm": 45.0,
        "source": "Profil synthétique interne; non calibré sur une station ni sur une fréquence.",
        "statut_validation": "illustratif_non_calibre",
        "description": (
            f"Scénario illustratif sans période de retour vérifiée "
            f"(pic synthétique = {pic20} mm/h, cumul = 45 mm)."
        ),
        "timeseries": ts_orage
    }

    # Scénario 6 : Temps Sec Pur
    scenarios["temps_sec_pur"] = {
        "nom": "Temps Sec Pur (Étiage / Eaux Usées sans pluie)",
        "station": "Régime d'Étiage Sans Précipitation",
        "station_id": "temps_sec",
        "periode_retour": "Régime Permanent DWF",
        "intensite_max_defaut": 0.0,
        "duree_heures": 24.0,
        "formule_montana": "I = 0 mm/h",
        "coefficients_montana": {"a": 0.0, "b": 0.0},
        "hauteur_p24_mm": 0.0,
        "hauteur_totale_mm": 0.0,
        "source": "Réseau d'assainissement par temps sec",
        "statut_validation": "sans_objet",
        "description": "Simulation d'étiage et de transit des eaux usées domestiques sans précipitation.",
        "timeseries": [("00:00", 0.0), ("24:00", 0.0)]
    }

    if "pluie_decennale" in scenarios:
        scenario_10 = scenarios["pluie_decennale"]
        scenarios["personnalise"] = {
            "nom": "Saisie manuelle (profil décennal provisoire)",
            "station": f"{st_nom} (code déclaré {code_anrh})",
            "station_id": station_id,
            "periode_retour": "Saisie manuelle",
            "intensite_max_defaut": scenario_10["intensite_max_defaut"],
            "duree_heures": 4.0,
            "formule_montana": (
                "Profil de type Chicago proportionnel à la pointe saisie"
            ),
            "coefficients_montana": scenario_10["coefficients_montana"],
            "hauteur_p24_mm": scenario_10["hauteur_p24_mm"],
            "hauteur_totale_mm": scenario_10["hauteur_totale_mm"],
            "source": source_non_verifiee,
            "statut_validation": statut_validation,
            "description": (
                "Profil de base décennal provisoire; intensité de pointe modifiable "
                "par l'utilisateur."
            ),
            "timeseries": scenario_10["timeseries"],
        }

    for _s_key, s_data in scenarios.items():
        s_data["code_anrh"] = code_anrh
        s_data["wilaya"] = st.get("wilaya_nom", "Wilaya de Chlef")

    return scenarios

