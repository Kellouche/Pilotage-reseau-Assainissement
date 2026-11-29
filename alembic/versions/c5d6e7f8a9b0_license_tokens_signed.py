# -*- coding: utf-8 -*-
"""license_tokens_signed_revocations

P0-10 — licences signées Ed25519 :
- `purchase_orders.license_token` passe à VARCHAR(512) pour accueillir le
  format SP-LIC2.<payload>.<signature> ;
- nouvelle table `license_revocations` (jti / empreinte SHA-256 du jeton).

Idempotent : init_db() applique déjà une migration douce — on vérifie
l'existence avant de créer. L'élargissement de type n'est appliqué que
sur PostgreSQL (SQLite ignore la précision VARCHAR).

Revision ID: c5d6e7f8a9b0
Revises: b4c5d6e7f8a9
Create Date: 2026-11-29
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c5d6e7f8a9b0'
down_revision: Union[str, Sequence[str], None] = 'b4c5d6e7f8a9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _table_existe(nom: str) -> bool:
    bind = op.get_bind()
    return nom in sa.inspect(bind).get_table_names()


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.alter_column('purchase_orders', 'license_token',
                        type_=sa.String(512), existing_type=sa.String(128))
    if not _table_existe("license_revocations"):
        op.create_table(
            'license_revocations',
            sa.Column('id', sa.String(36), primary_key=True),
            sa.Column('token_hash', sa.String(64), nullable=False),
            sa.Column('jti', sa.String(64), nullable=True),
            sa.Column('org_id', sa.String(36), nullable=True),
            sa.Column('reason', sa.String(255), nullable=False, server_default=''),
            sa.Column('revoked_by_id', sa.String(36), nullable=True),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint('token_hash', name='uq_license_revocations_hash'),
        )
        op.create_index('ix_license_revocations_jti', 'license_revocations', ['jti'])
        op.create_index('ix_license_revocations_token_hash', 'license_revocations', ['token_hash'])
        op.create_index('ix_license_revocations_org_id', 'license_revocations', ['org_id'])


def downgrade() -> None:
    if _table_existe("license_revocations"):
        op.drop_table('license_revocations')
    if op.get_bind().dialect.name == "postgresql":
        op.alter_column('purchase_orders', 'license_token',
                        type_=sa.String(128), existing_type=sa.String(512))
