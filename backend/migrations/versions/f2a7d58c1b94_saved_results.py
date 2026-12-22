"""Resultados guardados das análises de assuntos e atores."""

import sqlalchemy as sa
from alembic import op

revision = "f2a7d58c1b94"
down_revision = "e1b64f0d8a37"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "saved_results",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("analysis_id", sa.String(36), sa.ForeignKey("analyses.id"), nullable=False),
        sa.Column("scope", sa.String(36), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("rules", sa.String(64), nullable=False),
        sa.Column("signature", sa.String(64), nullable=False),
        sa.Column("result", sa.LargeBinary(), nullable=False),
        sa.Column("findings", sa.LargeBinary(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
        sa.UniqueConstraint("analysis_id", "scope", "kind"),
    )
    op.create_index("ix_saved_results_analysis_id", "saved_results", ["analysis_id"])


def downgrade():
    op.drop_table("saved_results")
