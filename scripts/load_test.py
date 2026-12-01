#!/usr/bin/env python
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-01
Date de modification : 2026-12-01
Objet : Test de charge de base (P1-62) — 20 utilisateurs simultanes
        (navigation, qualite, simulations) ; releve p50/p95/p99 et taux
        d'erreur. Usage :
            .venv\\Scripts\\python scripts\\load_test.py \
                --workers http://127.0.0.1:5011 http://127.0.0.1:5012 \
                --duration 60 --users 20 --simulations 2
================================================================================
"""

import argparse
import json
import random
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api.core.auth import create_access_token  # noqa: E402

USER_ID = "b4a04720-9c49-4267-ad7c-f837e0b83711"
USER_EMAIL = "kelloucheaeh@gmail.com"
ORG_ID = "a66e32ad-f32b-4529-acc3-7a6026eb5a8a"
PROJECT_ID = "e05fae32-c544-4380-9db9-8915f4cecfdb"

# Scenario de lecture : (chemin, poids) — layers est volontairement rare
# (reponse GeoJSON lourde ~5 s).
LECTURES = [
    ("/api/v1/auth/me", 3),
    ("/api/v1/clusters/status", 3),
    ("/api/v1/clusters/manual-basin", 2),
    ("/api/v1/qualite/config", 3),
    ("/api/v1/simulations/latest", 2),
    ("/api/v1/network/datasets", 1),
    ("/api/v1/layers", 1),
]

_latences = []
_latences_verrou = threading.Lock()
_erreurs = []
_erreurs_verrou = threading.Lock()
_compteur = {"n": 0}
_compteur_verrou = threading.Lock()


def _pool_lectures():
    pool = []
    for path, poids in LECTURES:
        pool.extend([path] * poids)
    return pool


def _req(base, method, path, token, body=None, timeout=120):
    url = f"{base}{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("X-Organization-Id", ORG_ID)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            r.read()
            return r.status, time.monotonic() - t0
    except urllib.error.HTTPError as e:
        e.read()
        return e.code, time.monotonic() - t0
    except Exception:
        return 0, time.monotonic() - t0


def _enregistrer(st, duree):
    with _latences_verrou:
        _latences.append(duree)
    if st >= 400 or st == 0:
        with _erreurs_verrou:
            _erreurs.append(st)
    with _compteur_verrou:
        _compteur["n"] += 1


def _lecteur(worker, token, pool, fin):
    while time.monotonic() < fin:
        path = random.choice(pool)
        st, duree = _req(worker, "GET", path, token)
        _enregistrer(st, duree)


def _simulateur(worker, token, cluster_id, projet_id):
    payload = {
        "cluster_id": cluster_id,
        "project_id": projet_id,
        "scenario_key": "pluie_decennale",
        "duree_heures": 4.0,
        "pas_routage_sec": 5,
        "pente_moyenne_pct": 1.0,
        "buffer_m": 35.0,
        "valider_raccordement": True,
        "typologie_sol": "habitat_mixte",
        "imperv_pct": 65.0,
        "station_id": "chlef_anrh_siege",
        "dwf_compatibles_seulement": True,
    }
    st, duree = _req(worker, "POST", "/api/v1/simulations/run", token,
                     payload, timeout=600)
    _enregistrer(st, duree)
    print(f"  [simulation] worker={worker} -> HTTP {st} en {duree:.1f}s")


def _trouver_cluster(token, base):
    st, rep = None, None
    req = urllib.request.Request(f"{base}/api/v1/clusters",
                                 headers={"Authorization": f"Bearer {token}",
                                          "X-Organization-Id": ORG_ID})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            rep = json.loads(r.read())
    except Exception:
        return None
    items = rep.get("clusters") or rep.get("items") or rep or []
    if isinstance(items, dict):
        items = items.get("clusters", [])
    for c in items:
        cid = c.get("id") if isinstance(c, dict) else None
        if cid is not None:
            return cid
    return None


def _pourcentile(vals, p):
    if not vals:
        return 0.0
    vals = sorted(vals)
    k = max(0, min(len(vals) - 1, int(round(p / 100 * (len(vals) - 1)))))
    return vals[k]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", nargs="+", required=True)
    ap.add_argument("--duration", type=float, default=60.0)
    ap.add_argument("--users", type=int, default=20)
    ap.add_argument("--simulations", type=int, default=2)
    ap.add_argument("--project-id", default=PROJECT_ID)
    args = ap.parse_args()

    token = create_access_token(
        {"sub": USER_ID, "email": USER_EMAIL, "org_id": ORG_ID,
         "role": "owner"}
    )
    pool = _pool_lectures()
    n_lecteurs = args.users - args.simulations
    print(f"Charge : {n_lecteurs} lecteurs + {args.simulations} simulations "
          f"pendant {args.duration:.0f}s sur {len(args.workers)} worker(s)\n")

    cluster_id = _trouver_cluster(token, args.workers[0])
    if cluster_id is None:
        print("AVERTISSEMENT : aucun cluster trouve — simulations ignorées.")

    fin = time.monotonic() + args.duration
    with ThreadPoolExecutor(max_workers=args.users) as ex:
        for i in range(n_lecteurs):
            ex.submit(_lecteur, args.workers[i % len(args.workers)],
                      token, pool, fin)
        for i in range(args.simulations):
            if cluster_id is not None:
                ex.submit(_simulateur,
                          args.workers[(n_lecteurs + i) % len(args.workers)],
                          token, cluster_id, args.project_id)

    # Esperer la fin des simulations eventuellement plus longues
    time.sleep(2)

    n = _compteur["n"]
    taux_erreur = (len(_erreurs) / n * 100) if n else 100.0
    print("\n=== RESULTATS ===")
    print(f"Requetes : {n}")
    print(f"Erreurs (HTTP>=400 ou reseau) : {len(_erreurs)} "
          f"({taux_erreur:.2f} %)")
    if _latences:
        print(f"Latence p50 : {_pourcentile(_latences, 50):.3f}s")
        print(f"Latence p95 : {_pourcentile(_latences, 95):.3f}s")
        print(f"Latence p99 : {_pourcentile(_latences, 99):.3f}s")
        print(f"Latence max : {max(_latences):.3f}s")
    return 0 if taux_erreur < 5.0 else 1


if __name__ == "__main__":
    sys.exit(main())
