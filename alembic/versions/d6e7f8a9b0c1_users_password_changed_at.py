# -*- coding: utf-8 -*-
"""users_password_changed_at

P0-08 — politique de mots de passe & sessions :
- `users.password_changed_at` : horodatage du dernier changement de mot de
  passe, utilisé pour révoquer les refresh tokens émis avant coup
  (comparaison avec le claim `iat` du jeton).

Idempotent : init_db() applique déjà une migration douce.

Revision ID: d6e7f8a9b0c1
Revises: c5d6e7f8a9b0
Create Date: 2026-11-29
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd6e7f8a9b0c1'
down_revision: Union[str, Sequence[str], None] = 'c5d6e7f8a9b0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS password_changed_at TIMESTAMP")
    else:
        try:
            op.execute("ALTER TABLE users ADD COLUMN password_changed_at TIMESTAMP")
        except Exception:
            pass


def downgrade() -> None:
    pass
