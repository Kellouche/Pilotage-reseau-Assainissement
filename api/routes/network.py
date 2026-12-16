"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-16
Objet : Endpoints de gestion du réseau physique (nœuds, conduites, regards, exutoires)
================================================================================
"""

import logging
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy.orm import Session

from api import crud, schemas
from api.core.security import (
    TenantContext,
    require_role,
)
from api.database import get_db
from api.models import Project
from api.services.invalidation_graphe_service import chemins_gpkg_projet, invalider_caches_org

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/network", tags=["Réseau"])


def _enregistrer_version_gpkg(db: Session, project, gpkg_path, filename_original=None,
                              created_by_id=None, strict: bool = False, producteur=None):
    """Enregistre le GeoPackage comme version immuable (étape 3B) puis sa
    configuration de couches (P2-44 M4, `producteur` = noms fixes → valide).
    strict=True : GPKG invalide → HTTP 400 ; erreurs de stockage journalisées."""
    from api.services.couches_config_cycle import assurer_configuration_version
    from api.services.gpkg_versions import GpkgInvalide, enregistrer_version_gpkg
    try:
        version = enregistrer_version_gpkg(db, project, gpkg_path, filename_original=filename_original,
                                           created_by_id=created_by_id)
        version._couches_config_resume = assurer_configuration_version(
            db, project, version, gpkg_path, producteur)
        return version
    except GpkgInvalide as e:
        if strict:
            raise HTTPException(status_code=400, detail=f"GeoPackage invalide : {e}")
        logger.warning("[gpkg_version] GPKG invalide pour %s : %s",
                       getattr(project, "id", "?"), e)
        return None
    except Exception as e:
        logger.warning("[gpkg_version] Enregistrement de version impossible pour %s : %s",
                       getattr(project, "id", "?"), e)
        return None


# ============================================================
# REGARDS
# ============================================================

@router.get("/regards", response_model=schemas.RegardListResponse)
def list_regards(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    commune: Optional[str] = None,
    cluster_id: Optional[int] = None,
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db)
):
    """Liste des regards avec filtres optionnels cloisonnés par organisation."""
    regards = crud.get_regards(
        db=db,
        skip=skip,
        limit=limit,
        commune=commune,
        cluster_id=cluster_id,
        org_id=ctx.org_id,
    )
    total = len(regards)  # Pour POC, on compte simplement
    return {
        "regards": regards,  # objets ORM, Pydantic utilisera orm_mode
        "total": total,
        "page": skip // limit + 1,
        "page_size": limit
    }


@router.get("/regards/{regard_id}", response_model=schemas.RegardResponse)
def get_regard(
    regard_id: int,
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db)
):
    """Détail d'un regard par ID (stealth 404 si hors organisation)."""
    regard = crud.get_regard(db, regard_id, org_id=ctx.org_id)
    if not regard:
        raise HTTPException(status_code=404, detail="Ressource introuvable")
    return regard.to_dict()


@router.post("/regards", response_model=schemas.RegardResponse, status_code=status.HTTP_201_CREATED)
def create_regard(
    regard: schemas.RegardCreate,
    ctx: TenantContext = Depends(require_role("engineer")),
    db: Session = Depends(get_db)
):
    """Crée un nouveau regard pour l'organisation active."""
    user_id = ctx.user.id if ctx.user else str(ctx.actor.id)
    try:
        regard_obj = crud.create_regard(
            db=db,
            regard_data=regard.dict(),
            user_id=user_id,
            org_id=ctx.org_id,
        )
        return regard_obj.to_dict()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


from api.websocket import manager


