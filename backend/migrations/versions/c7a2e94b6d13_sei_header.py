"""Cabeçalho da listagem do SEI, com os interessados cadastrados."""

import sqlalchemy as sa
from alembic import op

revision = "c7a2e94b6d13"
down_revision = "9d3f1c7a5e21"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sei_collections", sa.Column("header", sa.LargeBinary(), nullable=True))


def downgrade():
    with op.batch_alter_table("sei_collections") as batch:
        batch.drop_column("header")
