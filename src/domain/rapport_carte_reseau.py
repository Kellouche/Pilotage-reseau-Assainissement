"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-27
Date de modification : 2026-12-11
Objet : Génération de la cartographie PNG du réseau pour le rapport PDF (matplotlib Agg)
        P3-32 — géométrie lue dans le .inp simulé (rapport_carte_geometrie) :
        la carte couvre le bassin réellement calculé quel que soit le nom
        des couches du GPKG ; couleurs et légende = statuts du moteur,
        effectifs compris ; flèche du nord et barre d'échelle systématiques.
================================================================================
"""

import io
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from src.domain.rapport_carte_geometrie import (
    COULEUR_SANS_RESULTAT,
    STATUTS_CONDUITES,
    STATUTS_NOEUDS,
    GeometrieCarte,
    crs_du_gpkg,
    geometrie_depuis_inp,
    indexer_resultats,
    libelle_elements_modele,
    statut_conduite,
    statut_noeud,
)

_COULEUR_NAVY = '#1a4a7a'
_COULEUR_EXUTOIRE = '#1e3a8a'
_RATIO_CADRE = 1.6  # largeur / hauteur du cadre (page A4 paysage, légende sous la carte)


def _cle_identifiant(val: Any) -> str:
    """Normalise un identifiant de nœud/conduite pour la jointure gpkg ↔ résultats."""
    s = str(val).strip()
    if s.endswith('.0'):
        s = s[:-2]
    return s


def _pivoter(pt: Tuple[float, float], rotation_90: bool) -> Tuple[float, float]:
    """Rotation de -90° autour de l'origine (identique à shapely.rotate)."""
    return (pt[1], -pt[0]) if rotation_90 else pt


def _ajouter_fond_de_carte(ax, plt, crs: str, rotation_90: bool,
                           emprise: Tuple[float, float, float, float]) -> Optional[str]:
    """Fond de carte ; renvoie l'attribution du fournisseur retenu, ou None.

    OpenStreetMap en priorité (User-Agent identifiant DrainPilot), Esri
    World Gray Canvas en repli. CartoDB est écarté : sans clé d'API il
    sert des tuiles « API KEY REQUIRED » (constaté le 2026-12-11).
    """
    try:
        import contextily as ctx
        import matplotlib.transforms as mtransforms
        import numpy as np
    except Exception:
        return None
    fournisseurs = [
        (ctx.providers.OpenStreetMap.Mapnik,
         {"headers": {"User-Agent": "DrainPilot/5.2 - plateforme assainissement"}},
         "© OpenStreetMap contributors"),
        (ctx.providers.Esri.WorldGrayCanvas, {}, "© Esri, HERE, Garmin, © OpenStreetMap contributors"),
    ]
    for fournisseur, options, attribution in fournisseurs:
        try:
            if not rotation_90:
                ctx.add_basemap(ax, source=fournisseur, crs=crs, reset_extent=False,
                                attribution=False, zorder=-1, **options)
                if ax.images:
                    return attribution
                continue
            # Carte pivotée : raster obtenu dans le CRS d'origine puis
            # affiché avec la même rotation que les géométries.
            fig_tmp, ax_tmp = plt.subplots(figsize=(8, 8))
            try:
                ax_tmp.set_xlim(emprise[0], emprise[2])
                ax_tmp.set_ylim(emprise[1], emprise[3])
                ctx.add_basemap(ax_tmp, source=fournisseur, crs=crs, reset_extent=False,
                                attribution=False, **options)
                if ax_tmp.images:
                    image = ax_tmp.images[-1]
                    ax.imshow(np.asarray(image.get_array()), extent=image.get_extent(),
                              transform=mtransforms.Affine2D().rotate_deg(-90) + ax.transData,
                              interpolation="bilinear", zorder=-1)
                    return attribution
            finally:
                plt.close(fig_tmp)
        except Exception:
            continue
    return None