@router.patch("/regards/{regard_id}", response_model=schemas.RegardResponse)
async def update_regard(
    regard_id: str,
    update: schemas.RegardUpdate,
    ctx: TenantContext = Depends(require_role("engineer")),
    db: Session = Depends(get_db)
):
    """Met à jour partiellement un regard appartenant à l'organisation."""
    user_id = ctx.user.id if ctx.user else str(ctx.actor.id)
    updated = crud.update_regard(
        db=db,
        regard_id=regard_id,
        update_data=update.dict(exclude_unset=True),
        user_id=user_id,
        org_id=ctx.org_id,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Ressource introuvable")

    msg = f"Objet : Regard {updated.code or updated.id} modifié par {user_id} [{updated.longitude},{updated.latitude}]"
    await manager.broadcast(msg)

    return updated.to_dict()


@router.delete("/regards/{regard_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_regard(
    regard_id: int,
    ctx: TenantContext = Depends(require_role("engineer")),
    db: Session = Depends(get_db)
):
    """Supprime un regard de l'organisation."""
    user_id = ctx.user.id if ctx.user else str(ctx.actor.id)
    success = crud.delete_regard(db, regard_id, user_id=user_id, org_id=ctx.org_id)
    if not success:
        raise HTTPException(status_code=404, detail="Ressource introuvable")
    return None


# ============================================================
# CANALISATIONS
# ============================================================

@router.get("/conduites", response_model=List[schemas.CanalisationResponse])
def list_conduites(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    cluster_id: Optional[int] = None,
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db)
):
    """Liste des canalisations cloisonnées par organisation."""
    conduites = crud.get_canalisations(
        db=db,
        skip=skip,
        limit=limit,
        cluster_id=cluster_id,
        org_id=ctx.org_id,
    )
    return conduites  # Retourne objets ORM directly, Pydantic gère via orm_mode


@router.get("/conduites/{conduite_id}", response_model=schemas.CanalisationResponse)
def get_conduite(
    conduite_id: int,
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db)
):
    """Détail d'une canalisation (stealth 404 si hors organisation)."""
    conduite = crud.get_canalisation(db, conduite_id, org_id=ctx.org_id)
    if not conduite:
        raise HTTPException(status_code=404, detail="Ressource introuvable")
    return conduite.to_dict()


