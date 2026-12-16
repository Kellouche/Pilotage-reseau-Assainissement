"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-15
Date de modification : 2026-12-16
Objet : P2-44 (M1) — catalogue déclaratif des rôles fonctionnels des couches
        GPKG (regards, canalisations, rejets…) et profils historiques de
        recherche par fragments de noms, module par module, reproduits à
        l'identique par resolution_historique (compatibilité, Golden Master).
        Ajouter un rôle = ajouter une entrée de ROLES.
        Correctif D2 (épreuves) : mots-clés faibles, trop génériques pour
        fonder seuls une détection certaine (« station »).
================================================================================
"""
from dataclasses import dataclass
from typing import Dict, Mapping, Optional, Tuple

# Genres de géométrie (cf. inventaire.genre_geometrie).
POINT, LIGNE, POLYGONE = "point", "ligne", "polygone"


@dataclass(frozen=True)
class RoleCouche:
    """Rôle fonctionnel qu'une couche physique du GPKG peut tenir."""

    code: str
    libelle: str
    obligatoire: bool
    geometries: Tuple[str, ...]
    # Thèmes de colonnes requis (clés de colonnes_semantiques.THEMES_*).
    themes_requis: Tuple[str, ...] = ()
    # Fragments de noms (normalisés : minuscules, sans accents ni séparateurs),
    # FR/EN ; union des mots-clés historiques des modules.
    mots_cles: Tuple[str, ...] = ()
    # Fragments qui disqualifient le nom pour ce rôle (ex. STEP ≠ station).
    exclusions: Tuple[str, ...] = ()
    # Sous-ensemble de mots_cles trop génériques pour désigner seuls le rôle
    # (« Station Nord » peut être une station de mesure ou un rejet) : un nom
    # qui ne contient que ceux-là ne vaut qu'un demi-point (jamais certaine).
    mots_cles_faibles: Tuple[str, ...] = ()
    # Champs lus aujourd'hui en dur par le moteur et les modules : seuls ces
    # noms sont « pris en charge » tant que M8 n'est pas fait (§13.C).
    champs_moteur: Mapping[str, Tuple[str, ...]] = None  # type: ignore[assignment]

    def __post_init__(self):
        if self.champs_moteur is None:
            object.__setattr__(self, "champs_moteur", {})


ROLES: Tuple[RoleCouche, ...] = (
    RoleCouche(
        code="regards", libelle="Regards (nœuds du réseau)", obligatoire=True,
        geometries=(POINT,), themes_requis=("id",),
        mots_cles=("regard", "manhole", "junction", "noeud", "node", "chambre"),
        champs_moteur={"id": ("Code",), "cote_radier_ngf": ("COTRAD",),
                       "profondeur_radier": ("Profondeur",)},
    ),
    RoleCouche(
        code="canalisations", libelle="Canalisations (tronçons)", obligatoire=True,
        geometries=(LIGNE,), themes_requis=("id_amont", "id_aval"),
        mots_cles=("canalisat", "conduit", "pipe", "troncon", "collecteur",
                   "sewer", "link"),
        champs_moteur={"id_amont": ("ID_AMONT",), "id_aval": ("ID_AVAL",),
                       "diametre": ("DIAMETRE",), "materiau": ("MATERIAU",),
                       "longueur": ("Longeur",)},
    ),
    RoleCouche(
        code="rejets", libelle="Rejets (exutoires)", obligatoire=False,
        geometries=(POINT,), themes_requis=("id",),
        mots_cles=("rejet", "exutoire", "outfall"),
        champs_moteur={"id": ("Code", "CODE", "NOM")},
    ),
    RoleCouche(
        code="stations_relevage", libelle="Stations de relevage", obligatoire=False,
        geometries=(POINT,),
        mots_cles=("station", "pompe", "pompage", "relevage", "pump"),
        mots_cles_faibles=("station",),
        exclusions=("epuration", "step"),
        champs_moteur={"id": ("Code", "CODEPRR", "NOMOUVR")},
    ),
    RoleCouche(
        code="ouvrages_speciaux", libelle="Ouvrages spéciaux (déversoirs…)",
        obligatoire=False, geometries=(POINT,),
        mots_cles=("ouvrage", "special", "speciaux", "deversoir", "weir"),
    ),
    RoleCouche(
        code="step", libelle="Station d'épuration (STEP)", obligatoire=False,
        geometries=(POINT,), mots_cles=("step", "epuration", "wwtp"),
    ),
    RoleCouche(
        code="sous_bassins", libelle="Sous-bassins contributifs", obligatoire=False,
        geometries=(POLYGONE,),
        mots_cles=("sousbassin", "subcatch", "catchment"),
        champs_moteur={"subcatchment_id": ("subcatchment_id",),
                       "outlet_node": ("outlet_node",)},
    ),
    RoleCouche(
        code="pochoir", libelle="Pochoir (emprise d'étude)", obligatoire=False,
        geometries=(POLYGONE,), mots_cles=("pochoir",),
    ),
)

