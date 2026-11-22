"""Add versioned recipe documents and 1024-dimensional bge-m3 vectors."""
from alembic import op
from pgvector.sqlalchemy import Vector
import sqlalchemy as sa

revision = "0002_recipe_vectors"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column(
        "recipes",
        sa.Column("knowledge_version", sa.Integer(), server_default=sa.text("1"), nullable=False),
    )
    op.create_table(
        "recipe_embeddings",
        sa.Column("recipe_id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("recipe_version", sa.Integer(), nullable=False),
        sa.Column("model_key", sa.String(64), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("document", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(1024), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["recipe_id"], ["recipes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("recipe_id", "model_key"),
    )
    op.create_index(
        "ix_recipe_embeddings_cosine",
        "recipe_embeddings",
        ["embedding"],
        unique=False,
        postgresql_using="hnsw",
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )


def downgrade() -> None:
    op.drop_index("ix_recipe_embeddings_cosine", table_name="recipe_embeddings")
    op.drop_table("recipe_embeddings")
    op.drop_column("recipes", "knowledge_version")
    # Leave the database-wide vector extension available to other schemas/apps.
