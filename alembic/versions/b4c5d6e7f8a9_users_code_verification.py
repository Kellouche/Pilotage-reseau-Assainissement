# -*- coding: utf-8 -*-
"""users_verification_code_hmac

P0-05 — durcissement du code de vérification email :
- `verification_code` passe de VARCHAR(6) à VARCHAR(64) pour stocker
  l'empreinte HMAC-SHA256 du code (plus jamais le code en clair) ;
- `verification_attempts` compte les échecs (5 max puis invalidation).

Idempotent : init_db() applique déjà une migration douce — on vérifie
l'existence de la colonne avant de l'ajouter. L'élargissement de type
n'est appliqué que sur PostgreSQL (SQLite ignore la précision VARCHAR).

Revision ID: b4c5d6e7f8a9
Revises: a3b4c5d6e7f8
Create Date: 2026-11-29
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b4c5d6e7f8a9'
down_revision: Union[str, Sequence[str], None] = 'a3b4c5d6e7f8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _colonne_existe(nom: str) -> bool:
    bind = op.get_bind()
    cols = [c["name"] for c in sa.inspect(bind).get_columns("users")]
    return nom in cols


def upgrade() -> None:
    if not _colonne_existe("verification_attempts"):
        op.add_column(
            'users',
            sa.Column('verification_attempts', sa.Integer(),
                      nullable=False, server_default='0'),
        )
    if op.get_bind().dialect.name == "postgresql":
        op.alter_column('users', 'verification_code',
                        type_=sa.String(64), existing_type=sa.String(6))


def downgrade() -> None:
    if _colonne_existe("verification_attempts"):
        op.drop_column('users', 'verification_attempts')
    if op.get_bind().dialect.name == "postgresql":
        op.alter_column('users', 'verification_code',
                        type_=sa.String(6), existing_type=sa.String(64))
