"""create marketplace core tables, search indexes, and default categories

Revision ID: 0002_marketplace_core
Revises: 0001_stage1_auth
Create Date: 2026-12-18 00:10:00
"""

from datetime import datetime, timezone
from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa

revision: str = "0002_marketplace_core"
down_revision: Union[str, None] = "0001_stage1_auth"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DEFAULT_CATEGORIES = [
    ("Textbooks", "textbooks"),
    ("Electronics", "electronics"),
    ("Furniture", "furniture"),
    ("Bikes & Scooters", "bikes-scooters"),
    ("Dorm & Kitchen", "dorm-kitchen"),
    ("Lab Gear", "lab-gear"),
    ("Other", "other"),
]


def upgrade() -> None:
    op.create_table(
        "categories",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("slug", sa.String(length=80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("name", name="uq_categories_name"),
    )
    op.create_index("ix_categories_slug", "categories", ["slug"], unique=True)

    op.create_table(
        "listings",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "seller_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "category_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("categories.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("price_cents", sa.Integer(), nullable=False),
        sa.Column("listing_type", sa.String(length=16), nullable=False, server_default="sell"),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="draft"),
        sa.Column(
            "reserved_by_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reserved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sold_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("price_cents >= 0", name="ck_listings_price_non_negative"),
        sa.CheckConstraint("listing_type IN ('sell', 'lend')", name="ck_listings_type_valid"),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'reserved', 'sold', 'archived')",
            name="ck_listings_status_valid",
        ),
    )
    op.create_index("ix_listings_seller_id", "listings", ["seller_id"], unique=False)
    op.create_index(
        "ix_listings_status_category_created",
        "listings",
        ["status", "category_id", "created_at"],
        unique=False,
    )

    op.create_table(
        "listing_images",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "listing_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("listings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("object_key", sa.String(length=512), nullable=False),
        sa.Column("content_type", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("object_key", name="uq_listing_images_object_key"),
    )
    op.create_index("ix_listing_images_listing_id", "listing_images", ["listing_id"], unique=False)

    op.create_table(
        "favorites",
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column(
            "listing_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("listings.id", ondelete="CASCADE"),
            primary_key=True,
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )

    # PostgreSQL-specific search indexes (GIN full-text + pg_trgm on title)
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            "CREATE INDEX ix_listings_fts ON listings "
            "USING GIN (to_tsvector('english', coalesce(title, '') || ' ' || coalesce(description, '')));"
        )
        op.execute(
            "CREATE INDEX ix_listings_title_trgm ON listings "
            "USING GIN (title gin_trgm_ops);"
        )

    # Seed default campus categories
    categories_table = sa.table(
        "categories",
        sa.column("id", sa.Uuid(as_uuid=True)),
        sa.column("name", sa.String(length=80)),
        sa.column("slug", sa.String(length=80)),
        sa.column("created_at", sa.DateTime(timezone=True)),
    )
    now = datetime.now(timezone.utc)
    op.bulk_insert(
        categories_table,
        [
            {"id": uuid.uuid4(), "name": name, "slug": slug, "created_at": now}
            for name, slug in DEFAULT_CATEGORIES
        ],
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_listings_title_trgm;")
        op.execute("DROP INDEX IF EXISTS ix_listings_fts;")

    op.drop_table("favorites")
    op.drop_index("ix_listing_images_listing_id", table_name="listing_images")
    op.drop_table("listing_images")
    op.drop_index("ix_listings_status_category_created", table_name="listings")
    op.drop_index("ix_listings_seller_id", table_name="listings")
    op.drop_table("listings")
    op.drop_index("ix_categories_slug", table_name="categories")
    op.drop_table("categories")
