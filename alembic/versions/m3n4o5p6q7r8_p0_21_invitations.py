# -*- coding: utf-8 -*-
"""p0_21_invitations — mot de passe provisoire et invitations en attente

P0-21 (constats F-03 et F-04 de l'audit d'usage par personas) :
- ``users.mot_de_passe_provisoire`` : vrai pour un compte créé par un
  administrateur ; tout accès aux données est refusé tant que le mot de
  passe n'a pas été changé ;
- ``memberships.invitation_en_attente`` : vrai pour un compte existant
  invité dans une autre organisation ; aucune permission tant que
  l'invitation n'est pas acceptée.

Les deux colonnes valent ``false`` par défaut : les comptes et adhésions
existants gardent exactement leurs accès actuels.

Idempotent : init_db() applique déjà une migration douce (ALTER TABLE)
avant qu'alembic ne rattrape — on vérifie l'existence des colonnes.

Revision ID: m3n4o5p6q7r8
Revises: l2m3n4o5p6q7
Create Date: 2026-12-11
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'm3n4o5p6q7r8'
down_revision: Union[str, Sequence[str], None] = 'l2m3n4o5p6q7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

COLONNES = (
    ("users", "mot_de_passe_provisoire"),
    ("memberships", "invitation_en_attente"),
)


def _colonne_existe(table: str, nom: str) -> bool:
    bind = op.get_bind()
    return nom in [c["name"] for c in sa.inspect(bind).get_columns(table)]


def upgrade() -> None:
    for table, nom in COLONNES:
        if not _colonne_existe(table, nom):
            op.add_column(table, sa.Column(nom, sa.Boolean(), nullable=False, server_default="0"))


def downgrade() -> None:
    for table, nom in COLONNES:
        if _colonne_existe(table, nom):
            with op.batch_alter_table(table) as batch:
                batch.drop_column(nom)
