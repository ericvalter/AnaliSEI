"""Andamentos lidos da listagem pública do SEI."""

import sqlalchemy as sa
from alembic import op

revision = "9d3f1c7a5e21"
down_revision = "4b12020a0200"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sei_collections", sa.Column("activities", sa.LargeBinary(), nullable=True))


def downgrade():
    with op.batch_alter_table("sei_collections") as batch:
        batch.drop_column("activities")
