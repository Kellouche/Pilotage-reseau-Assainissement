"""etat_local_db — bassins manuels & conventions réseau en base

P1-46 — suppression des fichiers d'état locaux (`manual_overrides*.json`,
`<gpkg>.conventions.json`) incompatibles avec plusieurs conteneurs :
- `bassins_manuels` : corrections expertes de bassins, séquence `bassin_id`
  par `org_id` (ex-'M_<id>'), payload JSON complet ;
- `conventions_reseau` : conventions de topologie découvertes, clé
  content-addressed (SHA-256 du GPKG ou signature de secours).

Idempotent : init_db() crée les tables via create_all ; ici on utilise
create_table protégé pour les bases déjà migrées.

Revision ID: g7h8i9j0k1l2
Revises: d6e7f8a9b0c1
Create Date: 2026-12-30
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'g7h8i9j0k1l2'
down_revision: Union[str, Sequence[str], None] = 'd6e7f8a9b0c1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _table_existe(nom: str) -> bool:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    return nom in insp.get_table_names()


def upgrade() -> None:
    if not _table_existe("bassins_manuels"):
        op.create_table(
            "bassins_manuels",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("org_id", sa.String(64), nullable=False),
            sa.Column("project_id", sa.String(36), nullable=True),
            sa.Column("bassin_id", sa.Integer(), nullable=False),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("org_id", "bassin_id", name="uq_bassin_manuel_org_bassin"),
        )
        op.create_index("ix_bassins_manuels_org_id", "bassins_manuels", ["org_id"])
        op.create_index("ix_bassins_manuels_project_id", "bassins_manuels", ["project_id"])
    if not _table_existe("conventions_reseau"):
        op.create_table(
            "conventions_reseau",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("cle", sa.String(96), nullable=False),
            sa.Column("payload", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("cle", name="uq_conventions_reseau_cle"),
        )


def downgrade() -> None:
    if _table_existe("conventions_reseau"):
        op.drop_table("conventions_reseau")
    if _table_existe("bassins_manuels"):
        op.drop_table("bassins_manuels")
