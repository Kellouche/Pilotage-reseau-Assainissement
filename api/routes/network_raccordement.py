"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-29
Date de modification : 2026-12-16
Objet : Raccordement manuel d'un nœud isolé (orphelin) par tronçon de liaison
        inséré dans la couche canalisations du GPKG — amont, aval ou insertion
        en série sur un tronçon proche à pente compatible.
================================================================================
"""

import sqlite3
import struct
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from api.core.security import TenantContext, require_role
from api.database import get_db
from api.services.qualite_cache_service import (
    get_active_project_and_gpkg,
    reinitialiser_cache_qualite,
)

router = APIRouter(prefix="/network", tags=["Réseau"])


# ---------------------------------------------------------------------------
# Géométrie binaire GPKG (en-tête 'GP' + enveloppe XY + WKB SFSQL)
# ---------------------------------------------------------------------------

def _blob_vers_geom(blob) -> Optional[Any]:
    """Décode un blob géométrie GPKG en objet shapely (en-tête + WKB)."""
    from shapely import wkb
    b = bytes(blob)
    if len(b) < 16 or b[:2] != b"GP":
        return None
    flags = b[3]
    if flags & 0x08:
        return None  # géométrie vide
    tailles_env = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}
    env_ind = (flags >> 1) & 0x03
    offset = 8 + tailles_env.get(env_ind, 0)
    try:
        return wkb.loads(b[offset:])
    except Exception:
        pass
    for off in (8, 40, 48, 56, 64, 72):
        try:
            return wkb.loads(b[off:])
        except Exception:
            continue
    return None


def _geom_vers_blob(geom, srs_id: int) -> bytes:
    """Encode une géométrie shapely au format blob GPKG (même convention que
    GDAL : flags 0x03 + enveloppe XY 32 octets + WKB)."""
    minx, miny, maxx, maxy = geom.bounds
    env = struct.pack("<4d", float(minx), float(miny), float(maxx), float(maxy))
    return b"GP" + bytes([0, 0x03]) + struct.pack("<i", int(srs_id)) + env + geom.wkb


def _connecter_gpkg_spatial(gpkg_file: Path) -> sqlite3.Connection:
    """Connexion SQLite RW avec les fonctions spatiales RÉELLES (shapely)
    pour que les triggers rtree maintiennent l'index spatial correctement."""
    conn = sqlite3.connect(gpkg_file)

    def _coords(blob):
        g = _blob_vers_geom(blob)
        return g

    def _bounds(blob):
        g = _coords(blob)
        return g.bounds if g is not None and not g.is_empty else (0.0, 0.0, 0.0, 0.0)

    conn.create_function("ST_IsEmpty", 1, lambda g: 1 if _coords(g) is None or _coords(g).is_empty else 0)
    conn.create_function("ST_MinX", 1, lambda g: _bounds(g)[0])
    conn.create_function("ST_MaxX", 1, lambda g: _bounds(g)[2])
    conn.create_function("ST_MinY", 1, lambda g: _bounds(g)[1])
    conn.create_function("ST_MaxY", 1, lambda g: _bounds(g)[3])
    return conn


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------

