"""Store an optional failure reason for knowledge source processing."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261214_0004"
down_revision: Union[str, None] = "20261212_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("knowledge_sources", sa.Column("processing_error", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("knowledge_sources", "processing_error")
