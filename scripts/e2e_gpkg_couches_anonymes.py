"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-16
Date de modification : 2026-12-16
Objet : P2-44 (M6) : fabrique, pour le test e2e de la fenêtre « Configuration
        des couches GPKG », une copie du GPKG du Golden Master dont les
        couches portent des noms anonymes (layer_0, layer_1, ...). Le fichier
        est écrit à l'emplacement demandé (dossier temporaire du test) :
        aucun GPKG n'est ajouté au dépôt.
        Usage : python scripts/e2e_gpkg_couches_anonymes.py <sortie.gpkg>
================================================================================
"""
import sys
from pathlib import Path

import geopandas as gpd
import pyogrio

SOURCE = Path(__file__).resolve().parents[1] / "tests" / "data" / "golden_dataset" / "golden_network.gpkg"


def fabriquer(sortie: Path) -> list:
    """Écrit `sortie` (couches renommées dans l'ordre du catalogue) ; renvoie
    la correspondance [(nom d'origine, nom anonyme)]."""
    sortie.parent.mkdir(parents=True, exist_ok=True)
    if sortie.exists():
        sortie.unlink()
    correspondance = []
    for i, (nom, _geom) in enumerate(pyogrio.list_layers(str(SOURCE)).tolist()):
        anonyme = f"layer_{i}"
        gpd.read_file(SOURCE, layer=nom).to_file(sortie, layer=anonyme, driver="GPKG")
        correspondance.append((str(nom), anonyme))
    return correspondance


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage : python scripts/e2e_gpkg_couches_anonymes.py <sortie.gpkg>")
    for origine, anonyme in fabriquer(Path(sys.argv[1])):
        print(f"{origine} : {anonyme}")