@router.post("/orphelins/noeud/{noeud_id}/raccordement")
def raccorder_noeud_orphelin(
    noeud_id: str,
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
    ctx: TenantContext = Depends(require_role("engineer")),
):
    """
    Raccorde manuellement un nœud isolé au réseau en insurant un tronçon de
    liaison dans la couche canalisations du GPKG :

    - ``amont``    : liaison orphelin → nœud amont du graphe (le nœud isolé
                     alimente le tronçon par le haut) ;
    - ``aval``     : liaison nœud aval du graphe → orphelin (le nœud isolé
                     reçoit le tronçon par le bas) ;
    - ``insertion``: l'orphelin est inséré EN SÉRIE — le tronçon candidat est
                     coupé à la verticale de l'orphelin et la seconde moitié
                     devient la liaison orphelin → aval.

    Le rôle doit être choisi parmi les tronçons à ``pente_compatible``
    renvoyés par ``GET /orphelins/noeud/{id}/contexte``. Lecture/écriture GPKG
    uniquement ; le cache qualité et le graphe (clé SHA-256) sont purgés.
    """
    from shapely.geometry import LineString, MultiLineString, Point
    from shapely.strtree import STRtree

    from api.routes.qualite_conduites import (
        _normaliser_nom_colonne,
        _obtenir_couches_metriques,
        _obtenir_topologie_cachee,
        _resoudre_table_canalisations_gpkg,
        _trouver_conduite_par_id,
    )

    role = str((payload or {}).get("role") or "").strip().lower()
    conduite_id = str((payload or {}).get("conduite_id") or "").strip()
    if role not in ("amont", "aval", "insertion"):
        raise HTTPException(status_code=400, detail="Rôle invalide (attendu : amont, aval ou insertion).")
    if not conduite_id:
        raise HTTPException(status_code=400, detail="conduite_id requis.")

    gpkg_path, _nom_projet = get_active_project_and_gpkg(db, ctx)
    if not gpkg_path or not Path(gpkg_path).exists():
        raise HTTPException(status_code=404, detail="Fichier GeoPackage du réseau introuvable.")
    gpkg_file = Path(gpkg_path)

    from api.services.couches_operation import couches_qualite, graphe_org
    # P2-44 M7 : couches du projet (409 si inutilisables) AVANT toute
    # écriture, pour ne jamais insérer la liaison dans une autre couche.
    couches = couches_qualite(db, ctx.org_id, gpkg_file)[0]
    G = graphe_org(db, ctx.org_id, gpkg_file)
    if G is None or len(G.nodes) == 0:
        raise HTTPException(status_code=500, detail="Graphe du réseau indisponible.")

    data = G.nodes.get(noeud_id)
    if data is None:
        for n, d in G.nodes(data=True):
            if str(n) == noeud_id:
                data = d
                noeud_id = n
                break
    if data is None:
        raise HTTPException(status_code=404, detail="Nœud introuvable")
    if G.degree(noeud_id) > 0:
        raise HTTPException(status_code=409, detail="Ce nœud n'est plus isolé (déjà raccordé).")

    x, y = data.get("x"), data.get("y")
    if x is None or y is None:
        raise HTTPException(status_code=404, detail="Nœud sans géométrie")

    _resolv, pipes, _reg, _rej = _obtenir_topologie_cachee(gpkg_file, couches)
    pipes_m, _reg_m, _rej_m = _obtenir_couches_metriques(gpkg_file, couches)
    if pipes is None or pipes.empty or pipes_m is None or pipes_m.empty:
        raise HTTPException(status_code=500, detail="Couches canalisations indisponibles.")

    p, pos = _trouver_conduite_par_id(pipes, conduite_id)
    if p is None or pos < 0 or pos >= len(pipes_m):
        raise HTTPException(status_code=404, detail=f"Conduite {conduite_id} introuvable.")

    # --- Appariement conduite ↔ arête du graphe (par géométrie) ---
    aretes = [(u, v, d.get("geometry")) for u, v, d in G.edges(data=True)
              if d.get("geometry") is not None and not d["geometry"].is_empty]
    tree = STRtree([g for _, _, g in aretes]) if aretes else None
    geom_p = pipes_m.geometry.iloc[pos]
    uv = None
    if tree is not None and geom_p is not None and not geom_p.is_empty:
        for ci in tree.query(geom_p):
            eg = aretes[int(ci)][2]
            if eg is not None and (geom_p.equals(eg) or geom_p.distance(eg) < 0.05):
                uv = (aretes[int(ci)][0], aretes[int(ci)][1])
                break
    if uv is None:
        raise HTTPException(status_code=422,
                            detail="Ce tronçon n'est pas apparié au graphe (impossible de le raccorder).")
    gu, gv = uv  # sens d'écoulement résolu par le graphe

    # --- Coordonnées en CRS de la couche canalisations (métrique) ---
    import pyproj
    crs_src = str(G.graph.get("crs") or "EPSG:32631")
    crs_cible = str(getattr(pipes_m, "crs", None) or "EPSG:32631")

    def _vers_cible(xy):
        if crs_src == crs_cible:
            return (float(xy[0]), float(xy[1]))
        t = pyproj.Transformer.from_crs(crs_src, crs_cible, always_xy=True)
        xx, yy = t.transform(float(xy[0]), float(xy[1]))
        return (float(xx), float(yy))

    def _xy_noeud(nid):
        nd = G.nodes.get(nid)
        if nd is None:
            return None
        nx_, ny_ = nd.get("x"), nd.get("y")
        if nx_ is None or ny_ is None:
            return None
        return _vers_cible((nx_, ny_))

    o_xy = _vers_cible((x, y))
    gu_xy, gv_xy = _xy_noeud(gu), _xy_noeud(gv)
    if o_xy is None or gu_xy is None or gv_xy is None:
        raise HTTPException(status_code=422, detail="Coordonnées manquantes pour le raccordement.")

    # --- Écriture dans le GPKG ---
    conn = _connecter_gpkg_spatial(gpkg_file)
    try:
        cur = conn.cursor()
        table_name = _resoudre_table_canalisations_gpkg(conn, couches)
        if not table_name:
            raise HTTPException(status_code=500, detail="Couche canalisations introuvable.")

        pragma_cols = cur.execute(f'PRAGMA table_info("{table_name}")').fetchall()
        col_reels = { _normaliser_nom_colonne(r[1]): r[1] for r in pragma_cols }
        toutes_cols = [r[1] for r in pragma_cols]
        srs_row = cur.execute(
            "SELECT srs_id FROM gpkg_contents WHERE table_name = ?", [table_name]
        ).fetchone()
        srs_id = int(srs_row[0]) if srs_row and srs_row[0] else 32631

        col_amont = col_reels.get("id_amont")
        col_aval = col_reels.get("id_aval")
        if not col_amont or not col_aval:
            raise HTTPException(status_code=500, detail="Colonnes ID_AMONT/ID_AVAL introuvables.")

        def _propret(val):
            try:
                import math

                import pandas as pd
                if val is None or (not isinstance(val, str | bytes) and pd.isna(val)):
                    return None
                if isinstance(val, float) and not math.isfinite(val):
                    return None
            except Exception:
                pass
            return val

        def _attrs_liaison(id_am: str, id_av: str, longueur: float, commentaire: str) -> Dict[str, Any]:
            """Attributs de la nouvelle ligne : copie des caractéristiques du
            tronçon de référence (diamètre, matériau…) + extrémités et id."""
            vals = {}
            for col in toutes_cols:
                if col in ("fid_1", "geom"):
                    continue
                brut = p.get(col)
                vals[col] = _propret(brut)
            vals[col_amont] = str(id_am)
            vals[col_aval] = str(id_av)
            for col_long in ("Longeur", "LINEAIRE", "longueur"):
                if col_long in vals:
                    vals[col_long] = round(float(longueur), 3)
            vals["id"] = f"LIAISON_{noeud_id}_{int(longueur*10)}"
            if "COMMENT" in vals:
                vals["COMMENT"] = commentaire
            return vals

        def _insert_liaison(id_am: str, id_av: str, coords_xy: List[Tuple[float, float]],
                            commentaire: str) -> Dict[str, Any]:
            coords = [(float(a), float(b)) for a, b in coords_xy]
            # Déduplique les points consécutifs et garantit >= 2 points
            dedup = [coords[0]]
            for c in coords[1:]:
                if (abs(c[0]-dedup[-1][0]) > 1e-6 or abs(c[1]-dedup[-1][1]) > 1e-6):
                    dedup.append(c)
            if len(dedup) < 2:
                # Nœud quasi-confondu avec l'extrémité du tronçon : un
                # raccordement créerait un tronçon de liaison quasi nul —
                # c'est un doublon de déclaration, pas une isolation.
                raise HTTPException(
                    status_code=422,
                    detail=("Le nœud isolé est quasi-confondu avec l'extrémité du tronçon "
                            "(doublon de déclaration probable). Utilisez la dérogation terrain "
                            "ou fusionnez les identifiants plutôt qu'un raccordement."))
            ligne = LineString(dedup)
            if ligne.length <= 0:
                raise HTTPException(status_code=422, detail="Liaison de longueur nulle.")
            if ligne.length < 0.5:
                # Nœud quasi-confondu avec l'extrémité du tronçon : un
                # raccordement créerait un tronçon de liaison quasi nul —
                # c'est un doublon de déclaration, pas une isolation.
                raise HTTPException(
                    status_code=422,
                    detail=("Le nœud isolé est à moins de 0,5 m de l'extrémité du tronçon "
                            "(doublon de déclaration probable). Utilisez la dérogation terrain "
                            "ou fusionnez les identifiants plutôt qu'un raccordement."))
            mls = MultiLineString([ligne])
            vals = _attrs_liaison(id_am, id_av, ligne.length, commentaire)
            cols_sql = [c for c in toutes_cols if c not in ("fid_1", "geom")]
            placeholders = ", ".join(["?"] * (len(cols_sql) + 1))
            col_list = ", ".join(f'"{c}"' for c in cols_sql) + ', "geom"'
            params = [vals.get(c) for c in cols_sql] + [_geom_vers_blob(mls, srs_id)]
            cur.execute(f'INSERT INTO "{table_name}" ({col_list}) VALUES ({placeholders})', params)  # nosec B608
            return {"id_amont": str(id_am), "id_aval": str(id_av),
                    "longueur_m": round(float(ligne.length), 1)}

        liaisons: List[Dict[str, Any]] = []
        detail_insertion = None

        if role == "amont":
            liaisons.append(_insert_liaison(
                str(noeud_id), str(gu), [o_xy, gu_xy],
                f"Raccordement manuel — nœud isolé {noeud_id} (amont de {conduite_id})"))
        elif role == "aval":
            liaisons.append(_insert_liaison(
                str(gv), str(noeud_id), [gv_xy, o_xy],
                f"Raccordement manuel — nœud isolé {noeud_id} (aval de {conduite_id})"))
        else:
            # insertion : coupure du tronçon candidat à la verticale de
            # l'orphelin. On travaille dans le sens d'écoulement (gu → gv) ;
            # la géométrie du tronçon est réorientée si besoin.
            coords = [(float(a), float(b)) for a, b in geom_p.coords]
            d0 = Point(coords[0]).distance(Point(gu_xy))
            d1 = Point(coords[-1]).distance(Point(gu_xy))
            seq = coords if d0 <= d1 else list(reversed(coords))
            k = min(range(len(seq)), key=lambda i: Point(seq[i]).distance(Point(o_xy)))
            partie1 = seq[:k + 1] + [o_xy]
            partie2 = [o_xy] + seq[k + 1:]
            if len(partie2) < 2:
                partie2 = [o_xy, seq[-1]]
            ligne1 = LineString(partie1)
            ligne2 = LineString(partie2)
            if ligne1.length <= 0 or ligne2.length <= 0:
                raise HTTPException(status_code=422, detail="Découpe du tronçon impossible.")

            # Mise à jour du tronçon : géométrie amont + aval = orphelin,
            # attributs normalisés dans le sens d'écoulement (gu → orphelin).
            rowid_r = cur.execute(
                f'SELECT rowid FROM "{table_name}" LIMIT 1 OFFSET ?', [pos]  # nosec B608
            ).fetchone()
            if not rowid_r:
                raise HTTPException(status_code=500, detail="Ligne du tronçon introuvable.")
            set_parts = ['"geom" = ?', f'"{col_amont}" = ?', f'"{col_aval}" = ?']
            params_upd = [_geom_vers_blob(MultiLineString([ligne1]), srs_id),
                          str(gu), str(noeud_id)]
            for col_long in ("Longeur", "LINEAIRE", "longueur"):
                if col_long in col_reels:
                    reel = col_reels[col_long]
                    set_parts.append(f'"{reel}" = ?')
                    params_upd.append(round(float(ligne1.length), 3))
            cur.execute(
                f'UPDATE "{table_name}" SET {", ".join(set_parts)} WHERE rowid = ?',  # nosec B608
                params_upd + [rowid_r[0]])

            vals_lia = _attrs_liaison(str(noeud_id), str(gv), ligne2.length,
                                      f"Raccordement manuel — nœud isolé {noeud_id} (insertion dans {conduite_id})")
            cols_sql = [c for c in toutes_cols if c not in ("fid_1", "geom")]
            placeholders = ", ".join(["?"] * (len(cols_sql) + 1))
            col_list = ", ".join(f'"{c}"' for c in cols_sql) + ', "geom"'
            params = [vals_lia.get(c) for c in cols_sql] + [_geom_vers_blob(MultiLineString([ligne2]), srs_id)]
            cur.execute(f'INSERT INTO "{table_name}" ({col_list}) VALUES ({placeholders})', params)  # nosec B608

            liaisons.append({"id_amont": str(noeud_id), "id_aval": str(gv),
                             "longueur_m": round(float(ligne2.length), 1)})
            detail_insertion = {
                "conduite_modifiee": conduite_id,
                "geom_amont_m": round(float(ligne1.length), 1),
                "geom_aval_m": round(float(ligne2.length), 1),
            }

        conn.commit()
    except HTTPException:
        conn.rollback()
        raise
    except sqlite3.Error as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=f"Erreur SQLite : {e}")
    finally:
        conn.close()

    reinitialiser_cache_qualite(gpkg_file)

    return {
        "status": "success",
        "noeud_id": str(noeud_id),
        "role": role,
        "conduite_reference": conduite_id,
        "noeud_amont_graphe": str(gu),
        "noeud_aval_graphe": str(gv),
        "liaisons": liaisons,
        "insertion": detail_insertion,
        "message": f"Nœud {noeud_id} raccordé ({role}) — {len(liaisons)} tronçon(s) de liaison créé(s).",
    }
