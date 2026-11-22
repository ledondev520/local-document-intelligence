"""Separate, nicht freigegebene Zwischenstände der Dokumentprüfung."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    op.create_table(
        "review_drafts",
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id"), primary_key=True),
        sa.Column("fields", sa.JSON(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("updated", sa.Float(), nullable=False),
    )


def downgrade():
    raise RuntimeError("Zwischenstände erhalten: Restore statt destruktivem Downgrade verwenden")
