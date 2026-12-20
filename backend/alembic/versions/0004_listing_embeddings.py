"""add listing embedding column and HNSW index

Revision ID: 0004_listing_embeddings
Revises: 0003_chat_reviews_moderation
Create Date: 2026-12-18 00:30:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_listing_embeddings"
down_revision: Union[str, None] = "0003_chat_reviews_moderation"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("listings", sa.Column("embedding_json", sa.Text(), nullable=True))

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # 384 dimensions matches sentence-transformers/all-MiniLM-L6-v2
        op.execute("ALTER TABLE listings ADD COLUMN IF NOT EXISTS embedding vector(384);")
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_listings_embedding_hnsw "
            "ON listings USING hnsw (embedding vector_cosine_ops);"
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("DROP INDEX IF EXISTS ix_listings_embedding_hnsw;")
        op.execute("ALTER TABLE listings DROP COLUMN IF EXISTS embedding;")

    op.drop_column("listings", "embedding_json")
