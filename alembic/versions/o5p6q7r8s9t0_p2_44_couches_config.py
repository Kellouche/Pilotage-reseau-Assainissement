# -*- coding: utf-8 -*-
"""p2_44_couches_config — configuration des couches GPKG par projet et version

P2-44 (mappage universel des couches GPKG, lot M3) : ``projects.couches_config``
(JSON, nullable) est la source de vérité de la correspondance rôle -> couche du
projet ; ``gpkg_versions.couches_config`` (JSON, nullable) en garde une copie par
version. Les deux lignes sont rattachées à ``org_id`` / ``project_id`` : une même
empreinte SHA-256 ne partage jamais de configuration entre organisations
(arbitrage §13.A ; ``conventions_reseau`` volontairement écartée).

Sans rétro-remplissage : NULL = jamais configurée (résolution historique).
Idempotent : init_db() applique déjà une migration douce (ALTER TABLE).

Revision ID: o5p6q7r8s9t0
Revises: n4o5p6q7r8s9
Create Date: 2026-12-15
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'o5p6q7r8s9t0'
down_revision: Union[str, Sequence[str], None] = 'n4o5p6q7r8s9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLES = ("projects", "gpkg_versions")


def _colonne_existe(table: str, nom: str) -> bool:
    bind = op.get_bind()
    return nom in [c["name"] for c in sa.inspect(bind).get_columns(table)]


def upgrade() -> None:
    for table in _TABLES:
        if not _colonne_existe(table, "couches_config"):
            op.add_column(table, sa.Column("couches_config", sa.JSON(), nullable=True))


def downgrade() -> None:
    for table in _TABLES:
        if _colonne_existe(table, "couches_config"):
            with op.batch_alter_table(table) as batch:
                batch.drop_column("couches_config")
