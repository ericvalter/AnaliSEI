"""Correções do usuário sobre os atores identificados."""

import sqlalchemy as sa
from alembic import op

revision = "e1b64f0d8a37"
down_revision = "c7a2e94b6d13"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "actor_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("analysis_id", sa.String(36), sa.ForeignKey("analyses.id"), nullable=False),
        sa.Column("key", sa.String(300), nullable=False),
        sa.Column("keys", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("name", sa.String(250), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("role", sa.String(40), nullable=False),
        sa.Column("position", sa.String(250), nullable=False),
        sa.Column("target", sa.String(300), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.UniqueConstraint("analysis_id", "key"),
    )
    op.create_index("ix_actor_reviews_analysis_id", "actor_reviews", ["analysis_id"])


def downgrade():
    op.drop_table("actor_reviews")