def _tracer_fleche_nord(ax, rotation_90: bool) -> None:
    """Flèche du nord, orientée selon la rotation éventuelle de la carte."""
    if rotation_90:
        # Le nord d'origine (+y) pointe désormais vers la droite (+x écran)
        ax.annotate("", xy=(0.975, 0.955), xycoords="axes fraction",
                    xytext=(0.89, 0.955),
                    arrowprops=dict(arrowstyle="-|>", color=_COULEUR_NAVY, lw=2.0))
        ax.text(0.93, 0.975, "N", transform=ax.transAxes, ha="center", va="bottom",
                fontsize=13, fontweight="bold", color=_COULEUR_NAVY, zorder=7)
    else:
        ax.annotate("", xy=(0.965, 0.93), xycoords="axes fraction",
                    xytext=(0.965, 0.82),
                    arrowprops=dict(arrowstyle="-|>", color=_COULEUR_NAVY, lw=2.0))
        ax.text(0.965, 0.945, "N", transform=ax.transAxes, ha="center", va="bottom",
                fontsize=13, fontweight="bold", color=_COULEUR_NAVY, zorder=7)


def _tracer_echelle(ax) -> None:
    """Barre d'échelle (coordonnées projetées en mètres)."""
    xmin, xmax = ax.get_xlim()
    ymin, ymax = ax.get_ylim()
    span_x, span_y = xmax - xmin, ymax - ymin
    # Plus grand pas « rond » n'excédant pas ~1/5 de la largeur (l'ancien
    # choix retenait toujours 10 m dès que la carte dépassait 60 m).
    pas = max((p for p in (5, 10, 20, 50, 100, 200, 250, 500, 1000, 2000, 5000)
               if p <= span_x / 5), default=max(span_x / 5, 1.0))
    x0, y0 = xmin + 0.06 * span_x, ymin + 0.07 * span_y
    tic = 0.008 * span_y
    ax.plot([x0, x0 + pas], [y0, y0], color=_COULEUR_NAVY, lw=2.5,
            solid_capstyle="butt", zorder=6)
    for x in (x0, x0 + pas):
        ax.plot([x, x], [y0 - tic, y0 + tic], color=_COULEUR_NAVY, lw=1.2, zorder=6)
    ax.text(x0 + pas / 2, y0 - 0.025 * span_y, f"{int(pas)} m", ha="center",
            fontsize=8, color=_COULEUR_NAVY, fontweight="bold", zorder=6)


def _lignes_parametres(simulation_data: Dict[str, Any]) -> List[str]:
    """Encadré des paramètres : valeurs reprises telles quelles des résultats."""
    meta = simulation_data.get("meta", {}) or {}
    lignes = []
    bassin = meta.get("bassin_nom") or meta.get("cluster_nom") or ""
    if bassin:
        lignes.append(f"Bassin : {bassin}")
    scenario = re.sub(r"[^\x00-￿]", "", str(meta.get("scenario") or "")).strip()
    if scenario:
        lignes.append("Scénario : " + (scenario if len(scenario) <= 52 else scenario[:49] + "…"))
    pluie, duree = simulation_data.get("total_precipitation_mm"), meta.get("duree_heures")
    if pluie is not None:
        lignes.append(f"Pluie appliquée par SWMM : {float(pluie):.1f} mm"
                      + (f" — Durée : {float(duree):.1f} h" if duree is not None else ""))
    surface = meta.get("surface_totale_ha") or meta.get("total_area_ha")
    if surface is not None:
        lignes.append(f"Surface : {float(surface):.1f} ha")
    elements = libelle_elements_modele(simulation_data)
    if elements:
        lignes.append(f"Modèle simulé : {elements}")
    q_pointe, volume = simulation_data.get("peak_outflow_m3s"), simulation_data.get("total_runoff_volume_m3")
    if q_pointe is not None or volume is not None:
        lignes.append(f"Pointe : {float(q_pointe or 0):.2f} m³/s — Ruisselé : "
                      f"{float(volume or 0):,.0f} m³".replace(",", " "))
    n_inondes = simulation_data.get("flooded_nodes_count")
    n_charge = simulation_data.get("surcharged_nodes_count")
    if n_inondes is not None or n_charge is not None:
        # surcharged_nodes_count du moteur inclut les nœuds débordants
        lignes.append(f"Regards débordants : {n_inondes if n_inondes is not None else '—'} — "
                      f"regards en charge (débordements inclus) : {n_charge if n_charge is not None else '—'}")
    return lignes