@router.post("/conduites", response_model=schemas.CanalisationResponse, status_code=status.HTTP_201_CREATED)
def create_conduite(
    conduite: schemas.CanalisationCreate,
    ctx: TenantContext = Depends(require_role("engineer")),
    db: Session = Depends(get_db)
):
    """Crée une nouvelle canalisation pour l'organisation active."""
    user_id = ctx.user.id if ctx.user else str(ctx.actor.id)
    try:
        conduite_obj = crud.create_canalisation(
            db=db,
            canalisation_data=conduite.dict(),
            user_id=user_id,
            org_id=ctx.org_id,
        )
        return conduite_obj.to_dict()
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.patch("/conduites/{conduite_id}", response_model=schemas.CanalisationResponse)
async def update_conduite(
    conduite_id: str,
    update: schemas.CanalisationUpdate,
    ctx: TenantContext = Depends(require_role("engineer")),
    db: Session = Depends(get_db)
):
    """Met à jour une canalisation de l'organisation."""
    user_id = ctx.user.id if ctx.user else str(ctx.actor.id)
    updated = crud.update_canalisation(
        db=db,
        canalisation_id=conduite_id,
        update_data=update.dict(exclude_unset=True),
        user_id=user_id,
        org_id=ctx.org_id,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Ressource introuvable")

    msg = f"Objet : Conduite {updated.fid or updated.id} modifiée par {user_id} [0.0,0.0]"
    await manager.broadcast(msg)

    return updated.to_dict()


@router.delete("/conduites/{conduite_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conduite(
    conduite_id: int,
    ctx: TenantContext = Depends(require_role("engineer")),
    db: Session = Depends(get_db)
):
    """Supprime une canalisation de l'organisation."""
    user_id = ctx.user.id if ctx.user else str(ctx.actor.id)
    success = crud.delete_canalisation(db, conduite_id, user_id=user_id, org_id=ctx.org_id)
    if not success:
        raise HTTPException(status_code=404, detail="Ressource introuvable")
    return None


# ============================================================
# REJETS
# ============================================================

@router.get("/rejets", response_model=List[schemas.RejetResponse])
def list_rejets(
    skip: int = 0,
    limit: int = 100,
    ctx: TenantContext = Depends(require_role("viewer")),
    db: Session = Depends(get_db)
):
    """Liste des rejets (exutoires) cloisonnés par organisation."""
    from api.models import Rejet
    rejets = db.query(Rejet).filter(Rejet.org_id == ctx.org_id).offset(skip).limit(limit).all()
    return [r.to_dict() for r in rejets]


@router.post("/rejets", response_model=schemas.RejetResponse, status_code=status.HTTP_201_CREATED)
def create_rejet(
    rejet: schemas.RejetCreate,
    ctx: TenantContext = Depends(require_role("engineer")),
    db: Session = Depends(get_db)
):
    """Crée un nouveau rejet."""
    # TODO: implémenter si besoin
    raise HTTPException(status_code=501, detail="À implémenter")


# ============================================================
# GESTION DES PROJETS & CHARGEMENT DE RÉSEAUX (OPTION B)
# ============================================================


@router.post("/reset")
def reset_project_network(
    tenant_ctx: TenantContext = Depends(require_role("engineer")),
    db: Session = Depends(get_db)
):
    """Réinitialise le projet actif vers un espace vierge (Option B)."""
    project = db.query(Project).filter(
        Project.org_id == tenant_ctx.org_id,
        Project.is_archived.is_(False)
    ).first()
    # P3-31 — chemins GPKG quittés : invalidation ciblée après modification
    anciens_gpkg = chemins_gpkg_projet(db, project)

    if project:
        # P2-08 — purge des statuts qualité de la version déliée
        from api.services.gpkg_versions import _purger_statuts_qualite_version
        _purger_statuts_qualite_version(db, project.id, project.gpkg_version_id)
        project.source_gpkg_key = None
        project.gpkg_version_id = None
        project.nodes_count = 0
        project.pipes_count = 0
        project.outfalls_count = 0
        project.name = "Nouveau Projet (Vierge)"
        db.commit()


    try:
        from api.routes.qualite import reinitialiser_cache_qualite
        reinitialiser_cache_qualite()
    except Exception:
        pass
    try:
        from api.main import reset_layers_cache
        reset_layers_cache()
    except Exception:
        pass
    # P3-31 — invalidation ciblée : seuls les GPKG de cette organisation ;
    # l'ancien _reset_graph_cache() purgeait les graphes de toutes.
    invalider_caches_org(db, tenant_ctx.org_id, anciens_gpkg)

    return {"status": "ok", "message": "Projet réinitialisé vers un espace vierge."}


@router.post("/upload")
async def upload_network_gpkg(
    file: UploadFile = File(...),
    crs: Optional[str] = Form(None),
    crs_mode: Optional[str] = Form(None),
    unite: Optional[str] = Form(None),
    tenant_ctx: TenantContext = Depends(require_role("engineer")),
    db: Session = Depends(get_db)
):
    # P1-44 — anti-abus upload : 10 envois GPKG/INP / 10 min par organisation.
    from api.core.rate_limit import get_limiter
    _ok_up, _retry_up = get_limiter("upload_gpkg", 10, 600).allow(
        f"org:{tenant_ctx.org_id}")
    if not _ok_up:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Trop d'envois de réseau. Veuillez patienter avant de réessayer.",
            headers={"Retry-After": str(_retry_up)},
        )
    """
    Téléverse un fichier GeoPackage (.gpkg) ou EPA SWMM (.inp) pour le projet actif.

    Règle CRS : si le fichier ne déclare pas de projection (ou si la détection
    .inp est incertaine), le paramètre `crs` (code EPSG, ex. "EPSG:32631") est
    **obligatoire** — sauf si l'utilisateur choisit explicitement le
    **mode local** (`crs_mode=local`) : le réseau est alors accepté avec ses
    coordonnées brutes (affichage grille X/Y sans fond de carte, mesures en
    mètres). `unite` ('m'|'ft') précise l'unité des coordonnées pour les
    .gpkg sans CRS — tout est converti en mètres à l'import.

    Garde-fou : des coordonnées ressemblant à du lat/lon (plage
    [-180,180]x[-90,90]) ne peuvent JAMAIS passer en mode local — ce serait
    une erreur silencieuse de ~100 km.
    """
    _mode_local = (crs_mode or "").strip().lower() == "local"
    _unite = (unite or "m").strip().lower()
    if _unite not in ("m", "ft", "metre", "metres", "pied", "pieds"):
        _unite = "m"
    _facteur_unite = 0.3048 if _unite.startswith(("ft", "pied")) else 1.0
    fname_lower = (file.filename or "").lower()
    if not (fname_lower.endswith(".gpkg") or fname_lower.endswith(".inp")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Format non supporté. Veuillez téléverser un fichier .gpkg (GeoPackage) ou .inp (EPA SWMM)."
        )

    upload_dir = Path(f"uploads/{tenant_ctx.org_id}")
    upload_dir.mkdir(parents=True, exist_ok=True)
    raw_target_path = upload_dir / f"network_{file.filename}"

    content = await file.read()
    with open(raw_target_path, "wb") as f:
        f.write(content)

    conv_summary = None
    crs_resultat = None
    crs_source_resultat = None
    if fname_lower.endswith(".inp"):
        # Conversion transparente du fichier EPA SWMM .inp vers GeoPackage (.gpkg)
        from src.domain.inp_parser import convertir_inp_vers_gpkg

        from api.services.gpkg_versions_crs import evaluer_gpkg_sans_crs
        gpkg_target_path = raw_target_path.with_suffix(".gpkg")
        try:
            conv_summary = convertir_inp_vers_gpkg(
                raw_target_path, gpkg_target_path,
                force_crs=crs, sans_crs=_mode_local)
            crs_resultat = conv_summary.get("crs")
            crs_source_resultat = conv_summary.get("crs_source")
            # .inp sans CRS détectable (defaut/absent) : le mode local est
            # appliqué automatiquement quand les coordonnées sont
            # manifestement un repère d'ingénierie (< 200 km, hors plage
            # lat/lon) — sinon le choix CRS/local reste exigé (un .inp
            # un .inp étranger peut avoir des coordonnées UTM hors de nos
            # signatures algériennes).
            if (not _mode_local and not crs
                    and crs_source_resultat in ("defaut", "absent")):
                _ev = evaluer_gpkg_sans_crs(gpkg_target_path)
                if _ev["local_safe"]:
                    conv_summary = convertir_inp_vers_gpkg(
                        raw_target_path, gpkg_target_path, sans_crs=True)
                    crs_resultat = None
                    crs_source_resultat = "local"
            # Garde-fou degrés : le mode local AUTOMATIQUE est refusé si les
            # coordonnées ressemblent à du lat/lon. Le choix EXPLICITE
            # (`crs_mode=local`) reste possible — l'utilisateur a été informé.
            if crs_source_resultat == "local" and not _mode_local:
                if evaluer_gpkg_sans_crs(gpkg_target_path)["coords_degres"]:
                    try:
                        gpkg_target_path.unlink(missing_ok=True)
                    except Exception:
                        pass
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            "Les coordonnées de ce fichier ressemblent à des "
                            "coordonnées géographiques (lat/lon dégrés) : le "
                            "mode local est refusé pour éviter une erreur de "
                            "positionnement. Renvoyez avec le paramètre `crs` "
                            "(ex. crs=EPSG:4326 ou le code EPSG de votre "
                            "projection), ou `crs_mode=local` en assumant "
                            "explicitement l'absence de projection."
                        ),
                    )
            # Projection absente ou incertaine → on redemande une fois à
            # l'utilisateur (jamais de repli silencieux sur une projection).
            if crs_source_resultat in ("defaut", "absent") and not crs:
                try:
                    gpkg_target_path.unlink(missing_ok=True)
                except Exception:
                    pass
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        "Projection indéterminée pour ce fichier .inp : les coordonnées "
                        "ne correspondent à aucune signature reconnue (WGS84, UTM, Lambert) "
                        "et ne sont pas manifestement locales. "
                        "Renvoyez le fichier avec le paramètre `crs` renseigné "
                        "(ex. crs=EPSG:32631), ou `crs_mode=local` pour un "
                        "réseau en coordonnées locales (mode sans fond de carte)."
                    ),
                )
            target_path = gpkg_target_path
        except HTTPException:
            raise
        except Exception as e_conv:
            logger.exception("Échec de la conversion du fichier .inp : %s", e_conv)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Erreur lors de l'analyse du fichier SWMM .inp : {str(e_conv)}"
            )
    else:
        target_path = raw_target_path
        # Règle CRS : un GeoPackage sans projection déclarée est refusé tant
        # que l'utilisateur n'a pas renseigné `crs` — SAUF si les coordonnées
        # sont manifestement un repère local (mode local automatique) ou si
        # l'utilisateur a choisi explicitement `crs_mode=local` (avec `unite`
        # m/ft pour les coordonnées en pieds, converties en mètres).
        from api.services.gpkg_versions import appliquer_crs_gpkg, detecter_crs_gpkg
        from api.services.gpkg_versions_crs import convertir_unites_gpkg, evaluer_gpkg_sans_crs
        crs_resultat = detecter_crs_gpkg(target_path)
        if crs_resultat is None:
            _ev = evaluer_gpkg_sans_crs(target_path)
            # coords_degres bloque le mode local AUTOMATIQUE ; le choix
            # explicite `crs_mode=local` (utilisateur informé) passe.
            if _ev["coords_degres"] and not _mode_local:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        "Ce GeoPackage ne déclare aucune projection et ses "
                        "coordonnées ressemblent à du lat/lon (degrés) : le "
                        "mode local est refusé pour éviter une erreur de "
                        "positionnement. Renvoyez avec `crs` (ex. "
                        "crs=EPSG:4326), ou `crs_mode=local` en assumant "
                        "explicitement l'absence de projection."
                    ),
                )
            if _mode_local or _ev["local_safe"]:
                # Mode local : coordonnées d'ingénierie brutes — tout est
                # converti en mètres (unite=ft → ×0.3048), affichage sans
                # fond de carte.
                if _facteur_unite != 1.0:
                    convertir_unites_gpkg(target_path, _facteur_unite)
                crs_source_resultat = "local"
            elif crs:
                try:
                    crs_resultat = appliquer_crs_gpkg(target_path, crs)
                    crs_source_resultat = "utilisateur"
                except ValueError as e_crs:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=str(e_crs),
                    )
            else:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        "Ce GeoPackage ne déclare aucune projection (CRS absent) "
                        "et ses coordonnées ne sont pas manifestement locales. "
                        "Renvoyez le fichier avec le paramètre `crs` renseigné "
                        "(ex. crs=EPSG:32631 pour l'Algérie), ou "
                        "`crs_mode=local` (+ `unite=m|ft`) pour un réseau en "
                        "coordonnées locales sans fond de carte — sans "
                        "projection fiable, les mesures spatiales ne peuvent "
                        "pas être garanties."
                    ),
                )
        else:
            crs_source_resultat = "fichier"

    # Invalidation des anciens fichiers caches associés à ce fichier
    for ext in [".clusters_cache.json", ".subcatchments_cache.json", ".qualite_cache.json"]:
        cp = target_path.with_suffix(ext)
        if cp.exists():
            try:
                cp.unlink()
            except Exception:
                pass

    project = db.query(Project).filter(
        Project.org_id == tenant_ctx.org_id,
        Project.is_archived.is_(False)
    ).first()
    # P3-31 — chemins GPKG quittés : invalidation ciblée après modification
    anciens_gpkg = chemins_gpkg_projet(db, project)

    if not project:
        project = Project(
            org_id=tenant_ctx.org_id,
            name=file.filename.rsplit(".", 1)[0],
        )
        db.add(project)
        db.flush()

    project.name = file.filename.rsplit(".", 1)[0]
    project.source_gpkg_key = str(target_path)

    # Paramètres hydro issus du .inp (Horton etc.) → hydro_config projet,
    # taggés « importés — à valider ». Un upload .gpkg ultérieur retire le
    # marqueur source_inp (les valeurs déjà fusionnées restent comme
    # paramètres projet ordinaires).
    from api.services.hydro_config_service import fusionner_params_inp
    if fname_lower.endswith(".inp") and conv_summary:
        fusionner_params_inp(project, conv_summary.get("parametres_inp"))
    elif project.hydro_config and isinstance(project.hydro_config, dict):
        if "source_inp" in project.hydro_config:
            hc = {k: v for k, v in project.hydro_config.items() if k != "source_inp"}
            project.hydro_config = hc or None

    # Étape 3B : versionnement immuable — un GPKG invalide est rejeté (400)
    version = _enregistrer_version_gpkg(
        db, project, target_path,
        filename_original=file.filename,
        created_by_id=getattr(tenant_ctx.user, "id", None) if tenant_ctx else None,
        strict=True, producteur="inp" if fname_lower.endswith(".inp") else None,
    )

    # Provenance CRS de la version : 'local' (sans projection), 'utilisateur',
    # 'fichier', 'utm', 'lambert', 'wgs84', 'defaut'. Persistée sur la version
    # pour que /layers et la carte sachent afficher le bon mode.
    if version is not None and crs_source_resultat:
        version.crs_source = crs_source_resultat
        # Mode local : les coordonnées sont canoniquement en mètres
        # (unite=ft est converti à l'import via convertir_unites_gpkg).
        version.unite_longueur = "m" if crs_source_resultat == "local" else None
        db.flush()

    # Apports DWF issus du .inp [INFLOWS] → ApportDwf estampillés sur la
    # version GPKG fraîchement enregistrée (P1.4). Un apport existant sur
    # le même nœud n'est pas dupliqué.
    if fname_lower.endswith(".inp") and conv_summary and version is not None:
        apports_inp = (conv_summary.get("parametres_inp") or {}).get("apports_dwf") or {}
        if apports_inp:
            from src.domain.moteur_swmm.constants import _clean_node_id

            from api.models import ApportDwf
            from api.services.apports_dwf_service import generer_code_apport, noeuds_du_gpkg
            noeuds_gpkg = noeuds_du_gpkg(target_path)
            for node_id_raw, info in apports_inp.items():
                node_id = _clean_node_id(node_id_raw)
                # Un apport [INFLOWS] sur un nœud absent du GPKG (ex. OUTFALLS
                # ou nom divergent) serait rejeté à la simulation : on ignore.
                if not node_id or node_id not in noeuds_gpkg:
                    continue
                existe = db.query(ApportDwf).filter(
                    ApportDwf.project_id == project.id,
                    ApportDwf.node_id == node_id,
                ).first()
                if existe:
                    # Ré-import .inp : un apport CRÉÉ par l'import suit la
                    # nouvelle version (sinon il serait rejeté P1.4 à la
                    # simulation). On ré-estampille et on met à jour le
                    # débit ; `actif` est préservé (une désactivation
                    # utilisateur n'est jamais annulée silencieusement).
                    # Les apports saisis manuellement ne sont pas touchés.
                    if (existe.source or "").startswith("importé .inp"):
                        existe.gpkg_version_id = version.id
                        existe.gpkg_sha256 = version.sha256
                        existe.debit_moyen_m3s = info["debit_m3s"]
                        db.flush()
                    continue
                db.add(ApportDwf(
                    org_id=tenant_ctx.org_id,
                    project_id=project.id,
                    code_apport=generer_code_apport(db, project.id),
                    node_id=node_id,
                    nature="domestique",
                    mode_determination="debit",
                    debit_moyen_m3s=info["debit_m3s"],
                    profile_key="constant",
                    actif=True,
                    gpkg_version_id=version.id,
                    gpkg_sha256=version.sha256,
                    source="importé .inp [INFLOWS] — à valider",
                ))
                # Flush : generer_code_apport doit voir les codes déjà
                # attribués dans cette même transaction (unicité
                # project_id+code_apport).
                db.flush()

    # Quota plan (P0-09) : la taille réelle du réseau est connue après
    # validation du GPKG — refus 403 AVANT commit si le plan est dépassé.
    from api.core.quotas import check_network_size_quota
    inventaire = getattr(version, "_inventaire_meta", None) or {}
    nb_regards = inventaire.get("nb_regards") or getattr(project, "nodes_count", 0) or 0
    autorise, motif_quota = check_network_size_quota(
        tenant_ctx.org, int(nb_regards), inventaire.get("couche_quota"), inventaire.get("origine_quota"))
    if not autorise:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=motif_quota)

    db.commit()

    # Inventaire réel de détection (couches reconnues + comptages) issu de la
    # validation du GPKG — verdict d'import exposé à l'utilisateur.
    rapport_inventaire = {
        "couches_detectees": inventaire.get("couches", []),
        "couche_regards": inventaire.get("couche_regards"),
        "couche_canalisations": inventaire.get("couche_canalisations"),
        "couche_rejets": inventaire.get("couche_rejets"),
        "nb_regards": inventaire.get("nb_regards"),
        "nb_conduites": inventaire.get("nb_conduites"),
        "nb_rejets": inventaire.get("nb_rejets"),
        "couches_config": getattr(version, "_couches_config_resume", None),
    }

    try:
        from api.routes.qualite import reinitialiser_cache_qualite
        reinitialiser_cache_qualite()
    except Exception:
        pass
    try:
        from api.main import reset_layers_cache
        reset_layers_cache()
    except Exception:
        pass
    # P3-31 — invalidation ciblée : seuls les GPKG de cette organisation ;
    # l'ancien _reset_graph_cache() purgeait les graphes de toutes.
    invalider_caches_org(db, tenant_ctx.org_id, anciens_gpkg)

    msg = conv_summary.get("message") if (conv_summary and "message" in conv_summary) else f"Fichier {file.filename} téléversé et associé à votre projet avec succès."

    return {
        "status": "ok",
        "message": msg,
        "conversion": conv_summary,
        "crs": crs_resultat,
        "crs_source": crs_source_resultat,
        "mode_local": crs_source_resultat == "local",
        # Unité SOURCE déclarée pour les coords ('ft' → converties en m) ;
        # les coordonnées stockées restent canoniquement en mètres.
        "unite": ("ft" if _facteur_unite != 1.0 else "m")
                 if crs_source_resultat == "local" else None,
        "inventaire": rapport_inventaire,
        "project": {
            "id": project.id,
            "name": project.name,
        }
    }


# ============================================================
# HYDROLOGIE & SOUS-BASSINS (SWMM SUBCATCHMENTS)
# ============================================================
