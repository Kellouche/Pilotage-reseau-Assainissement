# -*- coding: utf-8 -*-
"""p0_22_modules_souscrits — modules A/B/C du plan exploitation

P0-22 (constat F-05 de l'audit d'usage par personas) : les modules cochés
à l'inscription (A mobile terrain, B diagnostics, C SWMM & MNT) n'étaient
ni enregistrés ni appliqués. ``organizations.modules_souscrits`` (JSON,
nullable) les enregistre ; NULL = tous les modules, ce qui conserve
exactement les accès des organisations existantes.

Idempotent : init_db() applique déjà une migration douce (ALTER TABLE)
avant qu'alembic ne rattrape — on vérifie l'existence de la colonne.

Note de chaînage : cette révision suit ``m3n4o5p6q7r8`` (P0-21) ; la PR
P0-22 est empilée sur celle de P0-21 et se merge après elle (une seule tête).

Revision ID: n4o5p6q7r8s9
Revises: m3n4o5p6q7r8
Create Date: 2026-12-11
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'n4o5p6q7r8s9'
down_revision: Union[str, Sequence[str], None] = 'm3n4o5p6q7r8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _colonne_existe(nom: str) -> bool:
    bind = op.get_bind()
    return nom in [c["name"] for c in sa.inspect(bind).get_columns("organizations")]


def upgrade() -> None:
    if not _colonne_existe("modules_souscrits"):
        op.add_column("organizations", sa.Column("modules_souscrits", sa.JSON(), nullable=True))


def downgrade() -> None:
    if _colonne_existe("modules_souscrits"):
        with op.batch_alter_table("organizations") as batch:
            batch.drop_column("modules_souscrits")
