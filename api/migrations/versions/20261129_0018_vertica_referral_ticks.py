"""Vertica as the clinic name; a patient can tick several referral sources.

Revision ID: 0018
Revises: 0017
Create Date: 2026-11-29 10:00:00
"""

import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

OLD = {"name_ar": "اللؤلؤة البيضاء", "name_en": "White Pearl"}
NEW = {"name_ar": "فيرتيكا", "name_en": "Vertica"}


def _rename(conn, src: dict, dst: dict) -> None:
    # Only a name still at the default changes; a name the clinic typed in Settings is kept.
    row = conn.execute(sa.text("SELECT value_json FROM settings WHERE key = 'clinic'")).first()
    if row is None:
        return
    value = dict(row[0] or {})
    for k in ("name_ar", "name_en"):
        if value.get(k) == src[k]:
            value[k] = dst[k]
    conn.execute(
        sa.text("UPDATE settings SET value_json = CAST(:v AS jsonb) WHERE key = 'clinic'"),
        {"v": json.dumps(value, ensure_ascii=False)},
    )


def upgrade() -> None:
    conn = op.get_bind()
    _rename(conn, OLD, NEW)
    op.add_column(
        "patients",
        sa.Column(
            "referral_source_ids",
            postgresql.ARRAY(sa.BigInteger()),
            server_default="{}",
            nullable=False,
        ),
    )
    op.execute(
        "UPDATE patients SET referral_source_ids = ARRAY[referral_source_id] "
        "WHERE referral_source_id IS NOT NULL"
    )
    op.drop_column("patients", "referral_source_id")


def downgrade() -> None:
    conn = op.get_bind()
    op.add_column(
        "patients",
        sa.Column("referral_source_id", sa.BigInteger(), sa.ForeignKey("referral_sources.id")),
    )
    op.execute("UPDATE patients SET referral_source_id = referral_source_ids[1]")
    op.drop_column("patients", "referral_source_ids")
    _rename(conn, NEW, OLD)
