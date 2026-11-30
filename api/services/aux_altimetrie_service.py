"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-11-27
Objet : Façade de compatibilité du service altimétrie — le code est réparti
        dans aux_altimetrie_grille / _regards / _apercu / _ecoulement /
        _raccordements (règle modularité ≤600 lignes). Tous les imports
        historiques `from api.services import aux_altimetrie_service`
        restent valides.
================================================================================
"""

from api.services.aux_altimetrie_apercu import *  # noqa: F401,F403
from api.services.aux_altimetrie_apercu import (  # noqa: F401
    _PROFONDEURS_CONVERTIES,
    SEUIL_COUVERTURE_INP,
    _mediane,
    _sanitiser_profondeur_m,
)
from api.services.aux_altimetrie_ecoulement import *  # noqa: F401,F403
from api.services.aux_altimetrie_ecoulement import (  # noqa: F401
    ECART_AZIMUT_OPPOSE_DEG,
    PENTE_INVERSION_FORT_PCT,
    PENTE_INVERSION_MOYEN_PCT,
    PENTE_LOCALE_MIN_AZIMUT_PCT,
    SEUIL_CONFIANCE_AZIMUT,
    _cap_conduite_deg,
    _charger_contexte_altimetrie,
    _ecart_angulaire,
    _longueur_conduite_m,
    _pire_confiance,
)
from api.services.aux_altimetrie_grille import *  # noqa: F401,F403
from api.services.aux_altimetrie_grille import (  # noqa: F401
    _CACHE_LOCK,
    _COLONNE_COORD_REGEX,
    _COLONNE_Z_REGEX,
    DIST_MAX_TOPO_M,
    K_VOISINS_IDW,
    PUISSANCE_IDW,
    RESOLUTION_CIBLE_M,
    TAILLE_MAX_CELLULES,
    _charger_grille,
    _confiance,
    _crs_metric,
    _detecter_colonne_z_par_valeurs,
    _extraire_xyz,
    _zone_utm,
    pd_to_float,
)
from api.services.aux_altimetrie_raccordements import *  # noqa: F401,F403
from api.services.aux_altimetrie_raccordements import (  # noqa: F401
    RACCORDEMENT_MAX_ORPHELINS,
    RACCORDEMENT_RAYON_DEFAUT_M,
    RACCORDEMENT_TOP_K,
    _azimut_vers,
    _coordonnees_regards_m,
    _score_raccordement,
)
from api.services.aux_altimetrie_regards import *  # noqa: F401,F403
from api.services.aux_altimetrie_regards import (  # noqa: F401
    _echantillonner_grille_bilin,
    _lire_regards_projet,
    _normaliser_code_regard,
)
