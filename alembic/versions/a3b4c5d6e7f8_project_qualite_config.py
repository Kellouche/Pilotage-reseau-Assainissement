# -*- coding: utf-8 -*-
"""project_qualite_config

Paramétrage de l'audit qualité par projet : seuils des détecteurs,
grille de poids par sévérité et seuils du verdict (JSON nullable —
absence = défauts de src/qualite_seuils.py).

Idempotent : init_db() applique déjà une migration douce (create_all +
ALTER TABLE) avant qu'alembic ne rattrape — on vérifie l'existence de la
colonne pour éviter un « duplicate column » sur les bases pré-migrées.

Revision ID: a3b4c5d6e7f8
Revises: a2b3c4d5e6f7
Create Date: 2026-11-29
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a3b4c5d6e7f8'
down_revision: Union[str, Sequence[str], None] = 'a2b3c4d5e6f7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _colonne_existe(nom: str) -> bool:
    bind = op.get_bind()
    cols = [c["name"] for c in sa.inspect(bind).get_columns("projects")]
    return nom in cols


def upgrade() -> None:
    if not _colonne_existe("qualite_config"):
        op.add_column('projects', sa.Column('qualite_config', sa.JSON(), nullable=True))


def downgrade() -> None:
    if _colonne_existe("qualite_config"):
        op.drop_column('projects', 'qualite_config')
