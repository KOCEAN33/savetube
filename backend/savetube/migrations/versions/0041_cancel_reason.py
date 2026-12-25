"""Why a job was cancelled

The Needs attention card tells a lost video from one the user excluded by it. The rows
cancelled before keep null, as nothing recorded their reason.

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-25 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '0041'
down_revision: str | None = '0040'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_REASONS = "'words', 'members', 'other', 'date', 'live', 'private', 'pick'"


def upgrade() -> None:
    op.add_column('job', sa.Column('cancel_reason', sa.String(length=32), nullable=True))
    op.create_check_constraint(
        op.f('ck_job_cancelreason'), 'job', f"cancel_reason IN ({_REASONS})"
    )


def downgrade() -> None:
    op.drop_column('job', 'cancel_reason')
