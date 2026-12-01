"""perf_indexes_org_status_p136

P1-36 — index composites issus de la revue EXPLAIN :
- jobs(org_id, status) : quota « jobs pending/queued/running par org »
  et sondes worker (était Seq Scan à 5 000 lignes synthétiques) ;
- audit_logs(org_id, created_at) : listing d'audit par organisation
  trié par date (était Index Scan sur created_at seul, toutes orgs).

Additive et réversible. Les bases créées via create_all (dev/tests,
et env.py P1-35) reçoivent ces index depuis le metadata ORM — d'où le
CREATE INDEX IF NOT EXISTS (idempotent si l'index existe déjà).

Revision ID: h8i9j0k1l2
Revises: g7h8i9j0k1l2
Create Date: 2026-12-01
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'h8i9j0k1l2'
down_revision: Union[str, Sequence[str], None] = 'g7h8i9j0k1l2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_jobs_org_status "
        "ON jobs (org_id, status)"))
    op.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_audit_logs_org_created "
        "ON audit_logs (org_id, created_at)"))


def downgrade() -> None:
    op.drop_index('ix_audit_logs_org_created', table_name='audit_logs')
    op.drop_index('ix_jobs_org_status', table_name='jobs')
