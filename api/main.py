"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-04-20
Date de modification : 2026-12-15
Objet : Application FastAPI principale, middlewares, CORS et montage des routeurs
================================================================================
"""

import os

# Stabilisation mémoire OpenBLAS / OpenMP sur Windows
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")

import asyncio
import logging
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

import jinja2

logger = logging.getLogger("swmm_platform.api")
from config.settings import (
    APP_DESCRIPTION,
    APP_NAME,
    APP_VERSION,
    env,
    is_test_runtime,
    settings,
)
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from api.core.masquage_chemins import MasquageCheminsMiddleware
from api.database import get_db, init_db
from api.routes import (
    admin,
    aide,
    apports,
    apports_read,
    apports_write,
    artifacts,
    audit,
    auth,
    auth_profile,
    aux_layers,
    clusters,
    corrections,
    corrections_suggestions,
    couches_config,
    extractions,
    garde_fou,
    jobs,
    layers,
    licensing,
    mapping_colonnes,
    mnt,
    network,
    network_datasets,
    network_export_geojson,
    network_geo,
    network_raccordement,
    organization,
    qualite,
    qualite_conduites,
    qualite_config,
    qualite_scores,
    simulations,
    simulations_bassin,
    simulations_consultation,
    simulations_exports,
    simulations_hydro,
    simulations_profil,
    simulations_run,
    simulations_scenarios,
    sync,
    terrain,
)

# ============================================================
# LIFESPAN (démarrage/arrêt)
# ============================================================

@asynccontextmanager
async def lifespan(app: FastAPI):
    _is_test = is_test_runtime()

    if not _is_test:
        # P1-50 — journalisation structurée JSON (prod) / texte (dev)
        from api.core.logging_config import configure_logging
        configure_logging()

        # P1-54 — suivi d'erreurs externe (Sentry) si SENTRY_DSN défini
        from api.core.error_tracking import initialiser_suivi_erreurs
        initialiser_suivi_erreurs()

        # Démarrage
        if settings.app_env == "production":
            # P1-35 : le schéma est géré exclusivement par Alembic
            # (entrypoint conteneur : `alembic upgrade head`). Pas de
            # create_all ni de migrations douces implicites en production.
            logger.info("Mode production — schéma Alembic (upgrade head requis au déploiement)")
        else:
            logger.info("Initialisation de la base de données...")
            try:
                init_db()
                logger.info("Base de données prête")
            except Exception as e:
                logger.error("ERREUR DB: %s", e)
                logger.warning("L'API démarrera sans DB (mode démo)")

        # Warm-up asynchrone du graphe — P3-31 : sur les GPKG effectifs des
        # projets actifs (clés réellement utilisées par les simulations),
        # et non plus sur la clé « default » qu'aucun appel n'emploie.
        async def warmup_graph():
            try:
                from api.services.prechauffage_graphe_service import prechauffer_graphes
                await asyncio.to_thread(prechauffer_graphes)
                logger.info("Cache graphe prêt")
            except Exception as e:
                logger.error("ERREUR warmup graphe: %s", e)

        # Warm-up asynchrone des couches GeoJSON
        async def warmup_layers():
            try:
                demo_path = Path("data/demo_reseau.gpkg")
                if demo_path.exists():
                    logger.info("Données de démonstration prêtes")
            except Exception as e:
                logger.error("ERREUR warmup couches: %s", e)

        asyncio.create_task(warmup_graph())
        asyncio.create_task(warmup_layers())
        if settings.est_mode_demo:  # P6-07 : purge des essais échus (sans beat)
            from api.services.purge_demo_service import boucle_purge_demo
            asyncio.create_task(boucle_purge_demo())

    yield
    if not _is_test:
        logger.info("Arrêt de l'API")


# ============================================================
# APPLICATION FASTAPI
# ============================================================

app = FastAPI(
    title=APP_NAME,
    version=APP_VERSION,
    description=APP_DESCRIPTION,
    lifespan=lifespan
)

# Montage des fichiers statiques (JS, CSS, Images)
# Montage des fichiers statiques (JS, CSS, Images)
app.mount("/static", StaticFiles(directory="static"), name="static")

# CORS — P0-03 : liste blanche explicite, plus de "*" avec credentials.
# Origines lues depuis CORS_ALLOWED_ORIGINS (séparées par des virgules) ;
# à défaut, les origines de développement locales.
_cors_origines_env = settings.cors_allowed_origins
origins = [o.strip() for o in _cors_origines_env.split(",") if o.strip()] or [
    "http://localhost:5000",
    "http://localhost:3000",
    "http://localhost:19006",
    "http://localhost:5004",
    "http://127.0.0.1:5004",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With", "X-CSRF-Token",
                   "X-Request-ID", "X-Organization-Id", "Accept"],
)

# P0-23 : aucune réponse JSON ne révèle un chemin absolu du serveur.
app.add_middleware(MasquageCheminsMiddleware)


@app.middleware("http")
async def catch_cancelled_error_middleware(request: Request, call_next):
    """Intercepte proprement l'annulation des requêtes HTTP en cours lors d'un arrêt Ctrl+C."""
    try:
        return await call_next(request)
    except (asyncio.CancelledError, KeyboardInterrupt):
        return Response(status_code=503)


@app.middleware("http")
async def anti_cache_static_middleware(request: Request, call_next):
    """
    Désactive strictement la mise en cache navigateur sur les assets statiques (/static/),
    les pages HTML et les endpoints de données pour garantir une fraîcheur temps réel immédiate.
    """
    response = await call_next(request)
    path = request.url.path
    content_type = response.headers.get("content-type", "")
    if (path.startswith("/static/") or path == "/" or path.startswith("/api/")
            or content_type.startswith("text/html")):
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


# Hôte canonique : `localhost` et `127.0.0.1` sont des origines distinctes
# pour le navigateur (cookies et localStorage non partagés) → sessions
# « 401 croisées » en dev. On redirige les alias locaux vers l'hôte
# canonique (APP_CANONICAL_HOST, défaut 127.0.0.1) pour unifier la session.
_CANONICAL_HOST = settings.app_canonical_host.strip() or "127.0.0.1"
_LOCAL_HOST_ALIASES = {"localhost", "::1", "[::1]"}


@app.middleware("http")
async def canonical_host_redirect_middleware(request: Request, call_next):
    """GET/HEAD sur un alias local (localhost, ::1) → 301 vers l'hôte canonique."""
    if request.method in ("GET", "HEAD"):
        host = (request.headers.get("host") or "").split(":")[0].strip("[]").lower()
        if host in _LOCAL_HOST_ALIASES and host != _CANONICAL_HOST:
            port = request.url.port
            netloc = f"{_CANONICAL_HOST}:{port}" if port else _CANONICAL_HOST
            target = request.url.replace(netloc=netloc)
            return RedirectResponse(url=str(target), status_code=301)
    return await call_next(request)


