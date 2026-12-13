"""single script and audio per session

Revision ID: d7f2a9c3b1e4
Revises: c4e8a1b2d9f0
Create Date: 2026-11-29

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d7f2a9c3b1e4"
down_revision: Union[str, Sequence[str], None] = "c4e8a1b2d9f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("ritual_sessions", sa.Column("script_text", sa.Text(), nullable=True))
    op.add_column("ritual_sessions", sa.Column("audio_path", sa.String(), nullable=True))
    op.drop_column("ritual_sessions", "script_before")
    op.drop_column("ritual_sessions", "script_during")
    op.drop_column("ritual_sessions", "script_after")
    op.drop_column("ritual_sessions", "audio_before_path")
    op.drop_column("ritual_sessions", "audio_during_path")
    op.drop_column("ritual_sessions", "audio_after_path")


def downgrade() -> None:
    op.add_column("ritual_sessions", sa.Column("audio_after_path", sa.String(), nullable=True))
    op.add_column("ritual_sessions", sa.Column("audio_during_path", sa.String(), nullable=True))
    op.add_column("ritual_sessions", sa.Column("audio_before_path", sa.String(), nullable=True))
    op.add_column("ritual_sessions", sa.Column("script_after", sa.Text(), nullable=True))
    op.add_column("ritual_sessions", sa.Column("script_during", sa.Text(), nullable=True))
    op.add_column("ritual_sessions", sa.Column("script_before", sa.Text(), nullable=True))
    op.drop_column("ritual_sessions", "audio_path")
    op.drop_column("ritual_sessions", "script_text")
