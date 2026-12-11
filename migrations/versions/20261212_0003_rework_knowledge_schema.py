"""Replace source chunks with typed knowledge items and source metadata."""

from typing import Sequence, Union

from alembic import op
import pgvector.sqlalchemy
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261212_0003"
down_revision: Union[str, None] = "20261211_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Reshape knowledge sources and migrate legacy chunks into knowledge items."""
    bind = op.get_bind()
    source_type_enum = postgresql.ENUM(
        "file", "manual", name="knowledge_source_type", create_type=False
    )
    source_status_enum = postgresql.ENUM(
        "uploaded",
        "in_progress",
        "failed",
        "success",
        name="knowledge_source_status",
        create_type=False,
    )
    cardinality_enum = postgresql.ENUM(
        "one", "many", name="knowledge_cardinality", create_type=False
    )
    source_type_enum.create(bind, checkfirst=True)
    source_status_enum.create(bind, checkfirst=True)
    cardinality_enum.create(bind, checkfirst=True)

    op.drop_constraint("ck_knowledge_sources_source_type", "knowledge_sources", type_="check")
    op.drop_constraint("ck_knowledge_sources_status", "knowledge_sources", type_="check")
    op.add_column(
        "knowledge_sources",
        sa.Column("source_type_new", source_type_enum, nullable=True),
    )
    op.add_column(
        "knowledge_sources",
        sa.Column("status_new", source_status_enum, nullable=True),
    )
    op.add_column("knowledge_sources", sa.Column("file_name", sa.String(length=255), nullable=True))
    op.add_column(
        "knowledge_sources", sa.Column("s3_object_key", sa.String(length=1024), nullable=True)
    )
    op.add_column("knowledge_sources", sa.Column("bucket_name", sa.String(length=255), nullable=True))
    op.add_column(
        "knowledge_sources",
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    op.add_column("knowledge_sources", sa.Column("raw_text", sa.Text(), nullable=True))

    op.execute(
        """
        UPDATE knowledge_sources AS source
        SET source_type_new = CASE
                WHEN source.source_type = 'manual' THEN 'manual'::knowledge_source_type
                ELSE 'file'::knowledge_source_type
            END,
            status_new = CASE source.status
                WHEN 'pending' THEN 'uploaded'::knowledge_source_status
                WHEN 'processing' THEN 'in_progress'::knowledge_source_status
                WHEN 'failed' THEN 'failed'::knowledge_source_status
                WHEN 'ready' THEN 'success'::knowledge_source_status
                ELSE 'failed'::knowledge_source_status
            END,
            file_name = CASE
                WHEN source.source_type = 'manual' THEN NULL
                ELSE COALESCE(source.original_filename, source.source_name)
            END,
            s3_object_key = source.storage_key,
            raw_text = CASE
                WHEN source.source_type = 'manual' THEN (
                    SELECT string_agg(chunk.chunk_text, E'\\n' ORDER BY chunk.chunk_index)
                    FROM knowledge_source_chunks AS chunk
                    WHERE chunk.knowledge_source_id = source.id
                )
                ELSE NULL
            END
        """
    )
    op.alter_column("knowledge_sources", "source_type_new", nullable=False)
    op.alter_column(
        "knowledge_sources",
        "status_new",
        nullable=False,
        server_default="uploaded",
    )
    op.drop_column("knowledge_sources", "source_type")
    op.drop_column("knowledge_sources", "status")
    op.alter_column("knowledge_sources", "source_type_new", new_column_name="source_type")
    op.alter_column("knowledge_sources", "status_new", new_column_name="status")
    for column_name in (
        "source_name",
        "storage_provider",
        "storage_key",
        "source_url",
        "original_filename",
        "content_type",
        "file_size_bytes",
        "sha256",
        "updated_at",
    ):
        op.drop_column("knowledge_sources", column_name)
    op.create_unique_constraint(
        "uq_knowledge_sources_id_user", "knowledge_sources", ["id", "user_id"]
    )

    op.create_table(
        "knowledge_types",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("type", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("cardinality", cardinality_enum, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_types")),
        sa.UniqueConstraint("user_id", "type", name="uq_knowledge_types_user_type"),
        sa.UniqueConstraint(
            "user_id", "type", "cardinality", name="uq_knowledge_types_user_type_cardinality"
        ),
    )
    op.create_index("ix_knowledge_types_user_id", "knowledge_types", ["user_id"])

    op.create_table(
        "knowledge_items",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("type", sa.String(length=100), nullable=False),
        sa.Column("cardinality", cardinality_enum, nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("labels", postgresql.ARRAY(sa.String()), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("embedding", pgvector.sqlalchemy.Vector(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["source_id", "user_id"],
            ["knowledge_sources.id", "knowledge_sources.user_id"],
            ondelete="CASCADE",
            name="fk_knowledge_items_source_user",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "type", "cardinality"],
            ["knowledge_types.user_id", "knowledge_types.type", "knowledge_types.cardinality"],
            ondelete="CASCADE",
            name="fk_knowledge_items_user_type_cardinality",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_items")),
    )
    op.create_index("ix_knowledge_items_user_id", "knowledge_items", ["user_id"])
    op.create_index("ix_knowledge_items_source_id", "knowledge_items", ["source_id"])
    op.create_index(
        "ix_knowledge_items_user_active", "knowledge_items", ["user_id", "is_active"]
    )

    op.execute(
        """
        INSERT INTO knowledge_types (user_id, type, description, cardinality)
        SELECT DISTINCT source.user_id,
               'legacy_chunk',
               'Migrated from the previous knowledge source chunk schema.',
               'many'::knowledge_cardinality
        FROM knowledge_source_chunks AS chunk
        JOIN knowledge_sources AS source ON source.id = chunk.knowledge_source_id
        """
    )
    op.execute(
        """
        INSERT INTO knowledge_items (
            user_id, source_id, type, cardinality, title, data, labels, is_active,
            embedding, created_at, updated_at
        )
        SELECT source.user_id,
               source.id,
               'legacy_chunk',
               'many'::knowledge_cardinality,
               COALESCE(source.file_name, 'Migrated text chunk'),
               jsonb_build_object('text', chunk.chunk_text, 'chunk_index', chunk.chunk_index),
               '{}',
               source.is_active,
               chunk.embedding,
               chunk.created_at,
               chunk.created_at
        FROM knowledge_source_chunks AS chunk
        JOIN knowledge_sources AS source ON source.id = chunk.knowledge_source_id
        """
    )
    op.drop_table("knowledge_source_chunks")


def downgrade() -> None:
    """Restore the previous chunk-based schema, retaining item text and embeddings."""
    op.create_table(
        "knowledge_source_chunks",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("knowledge_source_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("chunk_text", sa.Text(), nullable=False),
        sa.Column("embedding", pgvector.sqlalchemy.Vector(), nullable=True),
        sa.Column("embedding_model", sa.String(length=128), nullable=True),
        sa.Column("embedding_dimensions", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(
            ["knowledge_source_id"], ["knowledge_sources.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_knowledge_source_chunks")),
        sa.UniqueConstraint(
            "knowledge_source_id", "chunk_index", name="uq_knowledge_source_chunks_source_index"
        ),
    )
    op.execute(
        """
        INSERT INTO knowledge_source_chunks (
            knowledge_source_id, chunk_index, chunk_text, embedding, created_at
        )
        SELECT source_id,
               row_number() OVER (PARTITION BY source_id ORDER BY created_at, id) - 1,
               COALESCE(data->>'text', data::text),
               embedding,
               created_at
        FROM knowledge_items
        """
    )

    op.drop_index("ix_knowledge_items_user_active", table_name="knowledge_items")
    op.drop_index("ix_knowledge_items_source_id", table_name="knowledge_items")
    op.drop_index("ix_knowledge_items_user_id", table_name="knowledge_items")
    op.drop_table("knowledge_items")
    op.drop_index("ix_knowledge_types_user_id", table_name="knowledge_types")
    op.drop_table("knowledge_types")
    op.drop_constraint("uq_knowledge_sources_id_user", "knowledge_sources", type_="unique")

    source_type_enum = postgresql.ENUM("file", "manual", name="knowledge_source_type")
    source_status_enum = postgresql.ENUM(
        "uploaded", "in_progress", "failed", "success", name="knowledge_source_status"
    )
    cardinality_enum = postgresql.ENUM("one", "many", name="knowledge_cardinality")

    op.add_column("knowledge_sources", sa.Column("source_type_old", sa.String(length=32), nullable=True))
    op.add_column("knowledge_sources", sa.Column("status_old", sa.String(length=24), nullable=True))
    op.add_column("knowledge_sources", sa.Column("source_name", sa.String(length=255), nullable=True))
    op.add_column("knowledge_sources", sa.Column("storage_provider", sa.String(length=32), nullable=True))
    op.add_column("knowledge_sources", sa.Column("storage_key", sa.String(length=1024), nullable=True))
    op.add_column("knowledge_sources", sa.Column("source_url", sa.String(length=2048), nullable=True))
    op.add_column("knowledge_sources", sa.Column("original_filename", sa.String(length=255), nullable=True))
    op.add_column("knowledge_sources", sa.Column("content_type", sa.String(length=255), nullable=True))
    op.add_column("knowledge_sources", sa.Column("file_size_bytes", sa.BigInteger(), nullable=True))
    op.add_column("knowledge_sources", sa.Column("sha256", sa.String(length=64), nullable=True))
    op.add_column(
        "knowledge_sources",
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=True),
    )
    op.execute(
        """
        UPDATE knowledge_sources
        SET source_type_old = CASE source_type::text
                WHEN 'manual' THEN 'manual'
                ELSE 'resume'
            END,
            status_old = CASE status::text
                WHEN 'uploaded' THEN 'pending'
                WHEN 'in_progress' THEN 'processing'
                WHEN 'failed' THEN 'failed'
                ELSE 'ready'
            END,
            source_name = COALESCE(file_name, 'Migrated knowledge source'),
            original_filename = file_name,
            storage_key = s3_object_key
        """
    )
    op.alter_column("knowledge_sources", "source_type_old", nullable=False)
    op.alter_column("knowledge_sources", "status_old", nullable=False, server_default="pending")
    op.drop_column("knowledge_sources", "source_type")
    op.drop_column("knowledge_sources", "status")
    op.alter_column("knowledge_sources", "source_type_old", new_column_name="source_type")
    op.alter_column("knowledge_sources", "status_old", new_column_name="status")
    for column_name in ("file_name", "s3_object_key", "bucket_name", "is_active", "raw_text"):
        op.drop_column("knowledge_sources", column_name)
    op.create_check_constraint(
        "ck_knowledge_sources_source_type",
        "knowledge_sources",
        "source_type IN ('resume', 'certificate', 'manual')",
    )
    op.create_check_constraint(
        "ck_knowledge_sources_status",
        "knowledge_sources",
        "status IN ('pending', 'processing', 'ready', 'failed', 'deleting')",
    )

    cardinality_enum.drop(op.get_bind(), checkfirst=True)
    source_status_enum.drop(op.get_bind(), checkfirst=True)
    source_type_enum.drop(op.get_bind(), checkfirst=True)
