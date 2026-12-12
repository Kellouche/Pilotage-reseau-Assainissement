"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-03
Date de modification : 2026-12-12
Objet : Analyse de sensibilité OAT (One-At-a-Time) post-simulation SWMM (P2-18)

Fait varier UN paramètre hydrologique à la fois dans le .inp généré
(imperméabilisation %Imperv, Horton f0/fc/k), relance le solveur EPA SWMM
pour chaque perturbation (±20 % par défaut) et mesure l'effet sur le débit
de pointe et le volume à l'exutoire.

Méthode OAT : sensitivité = élasticité centralisée
  ε = (Δq / q_base) / (Δp / p_base)
avec Δq = q(+20 %) − q(−20 %) et Δp / p_base = 0,4.

Chaque variante est un vrai run SWMM — pas d'approximation analytique.
Les échecs de solveur sont ignorés (paramètre marqué non évaluable) et
ne font jamais échouer la simulation principale.
================================================================================
"""

import logging
import re
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger("swmm_platform.moteur_swmm.sensibilite_oat")

# Paramètres OAT : section .inp, index de colonne dans les lignes de données,
# facteur d'arrondi et libellé métier.
PARAMETRES_OAT: Dict[str, Dict[str, Any]] = {
    "imperv_pct": {
        "section": "SUBCATCHMENTS", "col": 4, "label": "Imperméabilisation (%Imperv)",
    },
    "horton_f0": {
        "section": "INFILTRATION", "col": 1, "label": "Horton f0 (taux initial)",
    },
    "horton_fc": {
        "section": "INFILTRATION", "col": 2, "label": "Horton fc (taux final)",
    },
    "horton_k": {
        "section": "INFILTRATION", "col": 3, "label": "Horton k (décroissance)",
    },
}

PERTURBATION_PCT = 20.0  # ±20 % autour de la valeur de base


def _lignes_section(inp_text: str, section: str) -> List[Tuple[int, str]]:
    """Retourne (index_ligne, contenu) des lignes de données d'une section."""
    lignes = inp_text.splitlines()
    out: List[Tuple[int, str]] = []
    in_sec = False
    for i, ligne in enumerate(lignes):
        s = ligne.strip()
        if s.startswith("["):
            in_sec = s.upper() == f"[{section.upper()}]"
            continue
        if in_sec and s and not s.startswith(";"):
            out.append((i, ligne))
    return out


def _perturber_valeur(val: float, facteur: float) -> float:
    """Applique le facteur avec garde-fous physiques."""
    v = val * facteur
    return max(0.0, v)


def perturber_inp(inp_text: str, parametre: str, facteur: float) -> Optional[str]:
    """
    Retourne le .inp avec la colonne du paramètre multipliée par `facteur`
    sur toutes les lignes de données de la section concernée.
    None si le paramètre/la section est introuvable.
    """
    spec = PARAMETRES_OAT.get(parametre)
    if not spec:
        return None
    lignes = inp_text.splitlines(keepends=True)
    cibles = _lignes_section(inp_text, spec["section"])
    if not cibles:
        return None
    col = spec["col"]
    for idx, _ligne in cibles:
        parts = lignes[idx].split()
        if len(parts) <= col:
            continue
        try:
            base = float(parts[col])
        except Exception:
            continue
        nouveau = _perturber_valeur(base, facteur)
        # %Imperv borné à 100 %
        if parametre == "imperv_pct":
            nouveau = min(100.0, nouveau)
        # Remplace le token numérique en préservant la mise en page approximative
        motif = re.compile(rf"(\s+){re.escape(parts[col])}(?=\s|$)")
        newline = motif.sub(lambda m, n=nouveau: m.group(1) + f"{n:.4f}", lignes[idx], count=1)
        lignes[idx] = newline
    return "".join(lignes)


def _extraire_pic_et_volume(rpt_text: str) -> Tuple[Optional[float], Optional[float]]:
    """Pic et volume système depuis Outfall Loading Summary (léger)."""
    pic = vol = None
    m = re.search(r"Outfall Loading Summary\s*\n\s*\*+\s*\n(.*?)(?=\n\s*\*+\s*\n|\n\s*Link Flow Summary|\n\s*Subcatchment|\Z)",
                  rpt_text or "", re.DOTALL)
    bloc = m.group(1) if m else ""
    for ligne in bloc.strip().splitlines():
        parts = ligne.split()
        if parts and parts[0] == "System" and len(parts) >= 5:
            try:
                pic = float(parts[3])
                vol = float(parts[4]) * 1000.0  # 10^6 ltr → m³
            except Exception:
                pass
            break
    return pic, vol


