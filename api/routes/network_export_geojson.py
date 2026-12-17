"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-15
Objet : Export GeoJSON du réseau (regards + canalisations) réservé aux plans BET et Régies (P2-42) ;
        P2-44 (M5b) : couches de la configuration validée (opération export, 409 si inutilisable)
================================================================================
"""

import json
import logging
import re
import unicodedata

import geopandas as gpd
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy.orm import Session

from api.core.security import TenantContext, require_feature, require_role
from api.database import get_db
from api.models import Project

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/network", tags=["Réseau"])

_COUCHES_RESEAU = (("regards", "regard"), ("canalisations", "canalisation"))


def _nom_fichier(nom_reseau: str) -> str:
    """Nom de fichier ASCII sûr, sans extension d'origine."""
    sans_ext = re.sub(r"\.(gpkg|inp)$", "", str(nom_reseau).strip(), flags=re.I)
    ascii_ = unicodedata.normalize("NFKD", sans_ext).encode("ASCII", "ignore").decode("utf-8")
    propre = re.sub(r"[^\w\-_.]+", "_", ascii_)
    return re.sub(r"_+", "_", propre).strip("_") or "reseau"


@router.get("/export/geojson")
def exporter_reseau_geojson(
    ctx: TenantContext = Depends(require_feature("has_custom_reports")),
    _role: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db),
):
    """Exporte le réseau actif (regards et canalisations) en GeoJSON WGS84.

    Réservé aux plans disposant des livrables sans filigrane (BET, Régies) : un plan
    non éligible reçoit un 404 (stealth). Le réseau est celui de l'organisation du
    jeton, jamais d'une autre.
    """
    from api.services.simulation_service import resoudre_gpkg_effectif_pour_projet

    projet = db.query(Project).filter(
        Project.org_id == ctx.org_id,
        Project.is_archived.is_(False),
    ).first()
    if not projet:
        raise HTTPException(status_code=404, detail="Ressource introuvable")
    gpkg = resoudre_gpkg_effectif_pour_projet(db, projet)
    if not gpkg or not gpkg.exists():
        raise HTTPException(status_code=404, detail="Ressource introuvable")
    # P2-44 (M5b) : configuration validée → couches des rôles ; None → noms
    # exacts historiques ; ni l'un ni l'autre → 409 couches_a_configurer.
    from api.services.couches_operation import resolution_ou_409
    resolution, _info = resolution_ou_409(db, projet, gpkg, "export")

    try:
        couches = set(gpd.list_layers(str(gpkg))["name"].tolist())
        entites = []
        for nom_couche, type_objet in _COUCHES_RESEAU:
            if resolution is not None:
                nom_couche = resolution.nom(nom_couche)  # rôle = nom historique
            if not nom_couche or nom_couche not in couches:
                continue
            gdf = gpd.read_file(str(gpkg), layer=nom_couche)
            if gdf.crs is not None and str(gdf.crs) != "EPSG:4326":
                gdf = gdf.to_crs("EPSG:4326")
            gdf["type_objet"] = type_objet
            entites.extend(json.loads(gdf.to_json(na="drop"))["features"])
    except Exception as exc:
        logger.exception("Export GeoJSON du réseau en échec")
        raise HTTPException(status_code=500, detail=f"Erreur de lecture du réseau : {exc}")

    corps = {"type": "FeatureCollection", "name": projet.name, "features": entites}
    nom = _nom_fichier(projet.name or gpkg.stem)
    return Response(
        json.dumps(corps, ensure_ascii=False),
        media_type="application/geo+json",
        headers={"Content-Disposition": f'attachment; filename="{nom}.geojson"'},
    )
