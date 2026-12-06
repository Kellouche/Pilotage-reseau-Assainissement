"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-06
Date de modification : 2026-12-06
Objet : P2-01/02 — Export silencieux de la vérité terrain depuis les
        statuts d'anomalies saisis par les utilisateurs du cockpit.
================================================================================

Aucun geste supplémentaire n'est demandé à l'utilisateur : ses actions
métier existantes dans la file d'anomalies **sont** les labels.

Mapping (spec docs/05 §5) :
- ``corrige`` -> ``anomalie_reelle`` : l'utilisateur a agi sur un vrai
  problème (confiance 0,85 — inférence, pas verdict explicite) ;
- ``revu``   -> ``faux_positif`` : dérogation terrain « ouvrage conforme
  sur site » = la détection était erronée (confiance 0,80) ;
- ``a_traiter`` -> ignoré : aucun signal.

Le résultat est au format du fichier `tests/data/verite_terrain/`
(champ `entrees`) et alimente `scripts/metriques_verite_terrain.py`.
La catégorie n'est pas stockée dans `qualite_anomalie_statuts` : elle
est résolue à la lecture en rejoignant `cle_anomalie` sur le rapport
d'analyse courant (voir metriques_verite_terrain.py).
"""
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from api.models import Project, QualiteAnomalieStatut

MAPPING_STATUTS = {
    "corrige": ("anomalie_reelle", 0.85,
                "Statut 'corrigé' dans le cockpit — anomalie traitée comme réelle."),
    "revu": ("faux_positif", 0.80,
             "Dérogation terrain « conforme sur site » — détection considérée erronée."),
}
SOURCE_LABEL = "usage_metier"


def exporter_labels_verite(db: Session, project_id: str,
                           org_id: Optional[str] = None,
                           gpkg_version_id: Optional[str] = None
                           ) -> Dict[str, Any]:
    """
    Convertit les statuts d'anomalies du projet en entrées de vérité
    terrain. Une entrée par anomalie dont le statut est `corrige` ou
    `revu` ; les plus récentes l'emportent en cas de doublon de clé.
    """
    requete = db.query(QualiteAnomalieStatut).filter(
        QualiteAnomalieStatut.project_id == project_id)
    if org_id:
        requete = requete.filter(QualiteAnomalieStatut.org_id == org_id)
    if gpkg_version_id:
        requete = requete.filter(
            QualiteAnomalieStatut.gpkg_version_id == gpkg_version_id)
    rows = requete.order_by(QualiteAnomalieStatut.updated_at.desc()).all()

    par_cle: Dict[str, QualiteAnomalieStatut] = {}
    for r in rows:  # tri desc : la première occurrence = statut le plus récent
        par_cle.setdefault(r.cle_anomalie, r)

    entrees: List[Dict[str, Any]] = []
    for r in par_cle.values():
        mapping = MAPPING_STATUTS.get(r.statut)
        if not mapping:
            continue
        verdict, confiance, note = mapping
        entree = {
            "cle_anomalie": r.cle_anomalie,
            # Catégorie résolue à l'écriture du statut (P2-01/02) ; vide
            # pour les lignes héritées « inconnu » — les métriques la
            # déduisent alors du rapport via cle_anomalie.
            "categorie": ("" if r.type_anomalie in (None, "", "inconnu")
                          else r.type_anomalie),
            "id_conduite": r.id_conduite,
            "verdict": verdict,
            "source": SOURCE_LABEL,
            "confiance": confiance,
            "note": r.commentaire or note,
            "verifie_le": (r.updated_at.date().isoformat()
                           if r.updated_at else None),
            "statut_cockpit": r.statut,
        }
        entrees.append(entree)

    projet = db.query(Project).filter(Project.id == project_id).first()
    return {
        "jeu": projet.name if projet else project_id,
        "org_id": org_id,
        "project_id": project_id,
        "genere_le": "usage cockpit — statuts anomalies",
        "nb_entrees": len(entrees),
        "entrees": entrees,
    }
