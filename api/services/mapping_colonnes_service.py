"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-07
Date de modification : 2026-12-16
Objet : Service de mapping sémantique des colonnes GPKG (P-map).
        Propose la signification des champs détectés (src/domain/
        colonnes_semantiques.py), persiste le choix utilisateur dans les
        conventions du réseau (table conventions_reseau, clé = SHA-256
        du contenu GPKG) et expose la résolution pour les consommateurs.
================================================================================
"""
import logging
from pathlib import Path
from typing import Any, Dict, Optional

import pyogrio
from sqlalchemy.orm import Session
from src.domain.colonnes_semantiques import (
    proposer_mapping_couche,
    themes_pour_couche,
)

from api.core.security import TenantContext

logger = logging.getLogger(__name__)

CLE_CONVENTIONS = "colonnes"  # clé dans le payload conventions_reseau


# ---------------------------------------------------------------------------
# Lecture du schéma GPKG (léger : pyogrio.read_info, pas de lecture complète)
# ---------------------------------------------------------------------------

def _info_couche(gpkg_path: Path, nom: str) -> Dict[str, Any]:
    try:
        info = pyogrio.read_info(str(gpkg_path), layer=nom)
    except Exception as e:
        logger.info("[mapping] read_info impossible sur %s : %s", nom, e)
        return {"colonnes": [], "types": {}, "geom": None}
    fields = info.get("fields")
    colonnes = list(fields) if fields is not None else []
    dtypes = info.get("dtypes")
    # pyogrio : dtypes est un array parallèle à fields (pas un dict).
    types = {}
    if dtypes is not None:
        try:
            types = {str(f): str(t) for f, t in zip(colonnes, list(dtypes), strict=False)}
        except Exception:
            types = {}
    return {"colonnes": colonnes, "types": types,
            "geom": info.get("geometry_type")}


def schema_gpkg(gpkg_path: Any) -> Dict[str, Any]:
    """Retourne {couches:[{nom, geom, colonnes, types}], crs} du GPKG."""
    p = Path(gpkg_path)
    couches = []
    crs = None
    try:
        for nom, _geom in pyogrio.list_layers(str(p)):
            if str(nom).lower().startswith(("log_", "gpkg_", "rtree")):
                continue
            info = _info_couche(p, nom)
            if not info["colonnes"]:
                continue
            if crs is None and info.get("crs"):
                crs = info["crs"]
            couches.append({"nom": nom, "geom": info["geom"],
                            "colonnes": info["colonnes"],
                            "types": info["types"]})
        if crs is None:
            try:
                import geopandas as gpd
                crs = str(gpd.read_file(str(p), rows=1).crs)
            except Exception:
                crs = None
    except Exception as e:
        logger.warning("[mapping] Schéma GPKG illisible (%s) : %s", p, e)
    return {"gpkg": p.name, "crs": crs, "couches": couches}


# ---------------------------------------------------------------------------
# Persistance — dans le payload conventions_reseau (clé "colonnes")
# ---------------------------------------------------------------------------

def _payload_conventions(gpkg_path: Any) -> tuple:
    """(clé contenu, conventions actuelles) sans déclencher la découverte
    géométrique — lecture DB partagée puis cache fichier, sinon minimal."""
    from src.domain.topologie.decouverte_conventions import (
        _cle_contenu,
        _conventions_db_lire,
        charger_conventions,
        conventions_par_defaut,
    )
    cle = _cle_contenu(gpkg_path)
    conv = (_conventions_db_lire(cle)
            or charger_conventions(gpkg_path)
            or conventions_par_defaut())
    return cle, conv


def charger_mapping_colonnes(gpkg_path: Any) -> Dict[str, Any]:
    """Mapping persisté : {couches:{nom:{theme:col}}, meta:{projection,unite}}."""
    try:
        _cle, conv = _payload_conventions(gpkg_path)
        return dict((conv or {}).get(CLE_CONVENTIONS) or {})
    except Exception as e:
        logger.info("[mapping] Chargement impossible : %s", e)
        return {}


def _enregistrer_conventions_locales(gpkg_path: Any, conv: Dict[str, Any]) -> None:
    try:
        from src.domain.topologie.decouverte_conventions import (
            _cle_contenu,
            _conventions_db_ecrire,
            _enregistrer_conventions,
        )
        _enregistrer_conventions(gpkg_path, conv)
        _conventions_db_ecrire(_cle_contenu(gpkg_path), conv)
    except Exception as e:
        logger.warning("[mapping] Persistance conventions impossible : %s", e)


def enregistrer_mapping_colonnes(gpkg_path: Any, mapping: Dict[str, Any]) -> None:
    """Fusionne `mapping` dans conventions_reseau['colonnes'] et persiste
    aux deux niveaux (fichier local + base partagée)."""
    _cle, conv = _payload_conventions(gpkg_path)
    conv = dict(conv or {})
    conv[CLE_CONVENTIONS] = mapping
    _enregistrer_conventions_locales(gpkg_path, conv)


# ---------------------------------------------------------------------------
# Payload API
# ---------------------------------------------------------------------------

def _themes_effectifs(nom_couche: str, geom: Optional[str],
                      colonnes: list, types: dict,
                      mapping: Dict[str, Any]) -> Dict[str, Any]:
    """Pour chaque thème : colonne choisie (mapping > proposition) + meta."""
    propose = proposer_mapping_couche(nom_couche, geom, colonnes, types)
    enregistre = (mapping.get("couches") or {}).get(nom_couche) or {}
    themes = themes_pour_couche(nom_couche, geom)
    out = {}
    for t in themes:
        cle = t["cle"]
        p = propose.get(cle) or {}
        # P3-54 : un thème présent dans le mapping fait foi, y compris
        # « non mappé » (None) ; seul un thème absent reprend la proposition.
        choisi = cle in enregistre
        out[cle] = {
            "label": t["label"], "numerique": t["numerique"],
            "colonne": (enregistre.get(cle) or None) if choisi else p.get("colonne"),
            "propose": p.get("colonne"),
            "confiance": p.get("confiance"),
            "choix_utilisateur": choisi,
        }
    return out


def construire_payload(db: Session, ctx: TenantContext) -> Dict[str, Any]:
    """GET : schéma + propositions + mapping enregistré du GPKG actif."""
    from api.services.simulation_service import resoudre_gpkg_effectif_pour_projet_avec_meta

    project = getattr(ctx, "project", None)
    if project is None:
        from api.models import Project
        project = db.query(Project).filter(
            Project.org_id == ctx.org_id, Project.is_archived.is_(False)
        ).first()
    if project is None:
        return {"statut": "absent", "raison": "Aucun projet actif."}

    gpkg_path, _meta = resoudre_gpkg_effectif_pour_projet_avec_meta(db, project)
    if gpkg_path is None or not Path(gpkg_path).exists():
        return {"statut": "absent", "raison": "Aucun GPKG résolu pour le projet."}

    schema = schema_gpkg(gpkg_path)
    mapping = charger_mapping_colonnes(gpkg_path)
    couches_out = []
    for c in schema["couches"]:
        themes = _themes_effectifs(c["nom"], c.get("geom"), c["colonnes"],
                                  c.get("types") or {}, mapping)
        if not themes:
            continue  # couche non thématique (ex. occupations) : masquée
        couches_out.append({
            "nom": c["nom"], "geom": c.get("geom"),
            "colonnes": c["colonnes"], "types": c.get("types") or {},
            "themes": themes,
        })

    meta = mapping.get("meta") or {}
    return {
        "statut": "ok",
        "gpkg": schema["gpkg"],
        "projection_detectee": schema.get("crs"),
        "meta": {
            "projection": meta.get("projection") or schema.get("crs"),
            "unite": meta.get("unite") or "m",
        },
        "unites_disponibles": ["m", "mm", "cm"],
        "couches": couches_out,
        "mapping_enregistre": bool(mapping.get("couches")),
    }


def enregistrer_payload(db: Session, ctx: TenantContext,
                        payload: Dict[str, Any]) -> Dict[str, Any]:
    """PUT : valide les colonnes choisies et persiste le mapping."""
    from api.models import Project
    from api.services.simulation_service import resoudre_gpkg_effectif_pour_projet_avec_meta

    project = db.query(Project).filter(
        Project.org_id == ctx.org_id, Project.is_archived.is_(False)
    ).first()
    if project is None:
        return {"statut": "absent", "raison": "Aucun projet actif."}
    gpkg_path, _meta = resoudre_gpkg_effectif_pour_projet_avec_meta(db, project)
    if gpkg_path is None or not Path(gpkg_path).exists():
        return {"statut": "absent", "raison": "Aucun GPKG résolu pour le projet."}

    schema = schema_gpkg(gpkg_path)
    schema_par_nom = {c["nom"]: c for c in schema["couches"]}

    # Validation : chaque colonne choisie doit exister dans sa couche.
    erreurs = []
    couches_mapping: Dict[str, Any] = {}
    for nom_couche, themes in (payload.get("couches") or {}).items():
        c = schema_par_nom.get(nom_couche)
        if c is None:
            erreurs.append(f"Couche inconnue : {nom_couche}")
            continue
        valides = set(c["colonnes"])
        entree: Dict[str, Optional[str]] = {}
        for theme_cle, colonne in (themes or {}).items():
            if colonne in (None, ""):
                entree[theme_cle] = None  # P3-54 : « non mappé » choisi par l'utilisateur
                continue
            if colonne not in valides:
                erreurs.append(f"{nom_couche}.{theme_cle} : colonne « {colonne} » inexistante")
                continue
            entree[theme_cle] = colonne
        if entree:
            couches_mapping[nom_couche] = entree
    if erreurs:
        return {"statut": "erreur", "erreurs": erreurs}

    from datetime import UTC, datetime
    unite = str((payload.get("meta") or {}).get("unite") or "m")
    projection = str((payload.get("meta") or {}).get("projection")
                     or schema.get("crs") or "")
    mapping = {
        "couches": couches_mapping,
        "meta": {"projection": projection, "unite": unite},
        "enregistre_le": datetime.now(UTC).isoformat(),
        "par": getattr(getattr(ctx, "actor", None), "id", None)
              or getattr(getattr(ctx, "actor", None), "email", "inconnu"),
    }
    enregistrer_mapping_colonnes(gpkg_path, mapping)
    return {"statut": "ok", "mapping": mapping}


# ---------------------------------------------------------------------------
# Résolution pour les consommateurs (moteur qualité, altimétrie…)
# ---------------------------------------------------------------------------

def resoudre_colonne_theme(gpkg_path: Any, nom_couche: str,
                           theme: str) -> Optional[str]:
    """Colonne effective pour un thème : choix utilisateur > proposition
    automatique sûre (confiance haute ou moyenne) > None.

    Une proposition de confiance « basse » n'alimente aucun calcul tant que
    l'utilisateur ne l'a pas validée (ex. relevé sur le réseau Ville :
    ``cote_radier_ngf`` proposé sur la colonne ``Code``) — le consommateur
    retombe alors sur ses colonnes par défaut."""
    mapping = charger_mapping_colonnes(gpkg_path)
    enregistre = (mapping.get("couches") or {}).get(nom_couche) or {}
    if theme in enregistre:  # P3-54 : choix utilisateur, « non mappé » compris
        return enregistre[theme] or None
    # Proposition à la volée : nécessite le schéma de la couche.
    try:
        p = Path(gpkg_path)
        if not p.exists():
            return None
        couches = pyogrio.list_layers(str(p))
        noms = [n for n, _ in couches]
        if nom_couche not in noms:
            return None
        info = _info_couche(p, nom_couche)
        prop = proposer_mapping_couche(nom_couche, info.get("geom"),
                                       info["colonnes"], info["types"])
        proposition = prop.get(theme) or {}
        if proposition.get("confiance") == "basse":
            return None
        return proposition.get("colonne")
    except Exception:
        return None


def meta_projet(gpkg_path: Any) -> Dict[str, Any]:
    """Projection + unité enregistrées pour le GPKG (pour les rendus)."""
    mapping = charger_mapping_colonnes(gpkg_path)
    return dict(mapping.get("meta") or {})
