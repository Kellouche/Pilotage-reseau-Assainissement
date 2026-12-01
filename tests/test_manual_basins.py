"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-11-08
Objet : Tests de création et d'édition manuelle de bassins versants
================================================================================
"""

def test_manual_basin_crud(tmp_path, monkeypatch):
    # P1-46 : le stockage primaire est la table bassins_manuels (DB) ; le
    # monkeypatch fichier ne sert plus que de repli hors-ligne. On garde un
    # org_id unique par exécution pour isoler les lignes persistées en base.
    import uuid
    org_id = f"org_test_{uuid.uuid4().hex[:12]}"
    test_overrides = tmp_path / "manual_overrides_test.json"
    import src.infrastructure.persistance_manuelle as pm
    monkeypatch.setattr(pm, "OVERRIDES_FILE", test_overrides)
    monkeypatch.setattr(pm, "DATA_DIR", tmp_path)

    from unittest.mock import MagicMock

    from api.core.security import TenantContext
    from api.routes.clusters import delete_cluster_manual_basin, get_cluster_manual_basins, save_cluster_manual_basin

    mock_org = MagicMock()
    mock_org.id = org_id
    ctx = TenantContext(actor=None, org=mock_org, role="admin")

    # 1. Sauvegarder un bassin manuel via l'API
    payload = {
        "conduites": ["T1", "T2"],
        "nom": "Bassin Industriel Manuel",
        "exutoire": {"nom": "Exutoire Rivière", "type": "rejet", "latlng": {"lat": 36.7, "lng": 3.05}}
    }
    data = save_cluster_manual_basin(payload, ctx=ctx)
    assert data["nom"] == "Bassin Industriel Manuel"
    assert "id" in data
    bassin_id = data["id"]

    # 2. Lister les bassins manuels
    bassins = get_cluster_manual_basins(ctx=ctx)
    assert len(bassins) == 1
    assert bassins[0]["id"] == bassin_id

    # 3. Supprimer le bassin manuel (test avec identifiant M_1 ou entier)
    del_res = delete_cluster_manual_basin(f"M_{bassin_id}", ctx=ctx)
    assert del_res["status"] == "ok"

    # 4. Vérifier la liste vide après suppression
    bassins_after = get_cluster_manual_basins(ctx=ctx)
    assert len(bassins_after) == 0


