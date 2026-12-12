"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-11-15
Date de modification : 2026-12-12
Objet : Agent garde-fou hydraulicien — contrôle qualité du modèle .inp et
       détection des anomalies de modélisation susceptibles de fausser les
       résultats (réseau plat, nœuds sans exutoire, pentes nulles, bilan
       de masse dégradé, ratios hydrauliques aberrants).
================================================================================
"""

import logging
import re
from collections import Counter
from typing import Any, Dict, List, Optional

logger = logging.getLogger("swmm_platform.agents_expertise.agent_hydraulicien")


class AgentHydraulicienGardeFou:
    """
    Agent expert de contrôle qualité du modèle hydrodynamique.
    Il s'exécute AVANT l'interprétation des résultats : son rôle est de
    signaler toute anomalie de construction du .inp ou de cohérence des
    sorties SWMM qui rendrait le diagnostic hydraulique non fiable.
    """

    SEUIL_RESEAU_PLAT = 0.90      # ≥90 % des radier identiques → réseau plat
    SEUIL_PENTE_NULLE_M = 0.005   # |Δz| < 5 mm sur une conduites → pente nulle
    SEUIL_PENTE_NULLE_LONGUEUR_M = 10.0
    SEUIL_RATIO_ABERRANT = 50.0   # Q/Qmax > 50 → probable défaut de données
    SEUIL_CONTINUITE_PCT = 5.0    # Erreur de continuité > 5 % → bilan douteux
    SEUIL_INONDATION_ARTIFICIELLE = 0.80  # ≥80 % des nœuds inondés
    SEUIL_ALTIMETRIE_CONFONDUE = 0.30  # ≥30 % des cotes = profondeurs
    SEUIL_SENTINELLE = 0.20       # ≥20 % des cotes à la valeur sentinelle
    SENTINELLE_VALEUR_M = 100.0   # Valeur par défaut codée en dur du résolveur

    @staticmethod
    def _resoudre_config(config: Optional[Dict[str, Any]],
                         meta: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """
        Résout la configuration effective : paramètre explicite prioritaire,
        sinon `meta["garde_fou_config"]` (injectée par le moteur depuis le
        paramétrage projet). None = seuils par défaut de la classe.
        """
        brut = config if isinstance(config, dict) else None
        if brut is None and isinstance(meta, dict):
            brut = meta.get("garde_fou_config")
        if not isinstance(brut, dict) or not brut:
            return None
        from api.services.garde_fou_service import config_effective
        return config_effective(brut)

    @staticmethod
    def _seuil(cfg: Optional[Dict[str, Any]], cle: str, defaut: float) -> float:
        if cfg:
            try:
                return float((cfg.get("seuils") or {}).get(cle, defaut))
            except (TypeError, ValueError):
                pass
        return float(defaut)

    @staticmethod
    def _check_actif(cfg: Optional[Dict[str, Any]], code: str) -> bool:
        if cfg:
            return bool((cfg.get("checks_actives") or {}).get(code, True))
        return True

    def analyser(
        self,
        sim_result: Dict[str, Any],
        node_results: Optional[Dict[str, Any]] = None,
        conduit_results: Optional[Dict[str, Any]] = None,
        meta: Optional[Dict[str, Any]] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        anomalies: List[Dict[str, Any]] = []
        recommandations: List[str] = []
        inp_content = sim_result.get("inp_content") or ""
        # Les KPIs sont exposés à plat sur sim_result (chemin moteur) ou
        # nichés sous "kpis" selon l'appelant : on couvre les deux.
        kpis = sim_result.get("kpis") or sim_result
        node_results = node_results if node_results is not None else (sim_result.get("node_results") or {})
        conduit_results = conduit_results if conduit_results is not None else (sim_result.get("conduit_results") or {})
        meta = meta if meta is not None else (sim_result.get("meta") or {})
        cfg = self._resoudre_config(config, meta)

        sections = self._parser_sections(inp_content)
        junctions_details = self._lire_junctions_details(sections.get("junctions", []))
        junctions = {n: d["elev"] for n, d in junctions_details.items()}
        outfalls = self._lire_outfalls(sections.get("outfalls", []))
        conduits = self._lire_conduits(sections.get("conduits", []))

        indicateurs: Dict[str, Any] = {
            "nb_junctions": len(junctions),
            "nb_outfalls": len(outfalls),
            "nb_conduits": len(conduits),
            "nb_elevations_distinctes": len(set(junctions.values())),
        }

        # ── 1. Réseau plat : altimétrie synthétique dégradée ─────────────
        if self._check_actif(cfg, "RESEAU_PLAT") and len(junctions) >= 10:
            _comptage = Counter(round(v, 3) for v in junctions.values())
            _modal_elev, _modal_n = _comptage.most_common(1)[0]
            _part = _modal_n / len(junctions)
            indicateurs["elevation_modale"] = _modal_elev
            indicateurs["part_elevation_modale_pct"] = round(_part * 100.0, 1)
            if _part >= self._seuil(cfg, "reseau_plat_pct", self.SEUIL_RESEAU_PLAT):
                anomalies.append({
                    "code": "RESEAU_PLAT",
                    "severite": "critique",
                    "message": (
                        f"{_modal_n}/{len(junctions)} nœuds ({_part*100:.0f} %) partagent la même "
                        f"cote radier {_modal_elev:.3f} m : le réseau est hydrauliquement plat, "
                        "aucun gradient gravitaire ne peut s'établir."
                    ),
                    "details": {
                        "elevation_modale_m": _modal_elev,
                        "noeuds_a_cette_cote": _modal_n,
                        "source_altimetrique": meta.get("source_altimetrique"),
                    },
                })
                recommandations.append(
                    "Vérifier la résolution de l'exutoire du bassin et la disponibilité des "
                    "cotes altimétriques (PROFRADI/COTTN) dans le GPKG ; relancer la simulation."
                )

        # ── 2. Nœuds sans exutoire : inondation artificielle garantie ────
        _noeuds_sans_issue = (self._detecter_noeuds_sans_issue(junctions, outfalls, conduits)
                              if self._check_actif(cfg, "NOEUD_SANS_EXUTOIRE") else [])
        indicateurs["nb_noeuds_sans_exutoire"] = len(_noeuds_sans_issue)
        if _noeuds_sans_issue:
            anomalies.append({
                "code": "NOEUD_SANS_EXUTOIRE",
                "severite": "majeure",
                "message": (
                    f"{len(_noeuds_sans_issue)} nœud(s)-jonction terminal(aux) ne possèdent "
                    "aucun tronçon sortant ni exutoire : l'eau qui les atteint ne peut "
                    "s'évacuer et produit un débordement artificiel."
                ),
                "details": {"noeuds": _noeuds_sans_issue[:20]},
            })
            recommandations.append(
                "Raccorder chaque nœud frontière à un exutoire libre (débordement de "
                "sous-réseau tronqué) ou élargir le périmètre du bassin simulé."
            )

        # ── 3. Conduites à pente nulle ────────────────────────────────────
        _pentes_nulles = (self._detecter_pentes_nulles(
            conduits, junctions,
            seuil_m=self._seuil(cfg, "pente_nulle_m", self.SEUIL_PENTE_NULLE_M),
            longueur_min_m=self._seuil(cfg, "pente_nulle_longueur_m",
                                       self.SEUIL_PENTE_NULLE_LONGUEUR_M))
            if self._check_actif(cfg, "PENTE_NULLE") else [])
        indicateurs["nb_conduites_pente_nulle"] = len(_pentes_nulles)
        if _pentes_nulles:
            _pct = len(_pentes_nulles) / max(len(conduits), 1) * 100.0
            anomalies.append({
                "code": "PENTE_NULLE",
                "severite": "majeure" if _pct > 50 else "mineure",
                "message": (
                    f"{len(_pentes_nulles)} conduites ({_pct:.0f} %) relient des nœuds à "
                    "côte identique (|Δz| < 5 mm) : écoulement gravitaire impossible."
                ),
                "details": {"conduites": _pentes_nulles[:20]},
            })

        # ── 4. Bilan de masse (continuité de routage) ─────────────────────
        _seuil_cont = self._seuil(cfg, "continuite_pct", self.SEUIL_CONTINUITE_PCT)
        _continuite = (self._lire_continuite_rpt(sim_result.get("rpt_content") or "")
                       if self._check_actif(cfg, "BILAN_MASSE_DEGRADE") else None)
        if self._check_actif(cfg, "BILAN_MASSE_DEGRADE"):
            _kpis_cont = [abs(float(kpis.get(k) or 0.0))
                          for k in ("routing_continuity_error_pct", "runoff_continuity_error_pct")]
            if _kpis_cont:
                _continuite = max([v for v in _kpis_cont if v > 0] or [0.0]) or _continuite
        if _continuite is not None:
            indicateurs["continuite_erreur_pct_max"] = _continuite
            if abs(_continuite) > _seuil_cont:
                anomalies.append({
                    "code": "BILAN_MASSE_DEGRADE",
                    "severite": "majeure",
                    "message": (
                        f"Erreur de continuité maximale du routage : {abs(_continuite):.2f} % "
                        f"(seuil {_seuil_cont:g} %) — les volumes routés ne "
                        "sont pas strictement conservés."
                    ),
                    "details": {"continuity_error_pct": _continuite},
                })

        # ── 5. Inondation généralisée suspecte ───────────────────────────
        _nb_noeuds = len(node_results) if self._check_actif(cfg, "INONDATION_GENERALISEE") else 0
        _nb_inondes = sum(
            1 for n in node_results.values()
            if isinstance(n, dict) and (n.get("status") == "flooded" or float(n.get("hours_flooded") or 0) > 0)
        )
        if _nb_noeuds:
            _taux_inond = _nb_inondes / _nb_noeuds
            indicateurs["taux_noeuds_inondes_pct"] = round(_taux_inond * 100.0, 1)
            if _taux_inond >= self._seuil(cfg, "inondation_pct", self.SEUIL_INONDATION_ARTIFICIELLE):
                _plat = any(a["code"] == "RESEAU_PLAT" for a in anomalies)
                anomalies.append({
                    "code": "INONDATION_GENERALISEE",
                    "severite": "info" if _plat else "mineure",
                    "message": (
                        f"{_nb_inondes}/{_nb_noeuds} nœuds ({_taux_inond*100:.0f} %) sont "
                        "en débordement : résultat cohérent avec un réseau saturé, "
                        + ("mais probablement amplifié par l'altimétrie plate du modèle."
                           if _plat else "à interpréter avec les cotes réelles du réseau.")
                    ),
                    "details": {"noeuds_inondes": _nb_inondes, "noeuds_total": _nb_noeuds},
                })

        # ── 6. Ratios hydrauliques aberrants (qualité des données) ────────
        _ratios = [float(c.get("flow_ratio") or 0.0) for c in conduit_results.values()
                   if isinstance(c, dict)]
        _seuil_ratio = self._seuil(cfg, "ratio_aberrant", self.SEUIL_RATIO_ABERRANT)
        _ratio_max = (max(_ratios) if _ratios else 0.0) if self._check_actif(cfg, "RATIO_HYDRAULIQUE_ABERRANT") else 0.0
        indicateurs["flow_ratio_max"] = round(_ratio_max, 2)
        if _ratio_max > _seuil_ratio:
            anomalies.append({
                "code": "RATIO_HYDRAULIQUE_ABERRANT",
                "severite": "mineure",
                "message": (
                    f"Ratio Q/Qmax maximal observé : {_ratio_max:.1f} — très au-delà du "
                    "fonctionnement gravitaire ; vérifiez les diamètres et pentes "
                    "sources (unités, valeurs aberrantes)."
                ),
                "details": {"flow_ratio_max": _ratio_max},
            })

        # ── 7. Altimétrie synthétique : transparence sur la provenance ───
        # P2-33 (F-09) : sévérité « majeure » — des cotes inventées rendent
        # pentes, vitesses et capacités conditionnelles : le modèle est « à
        # vérifier », jamais « sain ». Couvre aussi les cotes SIG à pente
        # uniforme (altimétrie générée, cf. src/domain/altimetrie_diagnostic.py).
        _src_alt = str(meta.get("source_altimetrique") or "")
        _pente_saisie = "Pente moyenne" in _src_alt or "utilisateur" in _src_alt.lower()
        _pente_uniforme = "pente uniforme" in _src_alt.lower()
        if (self._check_actif(cfg, "ALTIMETRIE_SYNTHETIQUE")
                and (_pente_saisie or _pente_uniforme)):
            anomalies.append({
                "code": "ALTIMETRIE_SYNTHETIQUE",
                "severite": "majeure",
                "message": (
                    (f"Cotes radier synthétiques ({_src_alt}) : le réseau ne dispose "
                     "pas d'altimétrie SIG exploitable")
                    if _pente_saisie else f"{_src_alt}"
                ) + " ; les résultats (pentes, vitesses, capacités) sont "
                  "conditionnels à la pente adoptée"
                  + ("." if "levé" in _src_alt else
                     " — à confirmer par un levé topographique."),
                "details": {"source_altimetrique": _src_alt,
                            "pente_moyenne_pct": meta.get("pente_moyenne_pct")},
            })

        # ── 8. Altitude confondue avec la profondeur du regard ──────────
        # Ligne [JUNCTIONS] : Name Elevation MaxDepth … Si Elevation ==
        # MaxDepth pour une forte part des nœuds, la « cote radier » est en
        # réalité la profondeur (cas PROFRADI/Profondeur repris comme
        # altitude). Détection purement données .inp, sans GPKG.
        _nb_elev_eq_prof = 0
        for _det in junctions_details.values():
            _md = _det.get("maxdepth")
            if _md is not None and abs(_det["elev"] - _md) < 0.05:
                _nb_elev_eq_prof += 1
        if junctions_details:
            _taux_elev_prof = _nb_elev_eq_prof / len(junctions_details)
            indicateurs["part_elevation_egale_maxdepth_pct"] = round(_taux_elev_prof * 100.0, 1)
            _seuil_conf = self._seuil(cfg, "altimetrie_confondue_pct",
                                      self.SEUIL_ALTIMETRIE_CONFONDUE)
            if (_taux_elev_prof >= _seuil_conf
                    and self._check_actif(cfg, "ALTIMETRIE_CONFONDUE_PROFONDEUR")):
                anomalies.append({
                    "code": "ALTIMETRIE_CONFONDUE_PROFONDEUR",
                    "severite": "critique",
                    "message": (
                        f"{_nb_elev_eq_prof}/{len(junctions_details)} nœuds "
                        f"({_taux_elev_prof*100:.0f} %) ont une cote radier "
                        "strictement égale à leur profondeur : le modèle utilise "
                        "des profondeurs de regard comme altitudes — topographie "
                        "et résultats hydrauliques non fiables."
                    ),
                    "details": {
                        "noeuds_concernes": _nb_elev_eq_prof,
                        "source_altimetrique": meta.get("source_altimetrique"),
                    },
                })
                recommandations.append(
                    "Le GPKG ne fournit pas d'altimétrie exploitable : relancer "
                    "la simulation avec une pente moyenne explicite pour activer "
                    "la propagation topologique, ou corriger les cotes sources."
                )

        # ── 9. Sentinelle de défaut (cote = 100.0 codée en dur) ─────────
        # Quand la source altimétrique est partielle, les nœuds sans valeur
        # retombent sur 100.0 : une fraction élevée de ce plateau trahit des
        # cotes manquantes silencieuses.
        _seuil_sent = self._seuil(cfg, "sentinelle_valeur_m", self.SENTINELLE_VALEUR_M)
        _nb_sent = sum(1 for v in junctions.values() if abs(v - _seuil_sent) < 0.01)
        if junctions and self._check_actif(cfg, "SENTINELLE_COTE_DEFAUT"):
            _taux_sent = _nb_sent / len(junctions)
            indicateurs["part_cote_100_defaut_pct"] = round(_taux_sent * 100.0, 1)
            if _taux_sent >= self._seuil(cfg, "sentinelle_pct", self.SEUIL_SENTINELLE):
                anomalies.append({
                    "code": "SENTINELLE_COTE_DEFAUT",
                    "severite": "majeure",
                    "message": (
                        f"{_nb_sent}/{len(junctions)} nœuds ({_taux_sent*100:.0f} %) "
                        f"partagent la cote sentinelle {_seuil_sent:g} m : leurs "
                        "altitudes n'ont pas été résolues et ont été fixées par défaut."
                    ),
                    "details": {"noeuds_sentinelle": _nb_sent,
                                "valeur_sentinelle_m": _seuil_sent},
                })

        # ── Verdict de fiabilité ─────────────────────────────────────────
        _critiques = [a for a in anomalies if a["severite"] == "critique"]
        _majeures = [a for a in anomalies if a["severite"] == "majeure"]
        if _critiques:
            fiabilite = "DEGRADE"
        elif _majeures:
            fiabilite = "A_VERIFIER"
        else:
            fiabilite = "SAIN"

        if fiabilite != "SAIN":
            recommandations.insert(0,
                "Ne pas utiliser ce diagnostic hydraulique comme référence "
                "d'ingénierie sans correction des anomalies ci-dessus.")

        _config_trace = None
        if cfg:
            _config_trace = {
                "preset": cfg.get("preset"),
                "profil_reseau": cfg.get("profil_reseau"),
                "source": cfg.get("source"),
                "seuils": cfg.get("seuils"),
                # P2-37 : contrôles actifs tracés pour comparer le verdict
                # stocké à la configuration courante lors d'une restauration.
                "checks_actives": cfg.get("checks_actives"),
            }
        return {
            "agent": "Agent 0 : Garde-fou hydraulicien (contrôle qualité modèle)",
            "fiabilite_modele": fiabilite,
            "nb_anomalies": len(anomalies),
            "anomalies": anomalies,
            "indicateurs_modele": indicateurs,
            "recommandations": recommandations,
            "config_garde_fou": _config_trace,
        }

    # ── Parsing minimal des sections .inp ────────────────────────────────

    @staticmethod
    def _parser_sections(inp_text: str) -> Dict[str, List[str]]:
        sections: Dict[str, List[str]] = {}
        courant = None
        for ligne in (inp_text or "").splitlines():
            s = ligne.strip()
            if s.startswith("[") and s.endswith("]"):
                courant = s.strip("[]").lower()
                sections[courant] = []
            elif courant is not None:
                sections[courant].append(ligne)
        return sections

    @staticmethod
    def _lire_junctions(lignes: List[str]) -> Dict[str, float]:
        return {n: d["elev"] for n, d in
                AgentHydraulicienGardeFou._lire_junctions_details(lignes).items()}

    @staticmethod
    def _lire_junctions_details(lignes: List[str]) -> Dict[str, Dict[str, float]]:
        """Parse [JUNCTIONS] : Name Elevation MaxDepth InitDepth SurDepth Aponded.
        Retourne {nom: {"elev":…, "maxdepth":…}} — maxdepth est indispensable
        pour détecter qu'une « altitude » est en réalité une profondeur."""
        out: Dict[str, Dict[str, float]] = {}
        for l in lignes:
            s = l.strip()
            if not s or s.startswith(";"):
                continue
            p = s.split()
            if len(p) >= 2:
                try:
                    out[p[0]] = {
                        "elev": float(p[1]),
                        "maxdepth": float(p[2]) if len(p) >= 3 else None,
                    }
                except (TypeError, ValueError):
                    continue
        return out

    @staticmethod
    def _lire_outfalls(lignes: List[str]) -> set:
        out = set()
        for l in lignes:
            s = l.strip()
            if not s or s.startswith(";"):
                continue
            p = s.split()
            if p:
                out.add(p[0])
        return out

    @staticmethod
    def _lire_conduits(lignes: List[str]) -> List[Dict[str, Any]]:
        out = []
        for l in lignes:
            s = l.strip()
            if not s or s.startswith(";"):
                continue
            p = s.split()
            if len(p) >= 3:
                try:
                    out.append({"nom": p[0], "amont": p[1], "aval": p[2],
                                "longueur": float(p[3]) if len(p) > 3 else 0.0})
                except (TypeError, ValueError):
                    continue
        return out

    @staticmethod
    def _detecter_noeuds_sans_issue(junctions, outfalls, conduits) -> List[str]:
        """Jonctions aval de conduites sans aucun tronçon sortant ni exutoire."""
        _amonts = {c["amont"] for c in conduits}
        _avals = {c["aval"] for c in conduits}
        _candidats = (_avals - _amonts) & set(junctions.keys())
        return sorted(n for n in _candidats if n not in outfalls)

    @staticmethod
    def _detecter_pentes_nulles(conduits, junctions,
                                seuil_m: float = 0.005,
                                longueur_min_m: float = 10.0) -> List[str]:
        out = []
        for c in conduits:
            z_u = junctions.get(c["amont"])
            z_d = junctions.get(c["aval"])
            if z_u is None or z_d is None:
                continue
            if c["longueur"] > longueur_min_m and abs(z_u - z_d) < seuil_m:
                out.append(c["nom"])
        return out

    @staticmethod
    def _lire_continuite_rpt(rpt_text: str) -> Optional[float]:
        """Erreur de continuité max du routement dynamique (section Flow Routing)."""
        if not rpt_text:
            return None
        _valeurs = []
        for m in re.finditer(r"Continuity Error \(%\)\s*\.*\s*(-?[\d.]+)", rpt_text):
            try:
                _valeurs.append(abs(float(m.group(1))))
            except ValueError:
                continue
        return max(_valeurs) if _valeurs else None
