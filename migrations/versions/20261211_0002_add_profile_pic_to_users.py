"""Add the optional profile picture object key to users."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261211_0002"
down_revision: Union[str, None] = "20261210_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add a nullable storage object key to each user profile."""
    op.add_column("users", sa.Column("profile_pic", sa.String(length=1024), nullable=True))


def downgrade() -> None:
    """Remove the profile picture key column."""
    op.drop_column("users", "profile_pic")
