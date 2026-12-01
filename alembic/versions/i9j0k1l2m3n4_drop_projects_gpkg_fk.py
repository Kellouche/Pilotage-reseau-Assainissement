"""drop_projects_gpkg_version_tenant_fk

Retire la FK composite `fk_projects_gpkg_version_tenant` de `projects` :
elle crée un cycle ORM projects <-> gpkg_versions (le modèle exclut
délibérément toute FK sur `projects.gpkg_version_id` — voir
api/models_network.py). La contrainte reste sur `simulations`
(fk_simulations_gpkg_version_tenant, acyclique) et la garantie
« version du même projet » reste applicative côté projet courant.

No-op sous SQLite (ALTER DROP CONSTRAINT non supporté — les bases de
test SQLite sont recréées par create_all sans cette FK).

Revision ID: i9j0k1l2m3n4
Revises: h8i9j0k1l2
Create Date: 2026-12-01
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'i9j0k1l2m3n4'
down_revision: Union[str, Sequence[str], None] = 'h8i9j0k1l2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute(sa.text(
            "ALTER TABLE projects "
            "DROP CONSTRAINT IF EXISTS fk_projects_gpkg_version_tenant"))


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute(sa.text(
            "ALTER TABLE projects ADD CONSTRAINT fk_projects_gpkg_version_tenant "
            "FOREIGN KEY (gpkg_version_id, id) "
            "REFERENCES gpkg_versions (id, project_id)"))