def analyser_sensibilite_oat(
    inp_content: str,
    solve_fn: Optional[Callable[[str], str]] = None,
    perturbation_pct: float = PERTURBATION_PCT,
    q_base: Optional[float] = None,
    v_base: Optional[float] = None,
) -> Dict[str, Any]:
    """
    OAT sur les 4 paramètres hydrologiques. `solve_fn` prend un .inp et
    retourne le .rpt (défaut : executer_solver_swmm du moteur).
    `q_base`/`v_base` (pic/volume de la simulation principale) évitent un
    solve de référence supplémentaire.
    Retourne un dict structuré pour kpis["sensibilite_oat"].
    """
    if solve_fn is None:
        from src.domain.moteur_swmm.execution_solver import executer_solver_swmm
        def solve_fn(inp: str) -> str:
            rpt, _tmp = executer_solver_swmm(inp)
            return rpt or ""

    if not q_base or q_base <= 0:
        try:
            rpt_base = solve_fn(inp_content)
            q_base, v_base = _extraire_pic_et_volume(rpt_base)
        except Exception as e:
            logger.warning("OAT : solve de référence impossible : %s", e)
            return {"statut": "non_verifiable", "parametres": [], "detail": str(e)}

    if not q_base or q_base <= 0:
        return {"statut": "non_verifiable", "parametres": [],
                "detail": "Pic de référence nul ou illisible"}

    f_basse = 1.0 - perturbation_pct / 100.0
    f_haute = 1.0 + perturbation_pct / 100.0
    resultats: List[Dict[str, Any]] = []
    from src.domain.moteur_swmm.progression import signaler_etape
    nb_calculs = 2 * len(PARAMETRES_OAT)
    numero = 0

    for nom, spec in PARAMETRES_OAT.items():
        entree = {"parametre": nom, "label": spec["label"]}
        try:
            q_bas = q_haut = v_bas = v_haut = None
            for facteur, slot in ((f_basse, "bas"), (f_haute, "haut")):
                inp_var = perturber_inp(inp_content, nom, facteur)
                if inp_var is None:
                    raise ValueError("paramètre/section absent du .inp")
                numero += 1
                signaler_etape(
                    f"Analyse de sensibilité : calcul SWMM {numero}/{nb_calculs} "
                    f"({spec['label']} {'-' if slot == 'bas' else '+'}{perturbation_pct:.0f} %)…",
                    90 + (numero * 4) // nb_calculs)
                rpt_var = solve_fn(inp_var)
                pic, vol = _extraire_pic_et_volume(rpt_var)
                if slot == "bas":
                    q_bas, v_bas = pic, vol
                else:
                    q_haut, v_haut = pic, vol
            if not all(v is not None and v > 0 for v in (q_bas, q_haut)):
                raise ValueError("pic non évaluable sur une variante")
            delta_p = (f_haute - f_basse)  # = 2 × perturbation_pct/100
            elasticite = ((q_haut - q_bas) / q_base) / delta_p if q_base else None
            entree.update({
                "valeur_bas_pct": perturbation_pct,
                "q_base_m3s": round(q_base, 3),
                "q_baisse_m3s": round(q_bas, 3),
                "q_hausse_m3s": round(q_haut, 3),
                "variation_pct": round((q_haut - q_bas) / q_base * 100.0, 2),
                "elasticite": round(elasticite, 3) if elasticite is not None else None,
                "volume_base_m3": round(v_base, 1) if v_base else None,
                "volume_baisse_m3": round(v_bas, 1) if v_bas else None,
                "volume_hausse_m3": round(v_haut, 1) if v_haut else None,
                "statut": "ok",
            })
        except Exception as e:
            logger.warning("OAT : paramètre %s non évaluable : %s", nom, e)
            entree.update({"statut": "non_evaluable", "detail": str(e)})
        resultats.append(entree)

    # Classement par amplitude de variation du pic
    evaluables = [r for r in resultats if r.get("statut") == "ok"]
    evaluables.sort(key=lambda r: abs(r.get("variation_pct") or 0), reverse=True)
    return {
        "statut": "ok" if evaluables else "non_verifiable",
        "methode": f"OAT — chaque paramètre varié de ±{perturbation_pct:g} % (vrais runs SWMM)",
        "perturbation_pct": perturbation_pct,
        "q_reference_m3s": round(q_base, 3),
        "volume_reference_m3": round(v_base, 1) if v_base else None,
        "parametres": resultats,
        "classement": [r["parametre"] for r in evaluables],
    }