@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    """
    P1-51 — propager/générer X-Request-ID : reprise de l'en-tête client si
    présent (borné), sinon UUID ; contexte contextvars pour les logs JSON et
    en-tête de réponse pour la corrélation côté client.
    """
    from api.core.request_context import contexte_requete, request_id_depuis_headers
    debut = asyncio.get_event_loop().time()
    with contexte_requete(request_id=request_id_depuis_headers(request.headers)) as rid:
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        try:
            logger.info(
                "%s %s -> %s",
                request.method, request.url.path, response.status_code,
                extra={
                    "route": f"{request.method} {request.url.path}",
                    "duration_ms": round((asyncio.get_event_loop().time() - debut) * 1000, 1),
                })
        except Exception:
            pass
        return response


# P1-53 — Métriques Prometheus : compteurs/durées HTTP + sondes métier.
@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    from api.core.metrics import (
        HTTP_IN_FLIGHT,
        observer_requete,
        route_label,
    )
    if request.url.path == "/metrics":
        return await call_next(request)
    HTTP_IN_FLIGHT.inc()
    debut = time.perf_counter()
    try:
        response = await call_next(request)
    finally:
        HTTP_IN_FLIGHT.dec()
    try:
        observer_requete(
            request.method, route_label(request.url.path),
            response.status_code, time.perf_counter() - debut,
        )
    except Exception:
        pass
    return response


