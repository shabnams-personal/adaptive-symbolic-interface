"""add psychology bands for psymed engine

Revision ID: c4e8a1b2d9f0
Revises: b95de33ef9b0
Create Date: 2026-11-29

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c4e8a1b2d9f0"
down_revision: Union[str, Sequence[str], None] = "b95de33ef9b0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    band = sa.Enum("low", "high", name="psychology_band_enum")
    band.create(op.get_bind(), checkfirst=True)
    op.add_column(
        "patient_profiles",
        sa.Column("absorption", band, nullable=False, server_default="low"),
    )
    op.add_column(
        "patient_profiles",
        sa.Column("anxiety", band, nullable=False, server_default="low"),
    )
    op.add_column(
        "patient_profiles",
        sa.Column("autonomy", band, nullable=False, server_default="low"),
    )
    op.add_column(
        "patient_profiles",
        sa.Column("dissociation", band, nullable=False, server_default="low"),
    )


def downgrade() -> None:
    op.drop_column("patient_profiles", "dissociation")
    op.drop_column("patient_profiles", "autonomy")
    op.drop_column("patient_profiles", "anxiety")
    op.drop_column("patient_profiles", "absorption")
    sa.Enum(name="psychology_band_enum").drop(op.get_bind(), checkfirst=True)
