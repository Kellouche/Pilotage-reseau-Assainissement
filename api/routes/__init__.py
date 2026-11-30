"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-11-08
Objet : Point d'entrée du sous-package des routes API REST
================================================================================
"""

# API Routes package
from . import artifacts, auth, clusters, jobs, network, simulations, sync  # noqa: F401