# P0-06 — Protection CSRF (double-submit cookie). Une requête mutante /api/
# authentifiée par COOKIE access_token (sans Bearer) doit renvoyer l'en-tête
# X-CSRF-Token identique au cookie csrf_token posé à la connexion. Les appels
# Bearer (mobile, clés API, fetch front) sont exemptés.
_METHODES_MUTANTES = {"POST", "PUT", "PATCH", "DELETE"}


@app.middleware("http")
async def csrf_protection_middleware(request: Request, call_next):
    # /api/v1/auth/ exempté : ce sont les endpoints qui ÉTABLISSENT la
    # session (login, register, verify, refresh) — un cookie de session
    # périmé ne doit pas empêcher la reconnexion (deadlock CSRF).
    if (request.method in _METHODES_MUTANTES
            and request.url.path.startswith("/api/")
            and not request.url.path.startswith("/api/v1/auth/")
            and not request.headers.get("authorization")
            and "access_token" in request.cookies):
        cookie_csrf = request.cookies.get("csrf_token", "")
        header_csrf = request.headers.get("x-csrf-token", "")
        if (not cookie_csrf or not header_csrf
                or not secrets.compare_digest(cookie_csrf, header_csrf)):
            return JSONResponse(
                status_code=403,
                content={"detail": "Jeton CSRF manquant ou invalide."},
            )
    response = await call_next(request)
    # Auto-guérison : une session cookie-auth ancienne (antérieure à P0-06 ou
    # cookie perdu) n'a pas de csrf_token — on en pose un sur la réponse pour
    # que les mutations suivantes passent (le jeton n'est pas lié à la
    # session : il suffit qu'il soit lu par le JS et renvoyé à l'identique).
    try:
        if ("access_token" in request.cookies
                and not request.cookies.get("csrf_token")):
            from api.core.auth import REFRESH_TOKEN_EXPIRE_DAYS
            from api.routes.auth import _parametres_cookies
            secure, samesite = _parametres_cookies()
            response.set_cookie(
                key="csrf_token",
                value=secrets.token_urlsafe(32),
                max_age=REFRESH_TOKEN_EXPIRE_DAYS * 24 * 3600,
                httponly=False,
                samesite=samesite,
                secure=secure,
                path="/",
            )
    except Exception:
        pass
    return response


# P0-07 — En-têtes de sécurité HTTP. La CSP autorise les CDN actuellement
# utilisés (Leaflet/Chart.js/Bootstrap/KaTeX/fonts) et les tuiles SIG ;
# 'unsafe-inline' reste requis tant que les gestionnaires onclick= inline
# existent dans les templates (24 fichiers) — à durcir en P3 avec les CDN.
_CSP = (
    "default-src 'self'; "
    "script-src 'self' 'unsafe-inline' "
    "https://unpkg.com https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; "
    "style-src 'self' 'unsafe-inline' "
    "https://fonts.googleapis.com https://cdnjs.cloudflare.com "
    "https://cdn.jsdelivr.net https://unpkg.com; "
    "font-src 'self' https://fonts.gstatic.com https://cdnjs.cloudflare.com; "
    "img-src 'self' data: blob: https://unpkg.com "
    "https://tile.openstreetmap.org https://*.tile.openstreetmap.org "
    "https://server.arcgisonline.com; "
    "connect-src 'self' ws: wss: "
    "https://unpkg.com https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; "
    "worker-src 'self' blob:; "
    # 'self' et non 'none' : le cockpit embarque /qualite dans une iframe
    # same-origin (#iframe-qualite) — 'none'/DENY rendaient l'onglet vide.
    "frame-ancestors 'self'; "
    "base-uri 'self'; "
    "form-action 'self'"
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    """Pose les en-têtes de sécurité sur toutes les réponses (P0-07)."""
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = _CSP
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    # HSTS uniquement hors développement (inutile — voire gênant — en HTTP local)
    if env("APP_ENV", "development") != "development":
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )
    return response


