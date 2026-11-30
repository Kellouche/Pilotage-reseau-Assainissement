# =============================================================================
# DrainPilot 5.2 — Makefile (P1-33)
# Usage : make <cible>   (voir `make help`)
# =============================================================================
SHELL := /bin/bash
COMPOSE := docker compose
PY := $(shell [ -x .venv/Scripts/python.exe ] && echo .venv/Scripts/python.exe || echo .venv/bin/python)

.PHONY: help up down restart logs psql bootstrap test lint fmt migrate build down-volumes

help: ## Affiche cette aide
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

# ------------------------------------------------------------------ stack
up: ## Démarre la pile complète (prod)
	$(COMPOSE) up -d

dev: ## Démarre la pile de développement (code monté, mailpit, :8080)
	$(COMPOSE) -f docker-compose.yml -f docker-compose.override.yml --profile dev up -d

down: ## Arrête la pile (conserve les volumes)
	$(COMPOSE) down

down-volumes: ## Arrête la pile ET supprime les volumes (DANGER : perte de données)
	$(COMPOSE) down -v

restart: ## Redémarre web + worker
	$(COMPOSE) restart web worker

logs: ## Suit les logs (tous services ; LOGS_ARGS="web worker" pour filtrer)
	$(COMPOSE) logs -f --tail=100 $(LOGS_ARGS)

psql: ## Ouvre psql sur la base
	$(COMPOSE) exec db psql -U $${POSTGRES_USER:-swmm_app} -d $${POSTGRES_DB:-swmm_platform}

# ------------------------------------------------------------------ app
bootstrap: ## Premier démarrage guidé (super-admin + bucket)
	./scripts/bootstrap.sh

migrate: ## Applique les migrations Alembic
	$(COMPOSE) exec web alembic upgrade head

test: ## Suite de tests locale (SQLite)
	$(PY) -m pytest -q

lint: ## Lint ruff
	$(PY) -m ruff check api src workers tests scripts

fmt: ## Format ruff (check seulement — pas d'auto-format massif)
	$(PY) -m ruff format --check api src workers tests scripts

build: ## Construit les images
	$(COMPOSE) build
