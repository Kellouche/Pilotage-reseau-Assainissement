#!/usr/bin/env python3
"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-06
Date de modification : 2026-12-10
Objet : P2-01 — Export de l'échantillon de vérité terrain : échantillonnage
        stratifié des anomalies, page de revue HTML autonome pour
        l'hydraulicien et fusion avec les labels existants.
================================================================================

Entrée : JSON du rapport `/api/v1/qualite/analyse` (compte `anomalies`).
Sorties :
- page HTML de revue autonome (`--html`), verdicts persistés en
  localStorage et exportables en JSON ;
- échantillon JSON fusionné avec les labels déjà connus (`--echantillon`).

La catégorie `donnees_manquantes` est exclue : honnêteté déclarative,
jamais une anomalie (spec docs/05 §4).
"""
import argparse
import json
from pathlib import Path

CATEGORIES_EXCLUES = {"donnees_manquantes"}

VERDICTS = ("anomalie_reelle", "faux_positif", "a_verifier")


def cle_stable(anomalie: dict, categorie: str) -> str:
    """Clé d'appariement : cle_anomalie prioritaire, sinon composite
    id_conduite|id_amont|id_aval|categorie (identique côté métriques)."""
    if anomalie.get("cle_anomalie"):
        return anomalie["cle_anomalie"]
    return "|".join(str(anomalie.get(k) or "") for k in
                    ("id_conduite", "id_amont", "id_aval")) + f"|{categorie}"


def charger_verite(chemin: Path) -> dict:
    if not chemin.exists():
        return {"jeu": "", "entrees": []}
    return json.loads(chemin.read_text(encoding="utf-8"))


def indexer_labels(verite: dict) -> dict:
    """Indexe les labels par clé stable et par composite de secours."""
    index = {}
    for e in verite.get("entrees", []):
        for cle in {e.get("cle_anomalie"),
                    "|".join(str(e.get(k) or "") for k in
                             ("id_conduite", "id_amont", "id_aval", "categorie"))}:
            if cle:
                index[cle] = e
    return index


def _vers_entree(a: dict, categorie: str) -> dict:
    return {
        "cle_anomalie": cle_stable(a, categorie),
        "categorie": categorie,
        "id_conduite": a.get("id_conduite"),
        "id_amont": a.get("id_amont"),
        "id_aval": a.get("id_aval"),
        "severite": a.get("severite"),
        "provenance": a.get("provenance"),
        "description": a.get("description"),
        "latitude": a.get("latitude"),
        "longitude": a.get("longitude"),
    }


def echantillonner(anomalies: dict, par_categorie: int,
                   cles_forcees: set | None = None) -> list:
    """Échantillonnage déterministe (tri par clé + pas régulier) par
    catégorie. Les anomalies dont la clé figure dans `cles_forcees`
    (labels existants) sont toujours incluses."""
    echantillon = []
    cles_forcees = cles_forcees or set()
    for categorie, items in sorted(anomalies.items()):
        if categorie in CATEGORIES_EXCLUES or not isinstance(items, list):
            continue
        tries = sorted(items, key=lambda a: cle_stable(a, categorie))
        if len(tries) <= par_categorie:
            retenues = list(tries)
        else:
            pas = len(tries) / par_categorie
            retenues = [tries[int(i * pas)] for i in range(par_categorie)]
        for a in tries:
            if cle_stable(a, categorie) in cles_forcees and a not in retenues:
                retenues.append(a)
        for a in retenues:
            echantillon.append(_vers_entree(a, categorie))
    return echantillon


_HTML_GABARIT = """<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<title>Revue Vérité Terrain — {{JEU}}</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
 body{font-family:system-ui,sans-serif;margin:0;background:#f4f6f8;color:#222}
 header{position:sticky;top:0;background:#1f3a5f;color:#fff;padding:10px 16px;z-index:1000}
 header b{font-size:16px} .compteur{float:right;font-weight:600}
 .filtres{padding:8px 16px;background:#fff;border-bottom:1px solid #ddd;display:flex;gap:8px;flex-wrap:wrap;align-items:center}
 select,input[type=search]{padding:6px;border:1px solid #bbb;border-radius:4px}
 #map{height:320px;margin:8px 16px;border:1px solid #ccc;border-radius:6px}
 table{width:calc(100% - 32px);margin:8px 16px 40px;border-collapse:collapse;background:#fff}
 th,td{padding:6px 8px;border-bottom:1px solid #eee;text-align:left;font-size:13px;vertical-align:top}
 th{background:#eef2f7;position:sticky;top:52px}
 .sev-majeure{color:#b00;font-weight:600}.sev-mineure{color:#a60}
 .verdict button{margin-right:4px;padding:4px 8px;border:1px solid #bbb;border-radius:4px;background:#fff;cursor:pointer;font-size:12px}
 .verdict button.actif[data-v="anomalie_reelle"]{background:#c0392b;color:#fff;border-color:#c0392b}
 .verdict button.actif[data-v="faux_positif"]{background:#27ae60;color:#fff;border-color:#27ae60}
 .verdict button.actif[data-v="a_verifier"]{background:#e67e22;color:#fff;border-color:#e67e22}
 textarea{width:100%;font-size:12px;border:1px solid #ddd;border-radius:4px}
 .cat td{background:#dfe8f2;font-weight:600}
</style>
</head>
<body>
<header><b>Revue Vérité Terrain — {{JEU}}</b><span class="compteur" id="compteur"></span></header>
<div class="filtres">
 <select id="filtre-cat"><option value="">Toutes catégories</option></select>
 <select id="filtre-verdict"><option value="">Tous verdicts</option><option value="a_verifier">À vérifier</option><option value="anomalie_reelle">Anomalie réelle</option><option value="faux_positif">Faux positif</option></select>
 <input type="search" id="recherche" placeholder="Rechercher (id, description…)">
 <button id="exporter">Exporter les verdicts (JSON)</button>
</div>
<div id="map"></div>
<table><thead><tr><th>#</th><th>Catégorie</th><th>Sévérité</th><th>Description</th><th>Preuves</th><th>Verdict</th><th>Note</th></tr></thead><tbody id="corps"></tbody></table>
<script>
const ECHANTILLON = __ECHANTILLON__;
const STORAGE = "verite_terrain_" + ECHANTILLON.jeu;
let verdicts = JSON.parse(localStorage.getItem(STORAGE) || "{}");
const marqueurs = [];
function cle(e){return e.cle_anomalie;}
function enregistrer(e,v){verdicts[cle(e)]={verdict:v,maj:new Date().toISOString()};localStorage.setItem(STORAGE,JSON.stringify(verdicts));majCompteur();}
function majCompteur(){
 const faits=Object.keys(verdicts).length;
 document.getElementById("compteur").textContent=faits+" / "+ECHANTILLON.entrees.length+" vérifiés";
}
const selectCat=document.getElementById("filtre-cat");
[...new Set(ECHANTILLON.entrees.map(e=>e.categorie))].sort().forEach(c=>{
 const o=document.createElement("option");o.value=c;o.textContent=c+" ("+ECHANTILLON.entrees.filter(e=>e.categorie===c).length+")";selectCat.appendChild(o);});
const corps=document.getElementById("corps");
let derniereCat=null;
ECHANTILLON.entrees.forEach((e,i)=>{
 if(e.categorie!==derniereCat){derniereCat=e.categorie;
  const tr=document.createElement("tr");tr.className="cat";
  tr.innerHTML="<td colspan='7'>"+e.categorie+"</td>";corps.appendChild(tr);}
 const v=(verdicts[cle(e)]||{}).verdict||"a_verifier";
 const tr=document.createElement("tr");tr.dataset.cle=cle(e);tr.dataset.cat=e.categorie;
 tr.innerHTML=`<td>${i+1}</td><td>${e.categorie}</td>
  <td class="sev-${e.severite||'mineure'}">${e.severite||''}</td>
  <td>${e.description||''}<br><small>${e.id_conduite||''} ${e.id_amont?'amont '+e.id_amont:''} ${e.id_aval?'→ aval '+e.id_aval:''}</small></td>
  <td><small>${e.provenance||''}<br>${e.latitude!=null?e.latitude.toFixed(5)+', '+e.longitude.toFixed(5):''}</small></td>
  <td class="verdict"><button data-v="anomalie_reelle" class="${v==='anomalie_reelle'?'actif':''}">Réelle</button><button data-v="faux_positif" class="${v==='faux_positif'?'actif':''}">Faux positif</button><button data-v="a_verifier" class="${v==='a_verifier'?'actif':''}">À vérifier</button></td>
  <td><textarea rows="1" placeholder="note">${(verdicts[cle(e)]||{}).note||''}</textarea></td>`;
 tr.querySelectorAll(".verdict button").forEach(b=>b.onclick=()=>{
  enregistrer(e,b.dataset.v);
  tr.querySelectorAll(".verdict button").forEach(x=>x.classList.toggle("actif",x===b));});
 tr.querySelector("textarea").oninput=t=>{
  verdicts[cle(e)]=Object.assign(verdicts[cle(e)]||{},{verdict:v,note:t.target.value,maj:new Date().toISOString()});
  localStorage.setItem(STORAGE,JSON.stringify(verdicts));};
 corps.appendChild(tr);
 if(e.latitude!=null&&e.longitude!=null) marqueurs.push([e.latitude,e.longitude,e.categorie]);
});
try{
 const map=L.map('map').setView([36.15,1.32],11);
 const fond=L.GridLayer.extend({createTile(){const t=document.createElement('canvas'),s=this.getTileSize();t.width=s.x;t.height=s.y;const c=t.getContext('2d');c.fillStyle='#f8fafc';c.fillRect(0,0,s.x,s.y);c.strokeStyle='#dbe3ec';c.lineWidth=1;c.strokeRect(.5,.5,s.x-1,s.y-1);return t;}});
 new fond({tileSize:64}).addTo(map);
 L.control.attribution({prefix:false}).addTo(map).addAttribution('Fond neutre — positions GPS des anomalies');
 marqueurs.forEach(m=>L.circleMarker(m.slice(0,2),{radius:5,color:'#1f3a5f'}).addTo(map).bindPopup(m[2]));
}catch(err){document.getElementById('map').innerHTML='<p style="padding:8px">Carte indisponible (hors ligne ?) — le tableau reste fonctionnel.</p>';}
function filtre(){
 const cat=selectCat.value,ver=document.getElementById("filtre-verdict").value,q=document.getElementById("recherche").value.toLowerCase();
 document.querySelectorAll("#corps tr:not(.cat)").forEach(tr=>{
  const e=ECHANTILLON.entrees.find(x=>cle(x)===tr.dataset.cle)||{};
  const v=(verdicts[tr.dataset.cle]||{}).verdict||"a_verifier";
  tr.style.display=((!cat||tr.dataset.cat===cat)&&(!ver||v===ver)&&(!q||(tr.textContent||'').toLowerCase().includes(q)))?'':'none';});
}
[selectCat,document.getElementById("filtre-verdict"),document.getElementById("recherche")].forEach(x=>x.oninput=filtre);
document.getElementById("exporter").onclick=()=>{
 const entrees=ECHANTILLON.entrees.map(e=>({cle_anomalie:cle(e),categorie:e.categorie,verdict:(verdicts[cle(e)]||{}).verdict||"a_verifier",note:(verdicts[cle(e)]||{}).note||"",source:"revue_hydraulicien",verifie_le:new Date().toISOString().slice(0,10)}));
 const blob=new Blob([JSON.stringify({jeu:ECHANTILLON.jeu,entrees},null,2)],{type:"application/json"});
 const a=document.createElement("a");a.href=URL.createObjectURL(blob);a.download="verite_terrain_revue.json";a.click();};
majCompteur();
</script>
</body>
</html>
"""


def generer_html(echantillon: dict, jeu: str, chemin: Path) -> None:
    payload = json.dumps(echantillon, ensure_ascii=False)
    html = _HTML_GABARIT.replace("{{JEU}}", jeu).replace("__ECHANTILLON__", payload)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(html, encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--analyse", required=True, type=Path,
                    help="JSON du rapport /api/v1/qualite/analyse")
    ap.add_argument("--verite", type=Path,
                    default=Path("tests/data/verite_terrain/verite_terrain.ville.json"))
    ap.add_argument("--par-categorie", type=int, default=12,
                    help="Nombre max d'anomalies échantillonnées par catégorie")
    ap.add_argument("--html", type=Path,
                    default=Path("docs/revue/verite_terrain.html"))
    ap.add_argument("--echantillon", type=Path, default=None,
                    help="JSON de sortie de l'échantillon (optionnel)")
    args = ap.parse_args()

    rapport = json.loads(args.analyse.read_text(encoding="utf-8"))
    anomalies = rapport.get("anomalies") or {}
    jeu = rapport.get("project_name") or args.analyse.stem

    verite = charger_verite(args.verite)
    labels = indexer_labels(verite)

    # Forcer l'inclusion de toute anomalie déjà labellisée (clés détectées
    # ∩ clés des labels) — les cas témoins ne doivent jamais être ratés
    # par l'échantillonnage.
    cles_detectees = set()
    for cat, items in anomalies.items():
        if cat in CATEGORIES_EXCLUES or not isinstance(items, list):
            continue
        for a in items:
            cles_detectees.add(cle_stable(a, cat))
    cles_forcees = {
        cle for e in verite.get("entrees", [])
        for cle in {e.get("cle_anomalie"),
                    "|".join(str(e.get(k) or "") for k in
                             ("id_conduite", "id_amont", "id_aval"))
                    + f"|{e.get('categorie', '')}"}
        if cle in cles_detectees
    }

    echantillon = echantillonner(anomalies, args.par_categorie, cles_forcees)
    connus = 0
    for e in echantillon:
        label = labels.get(e["cle_anomalie"])
        if label:
            connus += 1
            e["verdict"] = label.get("verdict", "a_verifier")
            e["source"] = label.get("source", "")
            e["note"] = label.get("note", "")
        else:
            e.setdefault("verdict", "a_verifier")
            e.setdefault("source", "echantillon")
            e.setdefault("note", "")

    sortie = {
        "jeu": jeu,
        "genere_le": rapport.get("date_analyse", ""),
        "nb_entrees": len(echantillon),
        "nb_deja_labellisees": connus,
        "entrees": echantillon,
    }

    generer_html(sortie, jeu, args.html)
    print(f"[export] {len(echantillon)} anomalies échantillonnées "
          f"({connus} déjà labellisées) -> {args.html}")

    if args.echantillon:
        args.echantillon.parent.mkdir(parents=True, exist_ok=True)
        args.echantillon.write_text(
            json.dumps(sortie, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[export] échantillon JSON -> {args.echantillon}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
