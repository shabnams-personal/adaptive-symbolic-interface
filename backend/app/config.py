from typing import Literal

from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    database_url: str = "postgresql://postgres:postgres@localhost:5432/asi_prototype"
    openai_api_key: str = ""
    google_tts_api_key: str = ""
    jwt_secret: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_days: int = 30
    clinician_invite_code: str = "asi-clinician-2025"
    allowed_origins: str = "http://localhost:5173"
    psymed_engine_root: str = ""
    psymed_runs_dir: str = ""
    psymed_model_provider: str = "openai"
    psymed_model_id: str = "gpt-4o-mini"
    psymed_timeout_s: int = 1800
    # Send the patient's first name to the engine (00-profile.yaml `client.first_name`).
    # Engine 2026-12-02 fills `{patient_first_name}` in code after every mode; the name is
    # never sent to a model or written into the library.
    psymed_send_patient_name: bool = True
    # Engine run mode: fast (recommended; library or reconstruct, no model call), standard
    # (~30 s, one model smoothing pass), or deep (~10 min, full writer and critic loop).
    psymed_mode: Literal["fast", "standard", "deep"] = "fast"
    # Fast mode when no exact stored script: reconstruct (default; rebuild by code) |
    # standard (reconstruct, then write with a model) | preparing (stored scripts only).
    psymed_on_miss: Literal["reconstruct", "standard", "preparing"] = "reconstruct"
    # Dev only: accept scripts that fail the engine's checks. Deep mode: the deterministic
    # checks. Standard mode (and fast mode when it falls through to standard): also the
    # safety check and the word and timing checks.
    psymed_allow_failed_checks: bool = False

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


@lru_cache
def get_settings() -> Settings:
    return Settings()