# ============================================================
# ROOT & HEALTH
# ============================================================

# ============================================================
# AUTH HELPER FOR WEB VIEWS
# ============================================================

def _get_authenticated_user(request: Request, db):
    """Extrait l'utilisateur connecté via cookie ou Bearer token (sans lever d'exception)."""
    from api.core.auth import decode_token
    from api.models import User

    token = request.cookies.get("access_token")
    if not token:
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ", 1)[1].strip()

    # 1. Tenter avec access_token
    if token:
        try:
            payload = decode_token(token)
            if payload and payload.get("sub"):
                user = db.query(User).filter(User.id == payload["sub"], User.is_active.is_(True)).first()
                if user and user.email_verified:
                    return user
        except Exception:
            pass

    # 2. Fallback avec refresh_token (pour maintenir la session active sur F5 / réouverture)
    refresh_token = request.cookies.get("refresh_token")
    if refresh_token:
        try:
            payload = decode_token(refresh_token)
            if payload and payload.get("sub"):
                user = db.query(User).filter(User.id == payload["sub"], User.is_active.is_(True)).first()
                if user and user.email_verified:
                    return user
        except Exception:
            pass

    return None


# ============================================================
# ROOT, AUTH & MARKETING PAGES
# ============================================================

@app.get("/", response_class=HTMLResponse)
def read_root(request: Request, db=Depends(get_db)):
    """
    Page d'accueil : vitrine SaaS publique pour les visiteurs,
    redirection automatique vers le cockpit /cockpit pour les utilisateurs connectés.
    """
    user = _get_authenticated_user(request, db)
    if user:
        return RedirectResponse(url="/cockpit", status_code=302)

    landing_path = Path("templates/landing.html")
    if landing_path.exists():
        with open(landing_path, encoding="utf-8") as f:
            return HTMLResponse(content=f.read())

_jinja_env = jinja2.Environment(
    loader=jinja2.FileSystemLoader("templates"),
    autoescape=True
)

def _render_cockpit_html(template_name: str = "index.html") -> str:
    template = _jinja_env.get_template(template_name)
    return template.render()

    index_path = Path("templates/index.html")
    if index_path.exists():
        try:
            return HTMLResponse(content=_render_cockpit_html("index.html"))
        except Exception:
            with open(index_path, encoding="utf-8") as f:
                return HTMLResponse(content=f.read())

    return HTMLResponse("<h1>SWMM Platform</h1><p>Consultez la <a href='/docs'>Documentation API Swagger</a>.</p>")


