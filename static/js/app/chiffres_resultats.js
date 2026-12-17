/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-11
 * Date de modification : 2026-12-11
 * Objet : P2-31 — une seule source pour les chiffres de résultats affichés :
 *         compteurs de regards repris du moteur (débordants ≠ en charge) et
 *         format du volume débordé à la résolution réelle du rapport SWMM,
 *         surface de bassin nommée (emprise détectée ≠ surface drainée simulée).
 * ================================================================================
 */
(function () {
    'use strict';

    // Le .rpt SWMM donne le volume débordé en 10^6 l à 3 décimales : la
    // résolution est de 1 m³. Un volume rapporté nul sur un regard débordant
    // (durée et débit de pointe non nuls) est inférieur à 0,5 m³, pas nul.
    const LIBELLE_SOUS_RESOLUTION = '< 0,5 m³';

    function estDebordant(n) {
        return !!n && (n.status === 'flooded' || Number(n.flood_volume_m3 || 0) > 0);
    }

    /**
     * Compteurs de regards du moteur (KPI SWMM) ; recomptage sur les résultats
     * nodaux seulement si le moteur ne les fournit pas (ancien résultat).
     * « en charge » suit la définition du moteur : débordants inclus.
     */
    window.compteursRegardsMoteur = function (kpis, nodeResults) {
        const k = kpis || {};
        const noeuds = Object.values(nodeResults || {});
        const debordants = noeuds.filter(estDebordant);
        const nbDebordants = Number.isFinite(k.flooded_nodes_count)
            ? k.flooded_nodes_count : debordants.length;
        const nbEnCharge = Number.isFinite(k.surcharged_nodes_count)
            ? k.surcharged_nodes_count
            : noeuds.filter(n => n.status === 'surcharged' || estDebordant(n)).length;
        return {
            debordants: nbDebordants,
            enCharge: nbEnCharge,
            enChargeSeulement: Math.max(0, nbEnCharge - nbDebordants),
            debordantsSousResolution: debordants.filter(n => !(Number(n.flood_volume_m3) > 0)).length,
        };
    };

    /** Volume débordé d'un regard, à la résolution du rapport SWMM. */
    window.formaterVolumeDeborde = function (volumeM3, debordant) {
        const v = Number(volumeM3);
        if (Number.isFinite(v) && v > 0) {
            return v < 1.0 ? `${v.toFixed(2)} m³` : `${v.toFixed(1)} m³`;
        }
        return debordant ? LIBELLE_SOUS_RESOLUTION : '0 m³';
    };
    window.LIBELLE_VOLUME_SOUS_RESOLUTION = LIBELLE_SOUS_RESOLUTION;

    /**
     * Surface drainée simulée (méta de simulation : Voronoï + tampon), sinon
     * null. C'est la surface du calcul, du rapport PDF et du tableau de bord.
     */
    window.surfaceSimuleeTexte = function (meta) {
        const m = meta || {};
        const s = Number(m.total_area_ha);
        if (!(s > 0)) return null;
        const tampon = Number(m.buffer_m) > 0 ? `tampon ${m.buffer_m} m` : 'tampon inclus';
        return `${s.toFixed(2)} ha simulés (${tampon})`;
    };

    /**
     * Surface d'un bassin à afficher : la surface simulée si la dernière
     * simulation porte sur ce bassin, sinon l'emprise détectée, nommée comme
     * telle (elle n'inclut pas le tampon du calcul).
     */
    window.surfaceBassinTexte = function (clusterId, props) {
        const sim = window._dernierResultatSimulation;
        const memeBassin = sim && typeof window._simCorrespondAuBassin === 'function'
            && window._simCorrespondAuBassin(sim, clusterId);
        const simulee = memeBassin ? window.surfaceSimuleeTexte(sim.meta) : null;
        if (simulee) return simulee;
        const p = props || {};
        if (p.surface_ha === undefined || p.surface_ha === null) return null;
        return `${Number(p.surface_ha).toFixed(2)} ha d'emprise`;
    };
})();
