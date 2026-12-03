# -*- coding: utf-8 -*-
"""project_hydro_config

Paramétrage hydrologique par projet (P2-14, spec roadmap V2) :
Horton (f0, fc, k), taux d'imperméabilisation, pente et largeur des
sous-bassins, buffer — JSON nullable, absence = défauts de
src/domain/hydrologie.py étiquetés « par défaut — à valider ».

Idempotent : init_db() applique déjà une migration douce (ALTER TABLE)
avant qu'alembic ne rattrape — on vérifie l'existence de la colonne
pour éviter un « duplicate column » sur les bases pré-migrées.

Revision ID: j0k1l2m3n4o5
Revises: i9j0k1l2m3n4
Create Date: 2026-12-02
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'j0k1l2m3n4o5'
down_revision: Union[str, Sequence[str], None] = 'i9j0k1l2m3n4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _colonne_existe(nom: str) -> bool:
    bind = op.get_bind()
    cols = [c["name"] for c in sa.inspect(bind).get_columns("projects")]
    return nom in cols


def upgrade() -> None:
    if not _colonne_existe("hydro_config"):
        op.add_column('projects', sa.Column('hydro_config', sa.JSON(), nullable=True))


def downgrade() -> None:
    if _colonne_existe("hydro_config"):
        op.drop_column('projects', 'hydro_config')
