"""Allow only one LLM provider key per user."""

from typing import Sequence, Union

from alembic import op

revision: str = "20261214_0006"
down_revision: Union[str, None] = "20261214_0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Keep each user's most recently updated key and enforce one key per user."""
    op.execute(
        """
        WITH ranked_credentials AS (
            SELECT id,
                   ROW_NUMBER() OVER (
                       PARTITION BY user_id
                       ORDER BY updated_at DESC, created_at DESC, id DESC
                   ) AS row_number
            FROM llm_credentials
        )
        DELETE FROM llm_credentials
        WHERE id IN (
            SELECT id FROM ranked_credentials WHERE row_number > 1
        )
        """
    )
    op.drop_constraint(
        "uq_llm_credentials_user_provider", "llm_credentials", type_="unique"
    )
    op.create_unique_constraint(
        "uq_llm_credentials_user_id", "llm_credentials", ["user_id"]
    )


def downgrade() -> None:
    """Restore the prior per-user-and-provider uniqueness rule."""
    op.drop_constraint("uq_llm_credentials_user_id", "llm_credentials", type_="unique")
    op.create_unique_constraint(
        "uq_llm_credentials_user_provider",
        "llm_credentials",
        ["user_id", "provider"],
    )
