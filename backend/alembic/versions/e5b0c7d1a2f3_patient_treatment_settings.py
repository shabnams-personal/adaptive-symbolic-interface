"""patient treatment type and duration set by clinician

Revision ID: e5b0c7d1a2f3
Revises: d7f2a9c3b1e4
Create Date: 2026-11-30

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e5b0c7d1a2f3"
down_revision: Union[str, Sequence[str], None] = "d7f2a9c3b1e4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "patient_profiles",
        sa.Column("treatment_type", sa.String(length=50), nullable=False, server_default="lllt"),
    )
    op.add_column(
        "patient_profiles",
        sa.Column("treatment_duration_min", sa.Integer(), nullable=False, server_default="20"),
    )


def downgrade() -> None:
    op.drop_column("patient_profiles", "treatment_duration_min")
    op.drop_column("patient_profiles", "treatment_type")
