"""SEI metadata inventory and optional compressed text versions."""

import sqlalchemy as sa
from alembic import op

revision = "4b12020a0200"
down_revision = "79c250fa2a03"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "sei_collections",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("analysis_id", sa.String(36), sa.ForeignKey("analyses.id"), nullable=False),
        sa.Column("process_id", sa.String(36), sa.ForeignKey("processes.id"), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("message", sa.String(500), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("snapshot", sa.LargeBinary(), nullable=True),
        sa.Column("item_count", sa.Integer(), nullable=False),
        sa.Column("new_count", sa.Integer(), nullable=False),
        sa.Column("changed_count", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("token", sa.String(36), nullable=False),
        sa.Column("lease_until", sa.Float(), nullable=False),
        sa.Column("created_at", sa.Float(), nullable=False),
        sa.Column("updated_at", sa.Float(), nullable=False),
    )
    for field in ("analysis_id", "process_id", "status"):
        op.create_index("ix_sei_collections_" + field, "sei_collections", [field])
    op.create_index(
        "uq_sei_collections_active",
        "sei_collections",
        ["analysis_id", "process_id"],
        unique=True,
        sqlite_where=sa.text("status IN ('queued', 'running')"),
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.create_table(
        "sei_items",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("analysis_id", sa.String(36), sa.ForeignKey("analyses.id"), nullable=False),
        sa.Column("process_id", sa.String(36), sa.ForeignKey("processes.id"), nullable=False),
        sa.Column(
            "collection_id", sa.String(36), sa.ForeignKey("sei_collections.id"), nullable=False
        ),
        sa.Column("number", sa.String(40), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("document_date", sa.String(40), nullable=False),
        sa.Column("included_date", sa.String(40), nullable=False),
        sa.Column("unit", sa.String(120), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("access", sa.String(30), nullable=False),
        sa.Column("restriction", sa.Text(), nullable=False),
        sa.Column("search_text", sa.Text(), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("change", sa.String(20), nullable=False),
        sa.Column("present", sa.Integer(), nullable=False),
        sa.Column("first_seen", sa.Float(), nullable=False),
        sa.Column("last_seen", sa.Float(), nullable=False),
        sa.UniqueConstraint("analysis_id", "process_id", "kind", "number"),
    )
    for field in ("analysis_id", "process_id"):
        op.create_index("ix_sei_items_" + field, "sei_items", [field])
    op.create_table(
        "sei_contents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("item_id", sa.String(36), sa.ForeignKey("sei_items.id"), nullable=False),
        sa.Column("payload", sa.LargeBinary(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("fetched_at", sa.Float(), nullable=False),
        sa.Column("expires_at", sa.Float(), nullable=False),
        sa.Column("saved", sa.Integer(), nullable=False),
        sa.UniqueConstraint("item_id", "sha256"),
    )
    op.create_index("ix_sei_contents_item_id", "sei_contents", ["item_id"])


def downgrade():
    op.drop_table("sei_contents")
    op.drop_table("sei_items")
    op.drop_table("sei_collections")
