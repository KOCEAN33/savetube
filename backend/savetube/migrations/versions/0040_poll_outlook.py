"""What the last polls saw, for the next event of a failed job

listing_entry: the approximate upload time, the availability and the live status a poll
filters by. source: whether its last listing was empty, and since when its polls fail.

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-25 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0040'
down_revision: str | None = '0039'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # source first, as its readers lock the two tables. The other order can deadlock with one.
    op.add_column(
        'source',
        sa.Column('listing_empty', sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.add_column('source', sa.Column('failing_since', sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        'listing_entry', sa.Column('published_at', sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column('listing_entry', sa.Column('availability', sa.Text(), nullable=True))
    op.add_column('listing_entry', sa.Column('live_status', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('source', 'failing_since')
    op.drop_column('source', 'listing_empty')
    op.drop_column('listing_entry', 'live_status')
    op.drop_column('listing_entry', 'availability')
    op.drop_column('listing_entry', 'published_at')
