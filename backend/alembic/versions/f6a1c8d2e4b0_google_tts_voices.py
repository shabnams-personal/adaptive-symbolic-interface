"""google cloud tts voice names

Revision ID: f6a1c8d2e4b0
Revises: e5b0c7d1a2f3
Create Date: 2026-11-30

"""
from typing import Sequence, Union

from alembic import op


revision: str = "f6a1c8d2e4b0"
down_revision: Union[str, Sequence[str], None] = "e5b0c7d1a2f3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_VOICES = ("aoede", "kore", "leda", "charon", "fenrir", "puck")
OLD_VOICES = ("alloy", "echo", "fable", "onyx", "nova", "shimmer")


def upgrade() -> None:
    op.execute("ALTER TABLE patient_profiles ALTER COLUMN voice_preference DROP DEFAULT")
    op.execute(
        "ALTER TABLE patient_profiles ALTER COLUMN voice_preference TYPE VARCHAR "
        "USING voice_preference::text"
    )
    op.execute("DROP TYPE IF EXISTS voice_preference_enum")
    op.execute("UPDATE patient_profiles SET voice_preference = 'leda'")
    quoted = ", ".join(f"'{name}'" for name in NEW_VOICES)
    op.execute(f"CREATE TYPE voice_preference_enum AS ENUM ({quoted})")
    op.execute(
        "ALTER TABLE patient_profiles ALTER COLUMN voice_preference "
        "TYPE voice_preference_enum USING voice_preference::voice_preference_enum"
    )
    op.execute("ALTER TABLE patient_profiles ALTER COLUMN voice_preference SET DEFAULT 'leda'")


def downgrade() -> None:
    op.execute("ALTER TABLE patient_profiles ALTER COLUMN voice_preference DROP DEFAULT")
    op.execute(
        "ALTER TABLE patient_profiles ALTER COLUMN voice_preference TYPE VARCHAR "
        "USING voice_preference::text"
    )
    op.execute("DROP TYPE IF EXISTS voice_preference_enum")
    op.execute("UPDATE patient_profiles SET voice_preference = 'nova'")
    quoted = ", ".join(f"'{name}'" for name in OLD_VOICES)
    op.execute(f"CREATE TYPE voice_preference_enum AS ENUM ({quoted})")
    op.execute(
        "ALTER TABLE patient_profiles ALTER COLUMN voice_preference "
        "TYPE voice_preference_enum USING voice_preference::voice_preference_enum"
    )
    op.execute("ALTER TABLE patient_profiles ALTER COLUMN voice_preference SET DEFAULT 'nova'")
