/**
 * =============================================================================
 * Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
 * Auteur : Dr Abdelhakim KELLOUCHE
 * Date de création : 2026-12-03
 * Date de modification : 2026-12-03
 * Objet : Outil « ciseau » de déconnexion manuelle d'exutoires (P2-21) —
 *        exclusions et exutoires secondaires par projet, recalcul des
 *        bassins après chaque modification.
 * =============================================================================
 */
(function () {
    'use strict';

    const ETAT = {
        actif: false,
        exutoires: null,   // cache GET /api/v1/clusters/exutoires
        markerPick: null,
    };

    function _token() {
        return localStorage.getItem('swmm_access_token') || '';
    }

    function _fetchJson(url, options) {
        const headers = Object.assign({ 'Authorization': 'Bearer ' + _token() }, (options && options.headers) || {});
        if (options && options.body && !headers['Content-Type']) headers['Content-Type'] = 'application/json';
        return fetch(url, Object.assign({}, options, { headers: headers, credentials: 'include' })).then(r => {
            if (!r.ok) return r.json().then(j => Promise.reject(new Error(j.detail || ('HTTP ' + r.status))));
            return r.json();
        });
    }

    function _carte() {
        return window.carte || window.map || null;
    }

    // ---------------------------------------------------------------
    // Chargement / mise à jour des exutoires + overrides
    // ---------------------------------------------------------------
    function chargerExutoires() {
        return _fetchJson('/api/v1/clusters/exutoires')
            .then(res => { ETAT.exutoires = res; return res; })
            .catch(err => {
                console.warn('[ciseau] Chargement exutoires impossible:', err);
                ETAT.exutoires = null;
                return null;
            });
    }

    function _sauvegarderOverrides(overrides) {
        return _fetchJson('/api/v1/clusters/exutoires/overrides', {
            method: 'PUT',
            body: JSON.stringify(overrides),
        }).then(() => chargerExutoires());
    }

    function _basculerDansListe(liste, id) {
        const set = new Set((liste || []).map(String));
        if (set.has(String(id))) set.delete(String(id)); else set.add(String(id));
        return Array.from(set);
    }

    function _recalculerBassins() {
        if (typeof window.lancerPartitionnementBassins === 'function') {
            window.lancerPartitionnementBassins(null, 'Recalcul des bassins après modification des exutoires…', true, true);
        }
    }

    // ---------------------------------------------------------------
    // UI : bannière + curseur
    // ---------------------------------------------------------------
    function _banniere(texte) {
        let b = document.getElementById('ciseau-exutoire-banniere');
        if (!b) {
            b = document.createElement('div');
            b.id = 'ciseau-exutoire-banniere';
            b.style.cssText = 'position:fixed;top:70px;left:50%;transform:translateX(-50%);z-index:5000;' +
                'background:linear-gradient(135deg,#0e7490,#155e75);color:#fff;padding:10px 18px;border-radius:10px;' +
                'font-size:0.82rem;font-weight:700;box-shadow:0 8px 24px rgba(0,0,0,0.45);display:flex;gap:12px;align-items:center;';
            document.body.appendChild(b);
        }
        b.innerHTML = '<i class="fas fa-cut"></i><span>' + texte + '</span>' +
            '<button onclick="window.basculerCiseauExutoires()" style="background:rgba(255,255,255,0.15);border:none;color:#fff;border-radius:6px;padding:4px 10px;cursor:pointer;font-weight:700;">✕</button>';
        b.style.display = 'flex';
    }

    function _masquerBanniere() {
        const b = document.getElementById('ciseau-exutoire-banniere');
        if (b) b.style.display = 'none';
        const mapEl = document.getElementById('map');
        if (mapEl) mapEl.style.cursor = '';
    }

    // ---------------------------------------------------------------
    // Popup d'action au clic sur un nœud
    // ---------------------------------------------------------------
    function _statutNoeud(noeudId) {
        const res = ETAT.exutoires;
        if (!res) return { connu: false };
        const ex = (res.exutoires || []).find(e => String(e.id) === String(noeudId));
        const ov = res.overrides || {};
        const exclu = (ov.exclus || []).map(String).includes(String(noeudId));
        const sec = (ov.secondaires || []).map(String).includes(String(noeudId));
        return { connu: !!ex, exutoire: ex || null, exclu: exclu, secondaire: sec };
    }

    function _popupActions(carte, latlng, noeud, statut) {
        const actions = [];
        const ov = (ETAT.exutoires && ETAT.exutoires.overrides) || { exclus: [], secondaires: [] };
        const nom = noeud.nom || noeud.id;

        if (statut.exclu) {
            actions.push({ label: '↩ Reconnecter cet exutoire', couleur: '#34d399', fn: () => {
                const exclus = _basculerDansListe(ov.exclus, noeud.id);
                return _sauvegarderOverrides({ exclus: exclus, secondaires: ov.secondaires })
                    .then(() => { _toast('Exutoire reconnecté — bassins recalculés.'); _recalculerBassins(); });
            }});
        } else if (statut.connu || statut.secondaire) {
            if (!statut.exclu) {
                actions.push({ label: '✂ Déconnecter cet exutoire', couleur: '#f87171', fn: () => {
                    const exclus = _basculerDansListe(ov.exclus, noeud.id);
                    const secondaires = (ov.secondaires || []).filter(s => String(s) !== String(noeud.id));
                    return _sauvegarderOverrides({ exclus: exclus, secondaires: secondaires })
                        .then(() => { _toast('Exutoire déconnecté — bassins recalculés.'); _recalculerBassins(); });
                }});
            }
            if (statut.secondaire) {
                actions.push({ label: '↩ Retirer l\'exutoire secondaire', couleur: '#fbbf24', fn: () => {
                    const secondaires = _basculerDansListe(ov.secondaires, noeud.id);
                    return _sauvegarderOverrides({ exclus: ov.exclus, secondaires: secondaires })
                        .then(() => { _toast('Exutoire secondaire retiré — bassins recalculés.'); _recalculerBassins(); });
                }});
            } else {
                actions.push({ label: '＋ Déclarer exutoire secondaire', couleur: '#38bdf8', fn: () => {
                    const secondaires = _basculerDansListe(ov.secondaires, noeud.id);
                    return _sauvegarderOverrides({ exclus: ov.exclus, secondaires: secondaires })
                        .then(() => { _toast('Exutoire secondaire déclaré — bassins recalculés.'); _recalculerBassins(); });
                }});
            }
        } else {
            // Nœud générique : seule la déclaration secondaire est pertinente.
            actions.push({ label: '＋ Déclarer exutoire secondaire', couleur: '#38bdf8', fn: () => {
                const secondaires = _basculerDansListe(ov.secondaires, noeud.id);
                return _sauvegarderOverrides({ exclus: ov.exclus, secondaires: secondaires })
                    .then(() => { _toast('Exutoire secondaire déclaré — bassins recalculés.'); _recalculerBassins(); });
            }});
        }

        let html = '<div style="font-size:0.8rem;font-weight:700;color:#e2e8f0;margin-bottom:6px;">✂ ' +
            String(nom).replace(/[<>&"]/g, '') + '</div>' +
            '<div style="font-size:0.7rem;color:#94a3b8;margin-bottom:8px;">Nœud ' + String(noeud.id) +
            (statut.exutoire ? ' • ' + (statut.exutoire.libelle_type || statut.exutoire.type || '') : ' • nœud générique') + '</div>';
        actions.forEach((a, i) => {
            html += '<button data-idx="' + i + '" style="display:block;width:100%;margin:4px 0;padding:7px 10px;border-radius:7px;' +
                'border:1px solid ' + a.couleur + ';background:rgba(255,255,255,0.05);color:' + a.couleur +
                ';font-size:0.76rem;font-weight:700;cursor:pointer;text-align:left;">' + a.label + '</button>';
        });
        html += '<div style="font-size:0.68rem;color:#64748b;margin-top:6px;">Ciseau exutoires : les bassins sont recalculés automatiquement.</div>';

        const popup = L.popup({ closeButton: true, className: 'ciseau-popup' }).setLatLng(latlng).setContent(html);
        popup.on('add', () => {
            setTimeout(() => {
                popup.getElement().querySelectorAll('button[data-idx]').forEach(btn => {
                    btn.addEventListener('click', () => {
                        carte.closePopup(popup);
                        actions[parseInt(btn.getAttribute('data-idx'), 10)].fn()
                            .catch(err => _toast('Erreur : ' + err.message, true));
                    });
                });
            }, 0);
        });
        popup.openOn(carte);
    }

    function _toast(msg, erreur) {
        if (typeof window.dialogueAlerte === 'function') {
            window.dialogueAlerte(msg, erreur ? 'erreur' : 'succes');
        } else {
            alert(msg);
        }
    }

    // ---------------------------------------------------------------
    // Mode ciseau
    // ---------------------------------------------------------------
    function _surClicCarte(e) {
        if (!ETAT.actif) return;
        const carte = _carte();
        if (!carte) return;
        carte.closePopup();
        _fetchJson('/api/v1/clusters/exutoires/snap', {
            method: 'POST',
            body: JSON.stringify({ lng: e.latlng.lng, lat: e.latlng.lat }),
        }).then(noeud => {
            if (!ETAT.actif) return;
            if (ETAT.markerPick) { carte.removeLayer(ETAT.markerPick); }
            ETAT.markerPick = L.circleMarker([e.latlng.lat, e.latlng.lng], {
                radius: 7, color: '#f472b6', weight: 3, fillOpacity: 0.4,
            }).addTo(carte);
            const statut = _statutNoeud(noeud.id);
            _popupActions(carte, e.latlng, noeud, statut);
        }).catch(err => {
            if (window.dialogueAlerte) window.dialogueAlerte(err.message || 'Aucun nœud à proximité', 'info');
        });
    }

    function activer() {
        const carte = _carte();
        if (!carte) { _toast('Carte non initialisée', true); return; }
        ETAT.actif = true;
        if (!ETAT._handlerClic) {
            ETAT._handlerClic = _surClicCarte;
            carte.on('click', ETAT._handlerClic);
        }
        const mapEl = document.getElementById('map');
        if (mapEl) mapEl.style.cursor = 'crosshair';
        _banniere('Ciseau exutoires actif — cliquez un nœud du réseau pour le déconnecter ou le déclarer exutoire secondaire.');
        chargerExutoires();
    }

    function desactiver() {
        const carte = _carte();
        ETAT.actif = false;
        if (ETAT.markerPick && carte) { carte.removeLayer(ETAT.markerPick); ETAT.markerPick = null; }
        if (carte) carte.closePopup();
        _masquerBanniere();
    }

    window.basculerCiseauExutoires = function () {
        if (ETAT.actif) desactiver(); else activer();
        return ETAT.actif;
    };

    window._ciseauExutoireDesactiver = desactiver;
    window._ciseauExutoireStatut = function () { return ETAT.actif; };
})();
