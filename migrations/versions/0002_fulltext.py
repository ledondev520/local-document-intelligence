"""PostgreSQL full-text index; SQLite only for deterministic local tests."""

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE INDEX evidence_fts ON evidence USING gin (to_tsvector('simple', text))")


def downgrade():
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP INDEX evidence_fts")
