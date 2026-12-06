#!/usr/bin/env python3
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-06
Date de modification : 2026-12-06
Objet : P2-02 — Métriques de détection contre la vérité terrain :
        précision, rappel et F1 par catégorie d'anomalie.
================================================================================

Compare le rapport `/api/v1/qualite/analyse` (JSON) au fichier de vérité
terrain (`tests/data/verite_terrain/`) :

- ``anomalie_reelle`` présente dans le rapport -> TP ; absente -> FN ;
- ``faux_positif`` présent dans le rapport -> FP ; absent -> négatif
  correctement ignoré (hors précision/rappel, décompté à part) ;
- ``a_verifier`` : exclu des métriques officielles ;
- ``source == "consensus"`` : pseudo-labels rapportés à part, jamais
  dans les scores officiels.

Appariement : ``cle_anomalie`` prioritaire, sinon composite
``id_conduite|id_amont|id_aval|categorie``.

Usage :
    python scripts/metriques_verite_terrain.py --analyse rapport.json
    python scripts/metriques_verite_terrain.py --analyse rapport.json \
        --gate 0.80 0.70     # échoue si une catégorie dépassant le
                             # minimum de labels est sous les seuils
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

CATEGORIES_EXCLUES = {"donnees_manquantes"}
VERDICTS_OFFICIELS = {"anomalie_reelle", "faux_positif"}
MIN_LABELS_CATEGORIE = 5


def _clés_anomalie(a: dict, categorie: str) -> set:
    """Toutes les clés d'appariement d'une anomalie détectée."""
    cles = set()
    if a.get("cle_anomalie"):
        cles.add(a["cle_anomalie"])
    composite = "|".join(str(a.get(k) or "") for k in
                         ("id_conduite", "id_amont", "id_aval"))
    cles.add(f"{composite}|{categorie}")
    return cles


def _clés_label(e: dict, categorie: str = None) -> set:
    categorie = categorie if categorie is not None else e.get("categorie", "")
    cles = set()
    if e.get("cle_anomalie"):
        cles.add(e["cle_anomalie"])
    composite = "|".join(str(e.get(k) or "") for k in
                         ("id_conduite", "id_amont", "id_aval"))
    cles.add(f"{composite}|{categorie}")
    return cles


def indexer_anomalies(anomalies: dict) -> dict:
    """Indexe les anomalies détectées : clé d'appariement -> catégorie."""
    index = {}
    for categorie, items in anomalies.items():
        if categorie in CATEGORIES_EXCLUES or not isinstance(items, list):
            continue
        for a in items:
            for cle in _clés_anomalie(a, categorie):
                index[cle] = categorie
    return index


def _resoudre_categorie(label: dict, cles_du_label: set,
                        index_anomalies: dict) -> str:
    """Catégorie du label : explicite, sinon déduite de l'anomalie
    détectée correspondante (labels exportés du cockpit sans catégorie),
    sinon 'inconnue'."""
    if label.get("categorie"):
        return label["categorie"]
    for cle in cles_du_label:
        if cle in index_anomalies:
            return index_anomalies[cle]
    return "inconnue"


def _vide() -> dict:
    return {"tp": 0, "fp": 0, "fn": 0, "negatifs_ok": 0, "a_verifier": 0}


def _scores(c: dict):
    precision = c["tp"] / (c["tp"] + c["fp"]) if (c["tp"] + c["fp"]) else None
    rappel = c["tp"] / (c["tp"] + c["fn"]) if (c["tp"] + c["fn"]) else None
    f1 = (2 * precision * rappel / (precision + rappel)
          if precision is not None and rappel is not None
          and (precision + rappel) else None)
    return {**c, "precision": precision, "rappel": rappel, "f1": f1}


