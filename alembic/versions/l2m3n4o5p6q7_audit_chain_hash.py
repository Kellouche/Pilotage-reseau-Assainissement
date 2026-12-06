# -*- coding: utf-8 -*-
"""audit_chain_hash — P2-23 journal d'audit infalsifiable

Ajoute à ``audit_logs`` les colonnes du chaînage SHA-256
(``chain_seq``, ``prev_hash``, ``entry_hash``), la contrainte unique
``(org_id, chain_seq)`` et **rechaîne les lignes existantes** dans l'ordre
d'insertion (``created_at``, ``id``) pour que la vérification couvre
tout l'historique.

Idempotent : ``init_db()`` applique déjà une migration douce (ALTER TABLE)
avant qu'alembic ne rattrape — on vérifie l'existence des colonnes.

Revision ID: l2m3n4o5p6q7
Revises: k1l2m3n4o5p6
Create Date: 2026-12-06
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.orm import Session


revision: str = 'l2m3n4o5p6q7'
down_revision: Union[str, Sequence[str], None] = 'k1l2m3n4o5p6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _colonnes_audit() -> set:
    bind = op.get_bind()
    return {c["name"] for c in sa.inspect(bind).get_columns("audit_logs")}


def upgrade() -> None:
    cols = _colonnes_audit()
    if "chain_seq" not in cols:
        op.add_column('audit_logs', sa.Column('chain_seq', sa.Integer(), nullable=True))
    if "prev_hash" not in cols:
        op.add_column('audit_logs', sa.Column('prev_hash', sa.String(64), nullable=True))
    if "entry_hash" not in cols:
        op.add_column('audit_logs', sa.Column('entry_hash', sa.String(64), nullable=True))

    bind = op.get_bind()
    insp = sa.inspect(bind)
    index_existant = {i["name"] for i in insp.get_indexes("audit_logs")}
    contrainte_existante = {
        c["name"] for c in insp.get_unique_constraints("audit_logs")
    }
    # Contrainte unique (et non simple index) pour correspondre au
    # UniqueConstraint du modèle — sinon `alembic check` verrait un écart.
    # SQLite ne supporte pas ADD CONSTRAINT : mode batch (recreate table).
    if ("uq_audit_logs_org_chain_seq" not in contrainte_existante
            and "uq_audit_logs_org_chain_seq" not in index_existant):
        if bind.dialect.name == "sqlite":
            with op.batch_alter_table('audit_logs') as batch:
                batch.create_unique_constraint(
                    'uq_audit_logs_org_chain_seq', ['org_id', 'chain_seq'])
        else:
            op.create_unique_constraint(
                'uq_audit_logs_org_chain_seq', 'audit_logs',
                ['org_id', 'chain_seq'])

    # Backfill : rechaîner les lignes historiques sans empreinte, par
    # organisation, dans l'ordre d'insertion reconstitué.
    from api.models import AuditLog
    from api.services.audit_chain import GENESIS_HASH, calculer_hash_entree

    session = Session(bind=bind)
    try:
        # Les organisations ayant déjà des lignes chaînées sont ignorées :
        # leurs lignes NULL restantes restent « non chaînées » (décomptées
        # par la vérification) plutôt que de risquer une collision de seq.
        orgs_deja_chaines = set(session.execute(
            sa.select(AuditLog.org_id)
            .where(AuditLog.chain_seq.is_not(None))
            .distinct()
        ).scalars().all())

        lignes = session.execute(
            sa.select(AuditLog)
            .where(AuditLog.chain_seq.is_(None))
            .order_by(AuditLog.org_id, AuditLog.created_at, AuditLog.id)
        ).scalars().all()
        par_org: dict = {}
        for log in lignes:
            if log.org_id not in orgs_deja_chaines:
                par_org.setdefault(log.org_id, []).append(log)
        for org_id, logs in par_org.items():
            precedente = GENESIS_HASH
            for seq, log in enumerate(logs, start=1):
                log.chain_seq = seq
                log.prev_hash = precedente
                log.entry_hash = calculer_hash_entree(log)
                precedente = log.entry_hash
        session.flush()
    finally:
        session.close()


def downgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    index_existant = {i["name"] for i in insp.get_indexes("audit_logs")}
    contrainte_existante = {
        c["name"] for c in insp.get_unique_constraints("audit_logs")
    }
    # Sur base créée par create_all (env.py base vide), l'unicité est une
    # CONTRAINTE qui porte l'index : il faut la supprimer en premier,
    # l'index ne peut pas être droppé seul (DependentObjectsStillExist).
    if "uq_audit_logs_org_chain_seq" in contrainte_existante:
        op.drop_constraint(
            'uq_audit_logs_org_chain_seq', 'audit_logs', type_='unique')
    elif "uq_audit_logs_org_chain_seq" in index_existant:
        op.drop_index('uq_audit_logs_org_chain_seq', table_name='audit_logs')
    cols = _colonnes_audit()
    for col in ("entry_hash", "prev_hash", "chain_seq"):
        if col in cols:
            op.drop_column('audit_logs', col)
