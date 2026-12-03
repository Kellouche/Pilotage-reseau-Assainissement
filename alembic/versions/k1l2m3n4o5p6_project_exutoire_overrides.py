# -*- coding: utf-8 -*-
"""project_exutoire_overrides

Overrides manuels d'exutoires par projet (P2-21, spec roadmap V2) :
``{"exclus": [ids_noeuds], "secondaires": [ids_noeuds]}`` appliqués à
la détection des exutoires lors de la sectorisation — JSON nullable,
absence = détection automatique pure.

Idempotent : init_db() applique déjà une migration douce (ALTER TABLE)
avant qu'alembic ne rattrape — on vérifie l'existence de la colonne
pour éviter un « duplicate column » sur les bases pré-migrées.

Revision ID: k1l2m3n4o5p6
Revises: j0k1l2m3n4o5
Create Date: 2026-12-03
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'k1l2m3n4o5p6'
down_revision: Union[str, Sequence[str], None] = 'j0k1l2m3n4o5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _colonne_existe(nom: str) -> bool:
    bind = op.get_bind()
    cols = [c["name"] for c in sa.inspect(bind).get_columns("projects")]
    return nom in cols


def upgrade() -> None:
    if not _colonne_existe("exutoire_overrides"):
        op.add_column('projects', sa.Column('exutoire_overrides', sa.JSON(), nullable=True))


def downgrade() -> None:
    if _colonne_existe("exutoire_overrides"):
        op.drop_column('projects', 'exutoire_overrides')