def _generer_carte_reseau_png(simulation_data: Dict[str, Any]) -> Optional[bytes]:
    """
    Génère la cartographie PNG du bassin simulé, colorée selon les résultats
    SWMM (regards et conduites), avec légende, flèche du nord et échelle.

    Retourne None si le modèle .inp simulé ne contient aucune géométrie.
    """
    geo: GeometrieCarte = geometrie_depuis_inp(simulation_data.get("inp_content") or "")
    if geo.vide:
        return None
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.collections import LineCollection
        from matplotlib.lines import Line2D
        from matplotlib.patches import Patch, Polygon
    except Exception:
        return None

    res_noeuds = indexer_resultats(simulation_data.get("node_results"), "node", "node_id")
    res_conduites = indexer_resultats(simulation_data.get("conduit_results"), "link_id", "conduit")

    points = list(geo.noeuds.values()) + [p for poly in geo.polygones.values() for p in poly]
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    emprise_d = (min(xs), min(ys), max(xs), max(ys))
    span_x_d, span_y_d = max(emprise_d[2] - emprise_d[0], 1.0), max(emprise_d[3] - emprise_d[1], 1.0)
    # Rotation 90° (sans déformation) d'un bassin nettement plus haut que large :
    # la carte occupe alors toute la largeur de la page paysage.
    rotation_90 = span_y_d > 1.15 * span_x_d

    fig, ax = plt.subplots(figsize=(11.5, 6.8), dpi=200)
    fig.patch.set_facecolor("white")
    ax.set_facecolor("#f8fafc")

    for contour in geo.polygones.values():
        if len(contour) >= 3:
            ax.add_patch(Polygon([_pivoter(p, rotation_90) for p in contour], closed=True,
                                 facecolor="#dbeafe", edgecolor="#93c5fd", lw=0.5,
                                 alpha=0.55, zorder=1))

    # Conduites : une collection par statut (ordre croissant de gravité)
    effectifs_c: Counter = Counter()
    groupes: Dict[Optional[str], List[List[Tuple[float, float]]]] = {}
    for lid, trace in geo.liens.items():
        statut = statut_conduite(res_conduites.get(lid, {}))
        effectifs_c[statut] += 1
        groupes.setdefault(statut, []).append([_pivoter(p, rotation_90) for p in trace])
    for statut in sorted(groupes, key=lambda s: -1 if s is None else STATUTS_CONDUITES[s][2]):
        couleur = COULEUR_SANS_RESULTAT if statut is None else STATUTS_CONDUITES[statut][0]
        largeur = 1.4 if statut in (None, "normal") else 2.6
        ax.add_collection(LineCollection(groupes[statut], colors=couleur, linewidths=largeur,
                                         capstyle="round", zorder=2 + (STATUTS_CONDUITES[statut][2] if statut else 0) / 10))

    # Regards (exutoires à part, en triangle)
    effectifs_n: Counter = Counter()
    par_statut: Dict[Optional[str], List[Tuple[float, float]]] = {}
    exutoires = []
    for nid, pt in geo.noeuds.items():
        if nid in geo.exutoires:
            exutoires.append(_pivoter(pt, rotation_90))
            continue
        statut = statut_noeud(res_noeuds.get(nid, {}))
        effectifs_n[statut] += 1
        par_statut.setdefault(statut, []).append(_pivoter(pt, rotation_90))
    tailles = {"flooded": 70, "surcharged": 42}
    for statut in sorted(par_statut, key=lambda s: -1 if s is None else STATUTS_NOEUDS[s][2]):
        pts = par_statut[statut]
        couleur = COULEUR_SANS_RESULTAT if statut is None else STATUTS_NOEUDS[statut][0]
        ax.scatter([p[0] for p in pts], [p[1] for p in pts], c=couleur, s=tailles.get(statut, 22),
                   edgecolors="white", linewidths=0.9, zorder=4)
    if exutoires:
        ax.scatter([p[0] for p in exutoires], [p[1] for p in exutoires], c=_COULEUR_EXUTOIRE,
                   marker="v", s=110, edgecolors="white", linewidths=1.0, zorder=5)

    ax.set_aspect("equal")
    ax.axis("off")
    ax.autoscale_view()
    xmin, xmax = ax.get_xlim()
    ymin, ymax = ax.get_ylim()
    sx, sy = max(xmax - xmin, 1.0), max(ymax - ymin, 1.0)
    # Marges réduites : encadré et légende sont placés sous la carte
    xmin, xmax = xmin - 0.06 * sx, xmax + 0.06 * sx
    ymin, ymax = ymin - 0.10 * sy, ymax + 0.12 * sy
    # Cadre au format de la page paysage : on élargit la dimension courte
    # (plus de fond de carte) plutôt que de laisser des bandes blanches.
    largeur, hauteur = xmax - xmin, ymax - ymin
    if largeur / hauteur < _RATIO_CADRE:
        delta = (_RATIO_CADRE * hauteur - largeur) / 2
        xmin, xmax = xmin - delta, xmax + delta
    else:
        delta = (largeur / _RATIO_CADRE - hauteur) / 2
        ymin, ymax = ymin - delta, ymax + delta
    ax.set_xlim(xmin, xmax)
    ax.set_ylim(ymin, ymax)

    crs = crs_du_gpkg(simulation_data.get("source_gpkg")
                      or (simulation_data.get("meta") or {}).get("source_gpkg"))
    # Emprise du fond = cadre final, ramené au CRS d'origine si pivoté
    # ((x', y') = (y, -x)  ⇒  x = -y', y = x').
    emprise_fond = (-ymax, xmin, -ymin, xmax) if rotation_90 else (xmin, ymin, xmax, ymax)
    attribution = _ajouter_fond_de_carte(ax, plt, crs, rotation_90, emprise_fond) if crs else None
    if attribution:
        ax.text(0.995, 0.008, attribution, transform=ax.transAxes,
                ha="right", va="bottom", fontsize=6, color="#6b7280", zorder=7)

    _tracer_fleche_nord(ax, rotation_90)
    _tracer_echelle(ax)
    lignes = _lignes_parametres(simulation_data)
    if lignes:
        # Sous la carte, à droite de la légende : ne masque jamais le réseau
        ax.text(1.0, -0.015, "\n".join(lignes), transform=ax.transAxes, fontsize=7.5, va="top",
                ha="right", multialignment="left", linespacing=1.4, color="#1a1a1a", zorder=7,
                bbox=dict(boxstyle="round,pad=0.35", facecolor="white",
                          edgecolor=_COULEUR_NAVY, alpha=0.92, linewidth=1.0))

    # Légende : uniquement les statuts présents, avec leurs effectifs
    legende = []
    for statut, (couleur, libelle, _o) in sorted(STATUTS_NOEUDS.items(), key=lambda kv: kv[1][2]):
        if effectifs_n.get(statut):
            legende.append(Line2D([0], [0], marker="o", color="w", markerfacecolor=couleur,
                                  markersize=8, label=f"Regard — {libelle} ({effectifs_n[statut]})"))
    if exutoires:
        legende.append(Line2D([0], [0], marker="v", color="w", markerfacecolor=_COULEUR_EXUTOIRE,
                              markersize=9, label=f"Exutoire ({len(exutoires)})"))
    for statut, (couleur, libelle, _o) in sorted(STATUTS_CONDUITES.items(), key=lambda kv: kv[1][2]):
        if effectifs_c.get(statut):
            legende.append(Line2D([0], [0], color=couleur, lw=2.4,
                                  label=f"Conduite — {libelle} ({effectifs_c[statut]})"))
    if effectifs_n.get(None) or effectifs_c.get(None):
        legende.append(Line2D([0], [0], color=COULEUR_SANS_RESULTAT, lw=2,
                              label="Sans résultat SWMM"))
    if geo.polygones:
        legende.append(Patch(facecolor="#dbeafe", edgecolor="#93c5fd",
                             label=f"Sous-bassin versant ({len(geo.polygones)})"))
    ax.legend(handles=legende, loc="upper left", bbox_to_anchor=(0.0, -0.015),
              ncol=2, fontsize=7.5, frameon=True, framealpha=0.95,
              edgecolor="#cbd5e1", fancybox=False, title="Légende",
              title_fontsize=8.5)

    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return buf.getvalue()