def calculer_metriques(analyse: dict, verite: dict) -> dict:
    index_anomalies = indexer_anomalies(analyse.get("anomalies") or {})

    officiel = defaultdict(_vide)
    consensus = defaultdict(_vide)
    global_officiel = _vide()
    global_consensus = _vide()

    for label in verite.get("entrees", []):
        cles_brutes = _clés_label(label)
        categorie = _resoudre_categorie(label, cles_brutes, index_anomalies)
        # Recalcule les clés avec la catégorie résolue (composite).
        cles_label = _clés_label(label, categorie) if not label.get("categorie") \
            else cles_brutes
        verdict = label.get("verdict", "a_verifier")
        par_cat = consensus if label.get("source") == "consensus" else officiel
        par_glob = global_consensus if label.get("source") == "consensus" else global_officiel

        if verdict == "a_verifier":
            par_cat[categorie]["a_verifier"] += 1
            par_glob["a_verifier"] += 1
            continue
        if verdict not in VERDICTS_OFFICIELS:
            continue

        present = bool(cles_label & set(index_anomalies))
        if verdict == "anomalie_reelle":
            par_cat[categorie]["tp" if present else "fn"] += 1
            par_glob["tp" if present else "fn"] += 1
        else:  # faux_positif
            if present:
                par_cat[categorie]["fp"] += 1
                par_glob["fp"] += 1
            else:
                par_cat[categorie]["negatifs_ok"] += 1
                par_glob["negatifs_ok"] += 1

    return {
        "par_categorie": {cat: _scores(c) for cat, c in sorted(officiel.items())},
        "global": _scores(global_officiel),
        "consensus": {cat: _scores(c) for cat, c in sorted(consensus.items())},
        "nb_labels_officiels": sum(
            sum(c[k] for k in ("tp", "fp", "fn")) for c in officiel.values()),
    }


def _fmt(x):
    return "—" if x is None else f"{x:.3f}"


def afficher(resultats: dict) -> None:
    print(f"{'catégorie':38} {'P':>7} {'R':>7} {'F1':>7} {'TP':>4} {'FP':>4} {'FN':>4} {'à_vrf':>6}")
    for cat, s in resultats["par_categorie"].items():
        print(f"{cat:38} {_fmt(s['precision']):>7} {_fmt(s['rappel']):>7} "
              f"{_fmt(s['f1']):>7} {s['tp']:>4} {s['fp']:>4} {s['fn']:>4} "
              f"{s['a_verifier']:>6}")
    g = resultats["global"]
    print(f"{'GLOBAL':38} {_fmt(g['precision']):>7} {_fmt(g['rappel']):>7} "
          f"{_fmt(g['f1']):>7} {g['tp']:>4} {g['fp']:>4} {g['fn']:>4} "
          f"{g['a_verifier']:>6}")
    if resultats["consensus"]:
        print("\n(consensus — pseudo-labels, hors métriques officielles)")
        for cat, s in resultats["consensus"].items():
            print(f"  {cat:36} P={_fmt(s['precision'])} R={_fmt(s['rappel'])}")


def evaluer_gate(resultats: dict, seuil_p: float, seuil_r: float) -> int:
    """Échoue si une catégorie suffisamment labellisée est sous les seuils."""
    echecs = []
    for cat, s in resultats["par_categorie"].items():
        nb_labels = s["tp"] + s["fp"] + s["fn"]
        if nb_labels < MIN_LABELS_CATEGORIE:
            continue  # données insuffisantes : pas de verdict
        if (s["precision"] is not None and s["precision"] < seuil_p) or \
           (s["rappel"] is not None and s["rappel"] < seuil_r):
            echecs.append(cat)
    if echecs:
        print(f"\n[GATE] ÉCHEC — catégories sous les seuils "
              f"(P>={seuil_p}, R>={seuil_r}) : {', '.join(echecs)}")
        return 1
    print(f"\n[GATE] OK — seuils P>={seuil_p}, R>={seuil_r} tenus "
          f"sur les catégories assez labellisées.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--analyse", required=True, type=Path,
                    help="JSON du rapport /api/v1/qualite/analyse")
    ap.add_argument("--verite", type=Path,
                    default=Path("tests/data/verite_terrain/verite_terrain.ville.json"))
    ap.add_argument("--gate", nargs=2, type=float, metavar=("SEUIL_P", "SEUIL_R"),
                    help="Seuils de précision/rappel — code de sortie 1 si non tenus")
    ap.add_argument("--json", action="store_true", help="Sortie JSON complète")
    args = ap.parse_args()

    analyse = json.loads(args.analyse.read_text(encoding="utf-8"))
    verite = json.loads(args.verite.read_text(encoding="utf-8"))
    resultats = calculer_metriques(analyse, verite)

    if args.json:
        print(json.dumps(resultats, ensure_ascii=False, indent=2, default=str))
    else:
        afficher(resultats)

    if args.gate:
        return evaluer_gate(resultats, args.gate[0], args.gate[1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
