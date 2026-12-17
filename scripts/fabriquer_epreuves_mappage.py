"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-16
Date de modification : 2026-12-16
Objet : Fabrique les fichiers d'épreuve du mappage des couches (P2-44) dans
        data/epreuves_mappage/ à partir du fichier ville du dépôt
        (tests/data/network_Assainissement_Ville.gpkg) : A (noms neutres),
        B (tous les pièges cumulés), C (piège du quota Démo). Sous-réseau réel
        du bassin amont de l'exutoire RJ17 ; attributs et géométries d'origine,
        aucune valeur inventée. Voir data/epreuves_mappage/LISEZMOI.md.
        Usage : python scripts/fabriquer_epreuves_mappage.py [source] [sortie]
================================================================================
"""
import os
import sys
import warnings
from pathlib import Path

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

import geopandas as gpd  # noqa: E402
import networkx as nx  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import pyogrio  # noqa: E402

warnings.filterwarnings("ignore")
RACINE = Path(__file__).resolve().parent.parent
SRC = sys.argv[1] if len(sys.argv) > 1 else str(RACINE / "tests" / "data" / "network_Assainissement_Ville.gpkg")
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else RACINE / "data" / "epreuves_mappage"
OUT.mkdir(parents=True, exist_ok=True)
EXUTOIRE = "RJ17"
TAMPON = 50.0
CRS = "EPSG:32631"

couches = pyogrio.list_layers(SRC).tolist()
spatiales = [n for n, g in couches if g is not None]
techniques = [n for n, g in couches if g is None]


def nom(prefixe, vide=None):
    for n in spatiales:
        if n.lower().startswith(prefixe.lower()):
            if vide is None or (pyogrio.read_info(SRC, layer=n)["features"] == 0) == vide:
                return n
    raise KeyError(prefixe)


def code_norm(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


lire = lambda n: gpd.read_file(SRC, layer=n)  # noqa: E731
reg, can, rej = lire(nom("Regards")), lire(nom("Canalisations")), lire(nom("Rejets"))
ouv, sta, step = lire(nom("Ouvrages")), lire(nom("Station")), lire(nom("STEP"))
oueds = lire(nom("Oueds"))
desaff = lire("canalisations désaffecté")
vides = {"oueds__chaabats": lire("oueds__chaabats"), "canalisations désaffectée": lire("canalisations désaffectée")}

# 1. Sous-réseau : bassin amont de l'exutoire réel EXUTOIRE.
g = nx.DiGraph()
ok = can.dropna(subset=["ID_AMONT", "ID_AVAL"])
for a, b in zip(ok["ID_AMONT"].astype(str), ok["ID_AVAL"].astype(str), strict=True):
    g.add_edge(a, b)
noeuds = nx.ancestors(g, EXUTOIRE) | {EXUTOIRE}
reg["_code"] = reg["Code"].map(code_norm)
reg_s = reg[reg["_code"].isin(noeuds)].drop(columns="_code")
can_s = can[can["ID_AMONT"].astype(str).isin(noeuds) & can["ID_AVAL"].astype(str).isin(noeuds)]
emprise = pd.concat([reg_s.geometry, can_s.geometry]).union_all().convex_hull.buffer(TAMPON)
dans = lambda gdf: gdf[gdf.intersects(emprise)]  # noqa: E731
rej_s = rej[rej["CODE"].astype(str).isin(noeuds) | rej.intersects(emprise)]
ouv_s, sta_s, step_s, oueds_s = dans(ouv), dans(sta), dans(step), dans(oueds)
log_tables = {t: pyogrio.read_dataframe(SRC, layer=t, read_geometry=False) for t in techniques}

print(f"Sous-réseau {EXUTOIRE} : regards {len(reg_s)}, canalisations {len(can_s)}, rejets {len(rej_s)}, "
      f"ouvrages {len(ouv_s)}, stations {len(sta_s)}, STEP {len(step_s)}, oueds {len(oueds_s)}, "
      f"désaffectées {len(desaff)} (toutes conservées)")


def ecrire(chemin, ordre):
    if chemin.exists():
        chemin.unlink()
    for nom_couche, gdf in ordre:
        df = log_tables[nom_couche] if gdf is None else gdf
        # Attribut « fid » d'origine conservé : clé primaire GPKG sous un autre nom.
        opts = {"FID": "fid_pk"} if "fid" in df.columns else {}
        # gdf None : table technique sans géométrie (journal d'édition QGIS).
        pyogrio.write_dataframe(df, chemin, layer=nom_couche, driver="GPKG", layer_options=opts)


logs = [(t, None) for t in techniques]

# A. Noms neutres seulement, colonnes intactes, ordre mélangé.
A = {"Calque_P1": reg_s, "Calque_L1": can_s, "Calque_P2": rej_s, "Calque_P3": ouv_s, "Calque_P4": sta_s,
     "Calque_P5": step_s, "Calque_L2": oueds_s, "Calque_L3": desaff,
     "Calque_L4": vides["oueds__chaabats"], "Calque_L5": vides["canalisations désaffectée"]}
ordre_a = ["Calque_L2", "Calque_P3", "Calque_L1", "Calque_P5", "Calque_L4", "Calque_P1"]
ordre_a += [k for k in A if k not in ordre_a]
ecrire(OUT / "A_couches_anonymes.gpkg", [(k, A[k]) for k in ordre_a[:6]] + logs + [(k, A[k]) for k in ordre_a[6:]])

# B. Tous les pièges cumulés.
# Pas de 3D : aucune cote mesurée (COTTN, COORDZ vides) ; une Z inventée est exclue.
reg_b = reg_s.rename(columns={"Code": "IDENT"})
can_b = can_s.rename(columns={"ID_AMONT": "N_DEB", "ID_AVAL": "N_FIN"})
leurre = reg_s.sort_values("Code").head(300)
poly = gpd.GeoDataFrame({"Commentaire": ["emprise"]}, geometry=[emprise], crs=CRS)
B = [("collecteurs_2019", reg_b), ("regards_lineaires", can_b), ("Station Nord", rej_s),
     ("Réseau EU (copie) l'été-2024", ouv_s), ("Calque P4", sta_s), ("Calque_P5", step_s),
     ("regards", leurre), ("Calque_L2", oueds_s), ("Calque_L3", desaff), ("Calque_Z1", poly),
     ("Calque_L4", vides["oueds__chaabats"]), ("Calque_L5", vides["canalisations désaffectée"])]
ecrire(OUT / "B_difficulte_maximale.gpkg", list(reversed(B + logs)))
print(f"B : leurre {len(leurre)}")

# C. Piège quota : leurre de points neutre > 2 000.
pts = []
for geom in oueds.geometry:
    longueur = geom.length
    for d in np.arange(0, longueur, 25.0):
        pts.append(geom.interpolate(d))
leurre_c = gpd.GeoDataFrame({"rang": range(len(pts))}, geometry=pts, crs=CRS)
ecrire(OUT / "C_piege_quota.gpkg", [("Calque_P1", reg_s), ("Calque_L1", can_s), ("Calque_P9", leurre_c)])
print(f"C : leurre de points {len(leurre_c)}")
