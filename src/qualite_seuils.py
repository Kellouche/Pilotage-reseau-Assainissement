"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-29
Date de modification : 2026-12-11
Objet : Seuils et grille de poids de l'audit qualité réseau — valeurs par
        défaut (justifiées) et fusion avec la configuration par projet.

        Le moteur `analyse_qualite_gpkg` consomme `config_qualite_effective()` ;
        l'API persiste les surcharges sur `projects.qualite_config` (JSON).

        Choix par défaut (revue experte 29/11/2026) :
        - poids sévérité 4/3/1/0 : le score de dimension est normalisé par le
          poids max (pénalité = poids/POIDS_MAX), donc l'échelle absolue est
          sans effet sur les scores — seul le ratio compte. 4:3:1:0 garantit
          critique > majeure > mineure avec un écart significatif, et
          informatif = 0 exclut le bruit de complétude. Un poids critique
          à 10 ne changerait ni les scores ni l'ordre des criticités
          (normalisation), seulement la lecture brute des sommes.
        - verdict conforme >= 95 / surveillance >= 80 : seuils usuels
          d'audit qualité pré-modèle ; le verrou « critique ou
          déconnexions spatiales » interdit de toute façon « conforme ».
        - seuils détecteurs : repris de la spec docs/05_CONTROLE_QUALITE_V2.md
          (snap adaptatif auto-découvert, déconnexion max(50 m, 2xL),
          écart de pose 3 m, pente très faible 0,1 % vs autocurage 0,2 %,
          sinuosité L/corde 3,0, Δz NGF/terrain 0,05 m).
================================================================================
"""

from typing import Any, Dict

# ---------------------------------------------------------------------------
# Catalogue des seuils détecteurs — valeur par défaut + justification.
# ---------------------------------------------------------------------------

SEUILS_QUALITE_DEFAUT: Dict[str, float] = {
    # Verdict du cockpit (synthèse) — % du pire score déterministe.
    "verdict_conforme_min": 95.0,
    "verdict_surveillance_min": 80.0,
    # Regards isolés (P2-32) : % maximal du nombre de regards toléré sans
    # basculer le verdict en « action requise » ; au-delà, le verdict est
    # plafonné (a_surveiller dès le premier regard isolé).
    "verdict_regards_isoles_max_pct": 5.0,
    # Déconnexion spatiale : distance max entre l'extrémité résolue par ID
    # et le tronçon avant de déclarer l'identifiant suspect.
    "deconnexion_seuil_m": 50.0,
    "deconnexion_facteur_longueur": 2.0,
    # Discontinuité de pose : écart max de profondeur PROF_FE entre les
    # deux extrémités d'un tronçon (rupture de continuité du relevé).
    "ecart_pose_max_m": 3.0,
    # Pente NGF très faible (mineure) — sous le seuil d'autocurage usuel
    # des collecteurs unitaires (~0,2 % ; cf. pente_autocurage_pct, repère
    # documentaire non consommé par le moteur).
    "pente_faible_pct": 0.1,
    "pente_autocurage_pct": 0.2,
    # Sinuosité L/corde au-delà de laquelle la géométrie est suspecte.
    "sinuosite_max": 3.0,
    # Δz minimum pour qualifier une contre-pente NGF certifiée ou un
    # radier estimé terrain montant (bruit d'arrondi en dessous).
    "delta_z_contrepente_m": 0.05,
    "dz_terrain_radier_m": 0.05,
    # Longueur minimale d'une géométrie exploitable.
    "longueur_min_m": 0.1,
}

# ---------------------------------------------------------------------------
# Grille de poids par sévérité — normalisée par le moteur (POIDS_MAX),
# pilote la criticité tronçon et le classement des actions prioritaires.
# ---------------------------------------------------------------------------

POIDS_SEVERITE_DEFAUT: Dict[str, int] = {
    "critique": 4,
    "majeure": 3,
    "mineure": 1,
    "informatif": 0,
}

SEVERITES_CONNUES = tuple(POIDS_SEVERITE_DEFAUT.keys())


def fusionner_config(seuils_brut: Any = None,
                     poids_brut: Any = None) -> Dict[str, Any]:
    """
    Fusionne les surcharges (issues de `projects.qualite_config`) sur les
    défauts. Ne lève jamais : les valeurs invalides sont ignorées.
    Retourne la config effective consommée par le moteur et l'API :
        {"seuils": {...}, "poids_severite": {...}, "source": ...}
    """
    seuils = dict(SEUILS_QUALITE_DEFAUT)
    if isinstance(seuils_brut, dict):
        for k, v in seuils_brut.items():
            if k in seuils:
                try:
                    seuils[k] = float(v)
                except (TypeError, ValueError):
                    continue
    poids = dict(POIDS_SEVERITE_DEFAUT)
    if isinstance(poids_brut, dict):
        for k, v in poids_brut.items():
            if k in poids:
                try:
                    poids[k] = int(v)
                except (TypeError, ValueError):
                    continue
    personnalise = bool(
        (isinstance(seuils_brut, dict) and seuils_brut)
        or (isinstance(poids_brut, dict) and poids_brut))
    return {
        "seuils": seuils,
        "poids_severite": poids,
        "source": "personnalisee" if personnalise else "defauts",
    }


def config_effective(qualite_config: Any) -> Dict[str, Any]:
    """
    Point d'entrée : `projects.qualite_config` (JSON nullable) ->
    config effective complète. Accepte aussi un dict déjà éclaté
    {"seuils": {...}, "poids_severite": {...}}.
    """
    raw = qualite_config if isinstance(qualite_config, dict) else {}
    return fusionner_config(raw.get("seuils"), raw.get("poids_severite"))


def config_bare(payload: Any) -> Dict[str, Any]:
    """
    Normalise la config BRUTE à persister : ne garde que les clés
    connues pour éviter d'enregistrer des champs parasites.
    """
    raw = payload if isinstance(payload, dict) else {}
    out: Dict[str, Any] = {}
    seuils = {}
    for k, v in (raw.get("seuils") or {}).items():
        if k in SEUILS_QUALITE_DEFAUT:
            try:
                seuils[k] = float(v)
            except (TypeError, ValueError):
                continue
    if seuils:
        out["seuils"] = seuils
    poids = {}
    for k, v in (raw.get("poids_severite") or {}).items():
        if k in POIDS_SEVERITE_DEFAUT:
            try:
                poids[k] = int(v)
            except (TypeError, ValueError):
                continue
    if poids:
        out["poids_severite"] = poids
    return out


def catalogue() -> Dict[str, Any]:
    """Métadonnées exposées à l'API pour documenter les seuils."""
    return {
        "seuils": SEUILS_QUALITE_DEFAUT,
        "poids_severite": POIDS_SEVERITE_DEFAUT,
        "severites": list(SEVERITES_CONNUES),
    }
