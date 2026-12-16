/*
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-13
Date de modification : 2026-12-13
Objet : P6-07 — la collecte terrain (incidents) n'existe pas dans la Version
        Démo (has_mobile_access = false) : l'API répond 404 et le navigateur
        journalise une erreur. Ce module n'interroge l'API que si le plan
        de l'organisation inclut l'accès mobile.
================================================================================
*/
(function () {
    let profilPromesse = null;

    function chargerFeatures() {
        if (!profilPromesse) {
            profilPromesse = fetch('/api/v1/auth/me', { credentials: 'include' })
                .then((r) => (r.ok ? r.json() : null))
                .then((p) => (p && p.features) || null)
                .catch(() => null);
        }
        return profilPromesse;
    }

    // Résout avec la Response de /terrain/incidents, ou null si le plan l'exclut.
    window.dpChargerIncidentsTerrain = async function () {
        const features = await chargerFeatures();
        if (!features || features.has_mobile_access !== true) return null;
        return fetch('/api/v1/terrain/incidents');
    };
})();