ROLES_PAR_CODE: Dict[str, RoleCouche] = {r.code: r for r in ROLES}
ROLES_OBLIGATOIRES: Tuple[str, ...] = tuple(r.code for r in ROLES if r.obligatoire)

# Couches écrites par DrainPilot lui-même : jamais candidates à un rôle.
COUCHES_PRODUITES: Tuple[str, ...] = (
    "sous_bassins_voronoi", "bassins_versants_79", "elements_orphelins_regards",
)

# Préfixes / suffixes de tables techniques (repris de colonnes_semantiques).
PREFIXES_TECHNIQUES: Tuple[str, ...] = ("log_", "gpkg_", "rtree", "tat_")


# ---------------------------------------------------------------------------
# Profils historiques (inventaire de l'audit §4, comportement actuel exact)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RegleHistorique:
    """Recherche historique d'une couche : 1re couche du catalogue (ordre
    physique) dont le nom en minuscules contient un fragment, hors
    exclusions ; `exact` = nom strictement égal au premier fragment."""

    fragments: Tuple[str, ...]
    exclusions: Tuple[str, ...] = ()
    exact: bool = False

    def choisir(self, couches) -> Optional[str]:
        for nom in couches:
            if self.exact:
                if nom == self.fragments[0]:
                    return nom
                continue
            bas = str(nom).lower()
            if any(e in bas for e in self.exclusions):
                continue
            if any(f in bas for f in self.fragments):
                return nom
        return None


_DESAFFECT = ("désaffect", "desaffect")
_CANA = RegleHistorique(("canalisat", "conduit", "pipe", "troncon"), _DESAFFECT)

# profil -> rôle -> règle. Chaque profil reproduit un module existant.
PROFILS_HISTORIQUES: Dict[str, Dict[str, RegleHistorique]] = {
    # src/domain/moteur_swmm/sous_bassins_voronoi_bassin.lire_couches_reseau
    # (assemblage du .inp, carte des sous-bassins).
    "moteur": {
        "regards": RegleHistorique(("regard",)),
        "canalisations": _CANA,
        "rejets": RegleHistorique(("rejet", "exutoire", "outfall")),
        "stations_relevage": RegleHistorique(("station", "pompe", "relevage")),
        "ouvrages_speciaux": RegleHistorique(("ouvrage", "special", "speciaux")),
    },
    # src/domain/graphe_reseau.py (_trouver_couche).
    "graphe": {
        "regards": RegleHistorique(("regard",)),
        "rejets": RegleHistorique(("rejet", "outfall", "exutoire")),
        "ouvrages_speciaux": RegleHistorique(("ouvrage",)),
        "stations_relevage": RegleHistorique(("station", "pompage", "relevage")),
        "step": RegleHistorique(("step", "epuration")),
        "canalisations": _CANA,
    },
    # api/routes/layers.py (KEYWORDS de la carte) : sous-chaînes longues.
    "carte": {
        "canalisations": RegleHistorique(("canalisations",)),
        "regards": RegleHistorique(("regards",)),
        "stations_relevage": RegleHistorique(("station_de_relevage",)),
        "step": RegleHistorique(("step",)),
        "ouvrages_speciaux": RegleHistorique(("ouvrages_speciaux",)),
        "rejets": RegleHistorique(("rejets",)),
    },
    # src/analyse_qualite_gpkg.py (audit qualité).
    "qualite": {
        "regards": RegleHistorique(("regard",)),
        "canalisations": _CANA,
        "rejets": RegleHistorique(("rejet", "exutoire", "outfall")),
    },
    # api/services/gpkg_versions.py (validation d'import).
    "import": {
        "regards": RegleHistorique(("regard",)),
        "canalisations": _CANA,
        "rejets": RegleHistorique(("rejet", "outfall", "exutoire")),
    },
    # api/routes/network_export_geojson.py : noms exacts.
    "export": {
        "regards": RegleHistorique(("regards",), exact=True),
        "canalisations": RegleHistorique(("canalisations",), exact=True),
    },
    # src/domain/moteur_swmm/sous_bassins_gpkg.py (COUCHE_SOUS_BASSINS exact,
    # emprise_pochoir par fragment).
    "sous_bassins": {
        "sous_bassins": RegleHistorique(("sous_bassins",), exact=True),
        "pochoir": RegleHistorique(("pochoir",)),
    },
}

# src/analyse_qualite_helpers.py (résolveur d'identifiants de l'audit qualité)
# ouvre TOUTES les couches dont le nom contient l'un de ces fragments, en plus
# du profil « qualite » : règle multi-couches, non exprimable en « une couche
# par rôle » (§13.D) ; à remplacer par les rôles stations_relevage / step /
# ouvrages_speciaux lors du branchement de la qualité (M5).
FRAGMENTS_NOEUDS_ANNEXES_QUALITE: Tuple[str, ...] = ("station", "step", "ouvrage")


def noeuds_annexes_qualite_historiques(couches) -> Tuple[str, ...]:
    """Couches ouvertes aujourd'hui par le résolveur d'identifiants qualité."""
    return tuple(n for n in couches if any(f in str(n).lower() for f in FRAGMENTS_NOEUDS_ANNEXES_QUALITE))
