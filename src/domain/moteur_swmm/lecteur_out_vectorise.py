"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-10
Date de modification : 2026-12-10
Objet : P3-31 — lecture vectorisée (numpy) des résultats du fichier binaire
        SWMM 5.x .out, en une seule passe, au lieu d'un appel
        get_node_series / get_link_series par objet et par attribut
================================================================================

Pourquoi : `pyswmm.Output.node_series` relit le fichier période par période
pour UNE série (≈ 11 ms par appel). L'extracteur de séries temporelles en
faisait ≈ 1 500 sur un bassin de 361 nœuds : 5 s pour 4 h simulées, 22 s
pour 24 h — plus que le calcul SWMM lui-même.

Format lu (EPA SWMM 5.x, « binary output file ») :
  - épilogue (6 × int32 en fin de fichier) : position des ID, position des
    propriétés, position des résultats, nombre de périodes, code d'erreur,
    nombre magique ;
  - section propriétés puis variables de rapport (comptes + codes), date de
    début (float64) et pas de rapport (int32) — doit s'achever exactement à
    la position des résultats ;
  - une période = date (float64) puis float32 : sous-bassins × variables,
    nœuds × variables, liens × variables, variables système.

Invariance : les valeurs sont les mêmes float32 que celles servies par le
toolkit SWMM (converties en float Python à l'identique). Toute incohérence
de structure lève `FormatOutInattendu` : l'appelant revient alors au chemin
pyswmm historique, jamais à une valeur approximative.
"""

import struct
from pathlib import Path
from typing import Any, Dict

import numpy as np

NOMBRE_MAGIQUE_SWMM = 516114522
_TAILLE_EPILOGUE = 6 * 4


class FormatOutInattendu(ValueError):
    """Structure du fichier .out non conforme au format attendu."""


def _lire_int32(buf: bytes, pos: int) -> int:
    return struct.unpack_from("<i", buf, pos)[0]


def lire_resultats_out(out_path: str) -> Dict[str, Any]:
    """Charge tous les résultats du .out en tableaux numpy (float32).

    Retourne {"noeuds": array[période, nœud, variable],
              "liens": array[période, lien, variable],
              "n_periodes": int}.
    """
    chemin = Path(out_path)
    taille = chemin.stat().st_size
    with open(chemin, "rb") as f:
        entete = f.read(7 * 4)
        if len(entete) < 28:
            raise FormatOutInattendu("en-tête tronqué")
        magique, _version, _unites, n_sub, n_noeuds, n_liens, _n_pol = struct.unpack("<7i", entete)
        if magique != NOMBRE_MAGIQUE_SWMM:
            raise FormatOutInattendu("nombre magique d'en-tête invalide")
        f.seek(taille - _TAILLE_EPILOGUE)
        _pos_id, pos_props, pos_resultats, n_periodes, code_erreur, magique_fin = struct.unpack(
            "<6i", f.read(_TAILLE_EPILOGUE))
        if magique_fin != NOMBRE_MAGIQUE_SWMM:
            raise FormatOutInattendu("nombre magique d'épilogue invalide")
        if code_erreur != 0 or n_periodes <= 0:
            raise FormatOutInattendu(f"run en erreur ({code_erreur}) ou sans période")
        if not 0 < pos_props < pos_resultats < taille:
            raise FormatOutInattendu("positions de sections incohérentes")
        f.seek(pos_props)
        meta = f.read(pos_resultats - pos_props)

    # Propriétés des objets (sous-bassins, nœuds, liens) : compte, codes, valeurs.
    pos = 0
    for n_objets in (n_sub, n_noeuds, n_liens):
        n_props = _lire_int32(meta, pos)
        pos += 4 + 4 * n_props + 4 * n_props * n_objets
    # Variables de rapport : compte puis codes, pour chaque catégorie.
    n_vars = []
    for _categorie in range(4):  # sous-bassins, nœuds, liens, système
        n = _lire_int32(meta, pos)
        if n < 0:
            raise FormatOutInattendu("nombre de variables négatif")
        n_vars.append(n)
        pos += 4 + 4 * n
    pos += 8 + 4  # date de début (float64) + pas de rapport (int32)
    if pos != len(meta):
        raise FormatOutInattendu("la section des variables ne s'achève pas au début des résultats")

    n_var_sub, n_var_noeud, n_var_lien, n_var_sys = n_vars
    type_periode = np.dtype([
        ("date", "<f8"),
        ("sous_bassins", "<f4", (n_sub, n_var_sub)),
        ("noeuds", "<f4", (n_noeuds, n_var_noeud)),
        ("liens", "<f4", (n_liens, n_var_lien)),
        ("systeme", "<f4", (n_var_sys,)),
    ])
    if pos_resultats + n_periodes * type_periode.itemsize + _TAILLE_EPILOGUE != taille:
        raise FormatOutInattendu("taille de fichier incompatible avec le nombre de périodes")

    periodes = np.fromfile(chemin, dtype=type_periode, count=n_periodes, offset=pos_resultats)
    if periodes.shape[0] != n_periodes:
        raise FormatOutInattendu("lecture des périodes incomplète")
    return {"noeuds": periodes["noeuds"], "liens": periodes["liens"], "n_periodes": n_periodes}


class SeriesOutVectorisees:
    """Accès aux séries d'un .out avec la sémantique de `pyswmm.Output`.

    `node_series` / `link_series` renvoient {datetime: float} sur toutes les
    périodes, comme pyswmm ; `nodes` / `links` sont les dictionnaires
    {identifiant: index} de l'objet `Output` d'origine.
    """

    def __init__(self, out, out_path: str):
        self._out = out
        self.times = out.times
        self.nodes = out.nodes
        self.links = out.links
        donnees = lire_resultats_out(out_path)
        if donnees["n_periodes"] != len(self.times):
            raise FormatOutInattendu("nombre de périodes différent de celui de pyswmm")
        if donnees["noeuds"].shape[1] != len(self.nodes) or donnees["liens"].shape[1] != len(self.links):
            raise FormatOutInattendu("nombre d'objets différent de celui de pyswmm")
        self._noeuds = donnees["noeuds"]
        self._liens = donnees["liens"]

    def _serie(self, tableau, index_objet: int, attribut) -> Dict[Any, float]:
        valeurs = tableau[:, index_objet, int(getattr(attribut, "value", attribut))].tolist()
        return dict(zip(self.times, valeurs, strict=True))

    def node_series(self, nid: str, attribut) -> Dict[Any, float]:
        return self._serie(self._noeuds, self.nodes[nid], attribut)

    def link_series(self, lid: str, attribut) -> Dict[Any, float]:
        return self._serie(self._liens, self.links[lid], attribut)