@app.get("/login", response_class=HTMLResponse)
def page_login(request: Request, db=Depends(get_db)):
    """Page de connexion utilisateur."""
    user = _get_authenticated_user(request, db)
    if user:
        return RedirectResponse(url="/cockpit", status_code=302)
    path = Path("templates/auth/login.html")
    if path.exists():
        return HTMLResponse(content=path.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>Page de connexion introuvable</h1>", status_code=404)


@app.get("/register", response_class=HTMLResponse)
def page_register(request: Request, db=Depends(get_db)):
    """Page d'inscription et de création d'organisation."""
    user = _get_authenticated_user(request, db)
    if user:
        return RedirectResponse(url="/cockpit", status_code=302)
    path = Path("templates/auth/register.html")
    if path.exists():
        return HTMLResponse(content=path.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>Page d'inscription introuvable</h1>", status_code=404)


@app.get("/logout")
def page_logout():
    """Déconnexion de session et suppression des cookies."""
    response = RedirectResponse(url="/login", status_code=302)
    response.delete_cookie(key="access_token", path="/")
    response.delete_cookie(key="refresh_token", path="/")
    return response


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    return Response(status_code=204)


@app.get("/pricing", include_in_schema=False)
@app.get("/tarifs", include_in_schema=False)
def page_pricing():
    """P6-02 : plus de grille tarifaire publique — seule la Version Démo existe."""
    return RedirectResponse(url="/#essai", status_code=302)


# ============================================================
# COCKPIT & PAGES TECHNIQUES
# ============================================================

@app.get("/cockpit", response_class=HTMLResponse)
@app.get("/map", response_class=HTMLResponse)
def get_cockpit(request: Request, db=Depends(get_db)):
    """Cockpit hydraulique et cartographie interactive Leaflet (réservé aux membres authentifiés)."""
    user = _get_authenticated_user(request, db)
    if not user:
        return RedirectResponse(url="/login?next=/cockpit", status_code=302)

    template_path = Path("templates/index.html")
    if not template_path.exists():
        template_path = Path("templates/map.html")
    if template_path.exists():
        try:
            return HTMLResponse(content=_render_cockpit_html(template_path.name))
        except Exception:
            with open(template_path, encoding="utf-8") as f:
                return HTMLResponse(content=f.read())
    return HTMLResponse(content="<h1>Erreur: Template cockpit non trouvé</h1>", status_code=404)


@app.get("/api/info")
def get_api_info():
    """Métadonnées JSON de l'application."""
    return {
        "application": APP_NAME,
        "version": APP_VERSION,
        "status": "running",
        "documentation": "/docs",
        "endpoints": {
            "regards": "/api/v1/network/regards",
            "conduites": "/api/v1/network/conduites",
            "rejets": "/api/v1/network/rejets",
            "clusters": "/api/v1/clusters",
            "simulations": "/api/v1/simulations",
            "jobs": "/api/v1/jobs",
            "artifacts": "/api/v1/artifacts",
            "sync": "/api/v1/sync",
            "visualisation": "/map",
            "qualite": "/qualite",
            "tunnel": "/tunnel"
        }
    }


@app.get("/health")
def health_check(db=Depends(get_db)):
    try:
        from api.routes.clusters import get_graph_status
        graph_status = get_graph_status()
    except Exception:
        graph_status = "unknown"

    try:
        from sqlalchemy import text
        db.execute(text("SELECT 1"))
        db_status = "connected"
    except Exception as e:
        db_status = f"error: {str(e)}"

    return {
        "status": "healthy" if db_status == "connected" else "degraded",
        "database": db_status,
        "graph_cache": graph_status,
        "api": "ok"
    }


@app.get("/ready")
def ready_check(db=Depends(get_db)):
    """
    P1-52 — sonde de disponibilité : base, Redis, stockage, worker Celery.
    - `healthy` : toutes les dépendances critiques répondent ;
    - `degraded` : une dépendance non bloquante est en cause (détail `checks`) ;
    - `unhealthy` : la base est injoignable (impossible de servir les requêtes).
    """
    from sqlalchemy import text

    checks: dict = {}
    pire = "healthy"

    def _degrade(cle: str, detail: str):
        nonlocal pire
        checks[cle] = {"status": "error", "detail": detail}
        if pire == "healthy":
            pire = "degraded"

    # 1. Base de données — critique
    try:
        db.execute(text("SELECT 1"))
        checks["database"] = {"status": "ok"}
    except Exception as e:
        checks["database"] = {"status": "error", "detail": str(e)[:200]}
        return JSONResponse(
            {"status": "unhealthy", "checks": checks}, status_code=503)

    # 2. Redis (broker + rate-limit partagé) — non bloquant (repli mémoire)
    # P6-01 : mode Démo = pas de Redis (limiteur en mémoire), sonde ignorée.
    if settings.est_mode_demo:
        checks["redis"] = {"status": "ignoré", "detail": "mode démo"}
    else:
        try:
            from api.core.rate_limit import _client_redis
            client = _client_redis()
            if client is not None and client.ping():
                checks["redis"] = {"status": "ok"}
            else:
                _degrade("redis", "client indisponible ou pas de réponse")
        except Exception as e:
            _degrade("redis", str(e)[:200])

    # 3. Stockage artefacts — sonde écriture/suppression d'une clé technique
    try:
        from api.core.storage import get_storage
        store = get_storage()
        cle_sonde = "__healthcheck__/probe.txt"
        store.put_bytes(cle_sonde, b"ok")
        store.delete(cle_sonde)
        checks["storage"] = {"status": "ok", "backend": type(store).__name__}
    except Exception as e:
        _degrade("storage", str(e)[:200])

    # 4. Worker Celery joignable — non bloquant (les jobs restent 'pending')
    if settings.est_mode_demo:
        checks["celery_workers"] = {"status": "ignoré", "detail": "mode démo (tâches en processus)"}
    else:
        try:
            from workers.celery_app import celery_app
            reponses = celery_app.control.inspect(timeout=1.0).ping() or {}
            if reponses:
                checks["celery_workers"] = {"status": "ok", "workers": len(reponses)}
            else:
                _degrade("celery_workers", "aucun worker ne répond au ping")
        except Exception as e:
            _degrade("celery_workers", str(e)[:200])

    return {"status": pire, "checks": checks}  # degraded → 200 (service maintenu)


@app.get("/metrics")
def metrics_endpoint(request: Request):
    """
    P1-53 — exposition Prometheus. Restreinte au réseau interne ou au jeton
    METRICS_TOKEN (Bearer) ; sinon stealth 404 pour ne pas divulguer
    l'existence de l'endpoint.
    """
    from api.core.metrics import client_autorise_metriques, contenu_metriques
    client_host = request.client.host if request.client else None
    if not client_autorise_metriques(
            client_host, request.headers.get("authorization")):
        return JSONResponse({"detail": "Introuvable."}, status_code=404)
    corps, content_type = contenu_metriques()
    return Response(content=corps, media_type=content_type)


# ============================================================
# API ENDPOINTS
# ============================================================

@app.get("/qualite", response_class=HTMLResponse)
async def page_qualite(request: Request, db=Depends(get_db)):
    """Page de visualisation de la qualité du réseau."""
    user = _get_authenticated_user(request, db)
    if not user:
        return RedirectResponse(url="/login?next=/qualite", status_code=302)
    try:
        with open("templates/qualite.html", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return HTMLResponse("""
        <h1>Erreur</h1>
        <p>La page de qualité réseau n'est pas disponible.</p>
        <a href="/docs">Retour à la documentation API</a>
        """, status_code=404)


@app.get("/carte", response_class=HTMLResponse)
async def page_carte(request: Request, db=Depends(get_db)):
    """Ancienne carte de diagnostic qualité — décommissionnée (Lot 4 TODO_Qualite).

    Redirection permanente vers le cockpit unifié /qualite pour préserver
    les liens existants. L'ancienne page et ses modules JS ont été supprimés.
    """
    user = _get_authenticated_user(request, db)
    if not user:
        return RedirectResponse(url="/login?next=/qualite", status_code=302)
    return RedirectResponse(url="/qualite", status_code=301)

@app.get("/tunnel", response_class=HTMLResponse)
async def page_tunnel(request: Request, db=Depends(get_db)):
    """Page du tunnel de workflow en 4 étapes."""
    user = _get_authenticated_user(request, db)
    if not user:
        return RedirectResponse(url="/login?next=/tunnel", status_code=302)
    try:
        with open("templates/tunnel.html", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return HTMLResponse("""
        <h1>Erreur</h1>
        <p>Le template tunnel.html est introuvable.</p>
        <a href="/docs">Retour à la documentation API</a>
        """, status_code=404)


# ============================================================
# INCLUSION DES ROUTES
# ============================================================

app.include_router(layers.router, tags=["Couches GeoJSON"])
app.include_router(aide.router, tags=["Aide"])
app.include_router(auth.router, prefix="/api/v1", tags=["Authentification & Multi-Tenant"])
app.include_router(auth_profile.router, prefix="/api/v1", tags=["Authentification — profil & clés API"])
app.include_router(network_datasets.router, prefix="/api/v1", tags=["Réseau — datasets"])
app.include_router(network_geo.router, prefix="/api/v1", tags=["Réseau — geo"])
app.include_router(network_export_geojson.router, prefix="/api/v1", tags=["Réseau — export GeoJSON"])
app.include_router(network_raccordement.router, prefix="/api/v1", tags=["Réseau — raccordement orphelins"])
app.include_router(network.router, prefix="/api/v1", tags=["Réseau"])
app.include_router(simulations.router, prefix="/api/v1", tags=["Simulations"])
app.include_router(simulations_run.router, prefix="/api/v1", tags=["Simulations"])
app.include_router(simulations_hydro.router, prefix="/api/v1", tags=["Simulations — Paramètres hydrologiques"])
app.include_router(simulations_bassin.router, prefix="/api/v1", tags=["Simulations"])
app.include_router(simulations_profil.router, prefix="/api/v1", tags=["Simulations"])
app.include_router(simulations_scenarios.router, prefix="/api/v1", tags=["Simulations"])
app.include_router(simulations_exports.router, prefix="/api/v1", tags=["Simulations"])
app.include_router(simulations_consultation.router, prefix="/api/v1", tags=["Simulations"])
app.include_router(sync.router, prefix="/api/v1", tags=["Synchronisation"])
app.include_router(clusters.router, prefix="/api/v1", tags=["Clusters"])
app.include_router(qualite.router, prefix="/api/v1", tags=["Qualité réseau"])
app.include_router(qualite_scores.router, prefix="/api/v1", tags=["Qualité réseau — Scores & exports"])
app.include_router(qualite_conduites.router, prefix="/api/v1", tags=["Qualité réseau — Conduites"])
app.include_router(qualite_config.router, prefix="/api/v1", tags=["Qualité réseau — Configuration"])
app.include_router(corrections.router, prefix="/api/v1/corrections", tags=["Corrections"])
app.include_router(corrections_suggestions.router, prefix="/api/v1/corrections", tags=["Corrections — suggestions"])
app.include_router(terrain.router, prefix="/api/v1", tags=["Collecte Terrain"])
app.include_router(mnt.router, prefix="/api/v1", tags=["MNT / DEM"])
app.include_router(audit.router, prefix="/api/v1", tags=["Traçabilité / Audit"])
app.include_router(jobs.router, prefix="/api/v1", tags=["Jobs & Tâches Asynchrones"])
app.include_router(artifacts.router, prefix="/api/v1", tags=["Artefacts & Stockage"])
# Offres B2B/B2G masquées en mode Démo (API orpheline, 404).
if not settings.est_mode_demo:
    app.include_router(licensing.router, prefix="/api/v1", tags=["Licences & Facturation B2B/B2G"])
app.include_router(admin.router, prefix="/api/v1", tags=["Console Opérateur SuperAdmin"])
app.include_router(organization.router, prefix="/api/v1", tags=["Gestion d'Organisation & Équipe"])
app.include_router(apports.router, prefix="/api/v1", tags=["Apports de temps sec (DWF)"])
app.include_router(apports_read.router, prefix="/api/v1", tags=["Apports DWF — lecture"])
app.include_router(apports_write.router, prefix="/api/v1", tags=["Apports DWF — écriture"])
app.include_router(garde_fou.router, prefix="/api/v1", tags=["Garde-fou hydraulicien"])
app.include_router(aux_layers.router, prefix="/api/v1", tags=["Couches SIG satellite"])
app.include_router(extractions.router, prefix="/api/v1", tags=["Extraction par pochoir"])
app.include_router(mapping_colonnes.router, prefix="/api/v1", tags=["Réseau — mapping colonnes"])
app.include_router(couches_config.router, prefix="/api/v1", tags=["Réseau — configuration des couches"])

# Compat : reset_layers_cache est defini dans api/routes/layers.py
from api.routes.layers import reset_layers_cache  # noqa: F401,E402

