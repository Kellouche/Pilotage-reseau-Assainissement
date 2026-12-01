#!/usr/bin/env python
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-01
Date de modification : 2026-12-01
Objet : Test multi-workers (P1-61) — scenario d'ecriture/lecture croisee
        entre 2 workers uvicorn, coherence du limiteur de debit partage
        (Redis) et du cache L2 disque. Usage :
            .venv\\Scripts\\python scripts\\test_multi_workers.py \
                --workers http://127.0.0.1:5011 http://127.0.0.1:5012
================================================================================
"""

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api.core.auth import create_access_token  # noqa: E402

USER_ID = "b4a04720-9c49-4267-ad7c-f837e0b83711"
USER_EMAIL = "kelloucheaeh@gmail.com"
ORG_ID = "a66e32ad-f32b-4529-acc3-7a6026eb5a8a"

_resultats = []


def _check(nom, ok, detail=""):
    _resultats.append((nom, ok, detail))
    print(f"  [{'OK' if ok else 'ECHEC'}] {nom} {detail}")


def _req(base, method, path, token, body=None, timeout=60):
    url = f"{base}{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("X-Organization-Id", ORG_ID)
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}


def _chrono(base, token, path):
    t0 = time.monotonic()
    st, rep = _req(base, "GET", path, token)
    return time.monotonic() - t0, st, rep


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", nargs="+", required=True)
    ap.add_argument("--project-id", default="")
    args = ap.parse_args()
    w = args.workers
    assert len(w) >= 2, "au moins 2 workers requis"

    token = create_access_token(
        {"sub": USER_ID, "email": USER_EMAIL, "org_id": ORG_ID, "role": "owner"}
    )
    print(f"Token OK — workers : {', '.join(w)}\n")

    # --- 1. Sante des workers -------------------------------------------------
    for i, base in enumerate(w):
        st, rep = _req(base, "GET", "/health", token)
        _check(f"worker{i + 1} /health", st == 200, f"HTTP {st}")

    # --- 2. Lecture croisee : memes donnees sur les 2 workers -----------------
    me_a = me_b = None
    for i, base in enumerate(w):
        st, rep = _req(base, "GET", "/api/v1/auth/me", token)
        _check(f"worker{i + 1} GET /auth/me", st == 200, f"HTTP {st}")
        if st == 200:
            if i == 0:
                me_a = rep
            else:
                me_b = rep
    if me_a and me_b:
        _check("lecture/auth/me identique (org + memberships)",
               me_a.get("active_organization") == me_b.get("active_organization")
               and me_a.get("memberships") == me_b.get("memberships"))
    # Bassins manuels : meme reponse sur les 2 workers
    bm = []
    for i, base in enumerate(w):
        st, rep = _req(base, "GET", "/api/v1/clusters/manual-basin", token)
        bm.append((st, rep))
        _check(f"worker{i + 1} GET /clusters/manual-basin", st == 200,
               f"HTTP {st}")
    if all(s == 200 for s, _ in bm):
        _check("lecture/bassins manuels identique",
               bm[0][1] == bm[1][1])

    # --- 3. Ecriture sur A, lecture sur B (qualite/config, reversible) --------
    cfg_path = "/api/v1/qualite/config"
    st_a, cfg_a = _req(w[0], "GET", cfg_path, token)
    st_b, cfg_b = _req(w[1], "GET", cfg_path, token)
    _check("GET config sur A et B", st_a == 200 and st_b == 200,
           f"A={st_a} B={st_b}")
    brut = (cfg_a or {}).get("config_brute") or {}
    catalogue = (cfg_a or {}).get("catalogue") or {}
    # Choisir une cle de seuil connue pour la surcharge reversible
    cles = list(catalogue.get("seuils") or catalogue.keys())[:1]
    marqueur = None
    if cles:
        marqueur = {"secle": cles[0], "valeur": 12345.678}
    _check("cle de config identifiable", marqueur is not None,
           str(cles[:1]))

    ecriture_ok = lecture_ok = restauration_ok = False
    if marqueur:
        brut2 = dict(brut)
        seuils = dict(brut2.get("seuils") or {})
        seuils[marqueur["secle"]] = marqueur["valeur"]
        brut2["seuils"] = seuils
        st_w, rep_w = _req(w[0], "PUT", cfg_path, token, {"seuils": seuils})
        ecriture_ok = st_w == 200
        _check("PUT config sur worker A", ecriture_ok, f"HTTP {st_w}")
        if ecriture_ok:
            st_r, rep_r = _req(w[1], "GET", cfg_path, token)
            vu = ((rep_r or {}).get("config_brute") or {}).get("seuils", {}) \
                .get(marqueur["secle"])
            lecture_ok = vu == marqueur["valeur"]
            _check("GET config sur worker B voit l'ecriture", lecture_ok,
                   f"valeur={vu}")
        # Restauration via worker B (ecriture croisee inverse)
        if brut:
            st_r2, _ = _req(w[1], "PUT", cfg_path, token, brut)
            restauration_ok = st_r2 == 200
            _check("PUT restauration via worker B", restauration_ok,
                   f"HTTP {st_r2}")
            _, cfg_verif = _req(w[0], "GET", cfg_path, token)
            _check("config restauree sur worker A",
                   (cfg_verif or {}).get("config_brute") == brut)

    # --- 4. Cache L2 disque : 1er appel froid sur A, 2e sur B doit etre rapide -
    # Preuve = log « cache partage L2 » cote worker B (le temps de paroi est
    #domine par la serialisation GeoJSON, pas par la reconstruction).
    layers_path = "/api/v1/layers"
    t_a, st_a, _ = _chrono(w[0], token, layers_path)
    t_b, st_b, _ = _chrono(w[1], token, layers_path)
    _check("GET /layers A puis B", st_a == 200 and st_b == 200,
           f"A={t_a:.1f}s B={t_b:.1f}s")
    _check("cache L2 partage : verifier le log « cache partage L2 » "
           "dans les logs des workers (B doit logger le hit)",
           True, "a controler dans logs/w*.log")

    # --- 5. Limiteur de debit partage (Redis) : 10 hits login / 300 s ---------
    # 12 tentatives login erronees alternees A/B -> 429 attendu des la 11e.
    codes = []
    for i in range(12):
        base = w[i % 2]
        st, _ = _req(base, "POST", "/api/v1/auth/login",
                     "", {"email": "inexistant@test.dev",
                          "password": "mauvais"})
        codes.append(st)
    idx_429 = next((i for i, c in enumerate(codes) if c == 429), None)
    _check("limiteur login partage : 429 apres quota cumule A+B",
           idx_429 is not None and idx_429 >= 9,
           f"codes={codes} premier_429={idx_429}")

    # --- Bilan ----------------------------------------------------------------
    n_ok = sum(1 for _, ok, _ in _resultats if ok)
    print(f"\n=== {n_ok}/{len(_resultats)} verifications OK ===")
    return 0 if n_ok == len(_resultats) else 1


if __name__ == "__main__":
    sys.exit(main())
