/**
 * ================================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-15
 * Date de modification : 2026-12-15
 * Objet : Grille X/Y et échelle des cartes d'un réseau sans projection (P6-10) —
 *         partagées par le cockpit (common.js) et le contrôle qualité
 *         (qualite_mode_local.js). Extrait de common.js, comportement inchangé.
 * ================================================================================
 */

(function () {
    'use strict';

    /** Pas « rond » (1, 2, 5 × 10^n) le plus proche d'une valeur brute. */
    function pasGrilleNice(brut) {
        if (!(brut > 0) || !isFinite(brut)) return 100;
        const p = Math.pow(10, Math.floor(Math.log10(brut)));
        const r = brut / p;
        return (r < 1.5 ? 1 : (r < 3.5 ? 2 : (r < 7.5 ? 5 : 10))) * p;
    }

    function fmtCoordLocale(v) {
        const a = Math.abs(v);
        if (a >= 10000) return Math.round(v).toString();
        if (a >= 100) return v.toFixed(0);
        if (a >= 1) return v.toFixed(1);
        return v.toPrecision(2);
    }

    /**
     * Grille X/Y : UN seul SVG plein cadre, redessiné à chaque déplacement —
     * lignes au pas « rond » (~100 px), étiquettes X en haut et Y à gauche.
     * Placé sous le mapPane : le réseau et les contrôles restent au-dessus.
     * `margeHaut` : hauteur réservée aux contrôles en haut à gauche (pas
     * d'étiquette Y dessous).
     */
    function creerGrille(carteRef, options) {
        const margeHaut = (options && options.margeHaut) || 90;
        const NS = 'http://www.w3.org/2000/svg';
        return new (L.Layer.extend({
            onAdd: function (map) {
                this._svg = document.createElementNS(NS, 'svg');
                this._svg.setAttribute('class', 'grille-locale');
                this._svg.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;z-index:1;pointer-events:none;';
                map.getContainer().insertBefore(this._svg, map.getContainer().firstChild);
                map.on('move zoom zoomend moveend viewreset resize', this._dessiner, this);
                this._dessiner();
            },
            onRemove: function (map) {
                map.off('move zoom zoomend moveend viewreset resize', this._dessiner, this);
                if (this._svg) this._svg.remove();
                this._svg = null;
            },
            _dessiner: function () {
                const svg = this._svg; if (!svg) return;
                const t = carteRef.getSize(), b = carteRef.getBounds();
                const p0 = carteRef.project([0, 0]), p1 = carteRef.project([0, 1]); // non arrondi (= échelle)
                const pas = pasGrilleNice(100 / (Math.abs(p1.x - p0.x) || 1));
                let d = '', txt = '';
                const lbl = (x, y, s, ancre) => `<text x="${x}" y="${y}" text-anchor="${ancre}" fill="#475569" font-size="10" font-family="monospace" paint-order="stroke" stroke="#e2e8f0" stroke-width="3">${s}</text>`;
                for (let x = Math.ceil(b.getWest() / pas) * pas; x <= b.getEast(); x += pas) {
                    const px = carteRef.latLngToContainerPoint([b.getNorth(), x]).x.toFixed(1);
                    d += `M${px},0V${t.y}`;
                    if (px > 70 && px < t.x - 70) txt += lbl(px, 14, fmtCoordLocale(x), 'middle');
                }
                for (let y = Math.ceil(b.getSouth() / pas) * pas; y <= b.getNorth(); y += pas) {
                    const py = carteRef.latLngToContainerPoint([y, b.getWest()]).y.toFixed(1);
                    d += `M0,${py}H${t.x}`;
                    if (py > margeHaut && py < t.y - 40) txt += lbl(6, Number(py) - 3, fmtCoordLocale(y), 'start');
                }
                svg.innerHTML = `<path d="${d}" stroke="rgba(100,116,139,0.35)" stroke-width="1" fill="none"/>` +
                    lbl(t.x - 8, t.y - 30, 'X →', 'end') + lbl(6, margeHaut, 'Y ↑', 'start') + txt;
            }
        }))();
    }

    /**
     * Échelle : CRS.Simple rend map.distance() inexploitable — on mesure les
     * px/unité via project() et on choisit une distance « ronde » proche de
     * 100 px. `unite` : fonction renvoyant 'm' ou 'ft'.
     */
    function controleEchelle(unite) {
        const ctrl = L.control({ position: 'bottomleft' });
        ctrl.onAdd = function (map) {
            const div = L.DomUtil.create('div', 'echelle-locale');
            div.style.cssText = 'background:rgba(255,255,255,.88);padding:2px 9px;' +
                'font:600 11px monospace;color:#334155;border-radius:4px;' +
                'border:1px solid rgba(100,116,139,.4);pointer-events:none;';
            const maj = () => {
                try {
                    const c = map.getCenter(), z = map.getZoom();
                    const p1 = map.project(L.latLng(c.lat, c.lng), z);
                    const p2 = map.project(L.latLng(c.lat, c.lng + 1), z);
                    const pxUnite = Math.abs(p2.x - p1.x) || 1;
                    const pas = pasGrilleNice(100 / pxUnite);
                    const u = (typeof unite === 'function' && unite() === 'ft') ? 'ft' : 'm';
                    div.textContent = fmtCoordLocale(pas) + ' ' + u;
                    div.title = 'Échelle indicative — réseau non géoréférencé';
                } catch (_) { /* carte en cours de bascule */ }
            };
            map.on('zoomend moveend resize', maj);
            setTimeout(maj, 0);
            return div;
        };
        return ctrl;
    }

    window.GrilleLocale = { pasGrilleNice, fmtCoordLocale, creerGrille, controleEchelle };
})();
