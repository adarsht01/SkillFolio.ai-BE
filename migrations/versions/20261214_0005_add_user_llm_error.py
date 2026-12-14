"""Store private LLM provider status on user accounts."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261214_0005"
down_revision: Union[str, None] = "20261214_0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("llm_error", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "llm_error")
