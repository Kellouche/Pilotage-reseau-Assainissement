"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-10
Date de modification : 2026-12-10
Objet : Non-régression XSS du tunnel de préparation (templates/tunnel.html) :
        les données réseau (type, troncon_id, compteurs) ne doivent jamais
        être interpolées dans du HTML (innerHTML / onclick générés).
================================================================================
"""

import re
from pathlib import Path

TUNNEL = Path(__file__).resolve().parent.parent / "templates" / "tunnel.html"


def _script() -> str:
    texte = TUNNEL.read_text(encoding="utf-8")
    return "\n".join(re.findall(r"<script>(.*?)</script>", texte, flags=re.S))


def test_aucune_interpolation_dans_innerhtml():
    # innerHTML = `...${...}...` ou innerHTML += ... : injection HTML de données.
    script = _script()
    assert not re.search(r"innerHTML\s*\+=", script)
    for m in re.finditer(r"innerHTML\s*=\s*`([^`]*)`", script, flags=re.S):
        assert "${" not in m.group(1), f"interpolation dans innerHTML : {m.group(0)[:80]}"


def test_aucun_gestionnaire_inline_genere_avec_des_donnees():
    # onclick="f('${x}')" construit en JS = injection JavaScript.
    assert not re.search(r"on\w+=\"[^\"]*\$\{", _script())


def test_donnees_anomalies_rendues_en_texte():
    script = _script()
    assert "textContent = `${a.type" in script
