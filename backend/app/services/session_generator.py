"""
Generate a session script by running the vendored Psymedics engine.

The engine owns template selection, personalization, writer/critic, and guards.
This module writes the three input files, runs tools/run_case.py, and folds
script.json passages into ASI's before / during / after player.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

from app.config import get_settings
from app.models.patient_profile import PatientProfile
from app.models.session import RitualSession

logger = logging.getLogger(__name__)

VALID_BANDS = {"low", "high"}

# Fixed clinic settings for ASI (not configurable per clinic or per patient).
CLINICAL_SETTING = "pain-clinic"
DELIVERY_CONTEXT = "clinic"
TOOLS_AVAILABLE = ["audio"]

# Duration the clinician can set, in minutes.
TREATMENT_DURATION_MIN = 5
TREATMENT_DURATION_MAX = 40
# Minutes of audio kept back from the treatment length (setup, late starts).
AUDIO_BUFFER_MIN = 2

# Engine duration buckets (rules/duration-buckets.yaml), keyed by upper bound in minutes.
_BUCKETS = [(10, "brief"), (15, "short"), (25, "standard"), (TREATMENT_DURATION_MAX + 1, "extended")]


def duration_bucket_for(minutes: int) -> str:
    for upper, name in _BUCKETS:
        if minutes < upper:
            return name
    return "extended"


def audio_target_for(minutes: int) -> int:
    return max(1, minutes - AUDIO_BUFFER_MIN)


def list_treatments() -> list[dict[str, Any]]:
    """Treatment types the engine can run: one per file in rules/procedures/."""
    treatments = []
    for path in sorted((engine_root() / "rules" / "procedures").glob("*.yaml")):
        data = yaml.safe_load(path.read_text()) or {}
        treatments.append({
            "id": path.stem,
            "name": data.get("name", path.stem),
            "default_duration_min": data.get("duration_min"),
        })
    return treatments


def engine_root() -> Path:
    settings = get_settings()
    if settings.psymed_engine_root:
        return Path(settings.psymed_engine_root).expanduser().resolve()
    return Path(__file__).resolve().parents[2] / "vendor" / "psymed-engine"


def run_dir_for(session_id: str) -> Path:
    settings = get_settings()
    if settings.psymed_runs_dir:
        base = Path(settings.psymed_runs_dir).expanduser().resolve()
    else:
        base = Path(__file__).resolve().parents[2] / "media" / "engine_runs"
    path = base / session_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def _band(value: str | None, default: str = "low") -> str:
    v = (value or default).lower()
    return v if v in VALID_BANDS else default


def clinic_context(profile: PatientProfile) -> dict[str, Any]:
    objective = (profile.treatment_context or "").strip() or (
        "Reduce procedural anxiety and pain during treatment"
    )
    minutes = profile.treatment_duration_min
    return {
        "clinical_setting": CLINICAL_SETTING,
        "delivery_context": DELIVERY_CONTEXT,
        "procedure": profile.treatment_type,
        "objective": objective,
        "duration_bucket": duration_bucket_for(minutes),
        "procedure_duration_min": minutes,
        "audio_target_min": audio_target_for(minutes),
        "tools_available": list(TOOLS_AVAILABLE),
        "top_requirements": ["patient-stays-responsive", "no-deep-dissociation"],
    }


def client_profile(profile: PatientProfile) -> dict[str, Any]:
    data: dict[str, Any] = {
        "psychology": {
            "absorption": _band(profile.absorption),
            "anxiety": _band(profile.anxiety),
            "autonomy": _band(profile.autonomy),
            "dissociation": _band(profile.dissociation),
        },
        "prior_sessions": [],
    }
    # Engine fills `{patient_first_name}` after generation (never sent to a model). Toggle with
    # PSYMED_SEND_PATIENT_NAME. Invalid names (non-letters) make the engine halt with exit 3.
    name = (profile.first_name or "").strip()
    if get_settings().psymed_send_patient_name and name:
        data["client"] = {"first_name": name}
    return data


def run_options(session: RitualSession) -> dict[str, Any]:
    settings = get_settings()
    opts: dict[str, Any] = {
        "case_id": session.id.split("-")[0],
        "label": f"session-{session.session_number}",
        # Mode comes from PSYMED_MODE (fast | standard | deep). Feedback off: the app handles
        # user feedback itself, so the engine adds no SME review content.
        # on_miss:reconstruct rebuilds from the shipped library with no model call when there
        # is no exact stored script (engine 2026-12-02 contract §0).
        "mode": settings.psymed_mode,
        "on_miss": settings.psymed_on_miss,
        "feedback": False,
    }
    if settings.psymed_model_provider:
        opts["model"] = {
            "provider": settings.psymed_model_provider,
            "id": settings.psymed_model_id,
        }
    return opts


def _write_inputs(run_dir: Path, profile: PatientProfile, session: RitualSession) -> None:
    (run_dir / "00-context.yaml").write_text(
        yaml.safe_dump(clinic_context(profile), sort_keys=False, allow_unicode=True)
    )
    (run_dir / "00-profile.yaml").write_text(
        yaml.safe_dump(client_profile(profile), sort_keys=False, allow_unicode=True)
    )
    (run_dir / "00-run.yaml").write_text(
        yaml.safe_dump(run_options(session), sort_keys=False, allow_unicode=True)
    )


def build_timeline(script: dict[str, Any]) -> list[dict[str, Any]]:
    """Speech and pauses in order. Each item is {"say": str} or {"pause_s": float}."""
    items: list[dict[str, Any]] = []
    for passage in script.get("passages") or []:
        for seg in passage.get("segments") or []:
            say = seg.get("say")
            if isinstance(say, str) and say.strip():
                items.append({"say": say.strip()})
                continue
            pause = seg.get("pause_s")
            if isinstance(pause, (int, float)) and pause > 0:
                items.append({"pause_s": float(pause)})
    return items


def spoken_script(timeline: list[dict[str, Any]]) -> str:
    return "\n\n".join(item["say"] for item in timeline if item.get("say"))


def _status_message(run_dir: Path, fallback: str) -> str:
    status_path = run_dir / "run-status.json"
    if not status_path.exists():
        return fallback
    try:
        data = json.loads(status_path.read_text())
    except json.JSONDecodeError:
        return fallback
    return data.get("message") or data.get("status") or fallback


def _failed_checks_summary(run_dir: Path) -> str:
    path = run_dir / "guard-report.json"
    if not path.exists():
        return "See guard-report.md."
    try:
        checks = json.loads(path.read_text()).get("checks") or []
    except json.JSONDecodeError:
        return "See guard-report.md."
    failed = [c for c in checks if c.get("status") == "fail"]
    if not failed:
        return "See guard-report.md."
    parts = [f"{c.get('check_id')} {c.get('check')}" for c in failed]
    return "Failed: " + "; ".join(parts) + "."


def _run_engine(run_dir: Path) -> None:
    settings = get_settings()
    root = engine_root()
    runner = root / "tools" / "run_case.py"
    if not runner.exists():
        raise FileNotFoundError(
            f"Psymedics engine not found at {root}. Set PSYMED_ENGINE_ROOT."
        )

    env = os.environ.copy()
    if settings.openai_api_key:
        env.setdefault("OPENAI_API_KEY", settings.openai_api_key)
    # The OpenAI adapter in the vendored llm.py uses this for the safety check, whose
    # engine config pins a Claude model id that OpenAI cannot serve.
    env.setdefault("PSYMED_MODEL_ID", settings.psymed_model_id)

    logger.info("Running Psymedics engine in %s", run_dir)
    proc = subprocess.run(
        [sys.executable, "-I", str(runner), str(run_dir)],
        cwd=str(root),
        env=env,
        capture_output=True,
        text=True,
        timeout=settings.psymed_timeout_s,
    )
    if proc.stdout:
        logger.info(proc.stdout[-4000:])
    if proc.stderr:
        logger.warning(proc.stderr[-4000:])

    if proc.returncode == 0:
        return
    if proc.returncode == 2:
        summary = _failed_checks_summary(run_dir)
        if settings.psymed_allow_failed_checks:
            logger.warning(
                "Engine deterministic checks failed; continuing because "
                "PSYMED_ALLOW_FAILED_CHECKS is on. %s",
                summary,
            )
            return
        raise RuntimeError(
            "Engine script failed its deterministic checks (not ready for patients). "
            f"{summary} Details: {run_dir / 'guard-report.md'}"
        )
    if proc.returncode == 3:
        raise RuntimeError(
            "Engine halted (no suitable template or invalid clinic spec): "
            + _status_message(run_dir, "see 01-template-selection.md")
        )
    if proc.returncode == 4:
        # Standard mode (or fast mode falling through to it) could not produce a script that
        # passed every check, and no stored script fits. The engine queued a deep run; ASI has
        # no job to wait for it.
        reason = _status_message(run_dir, "see run-status.json")
        if settings.psymed_allow_failed_checks:
            # Dev only. The engine deletes script.json when a run fails, but it leaves the
            # script it wrote before the failing check in gen/standard/. Use that one.
            candidate = run_dir / "gen" / "standard" / "script.json"
            if candidate.exists():
                logger.warning(
                    "Engine checks failed; using the unchecked script because "
                    "PSYMED_ALLOW_FAILED_CHECKS is on. %s",
                    reason,
                )
                shutil.copyfile(candidate, run_dir / "script.json")
                return
            logger.warning(
                "PSYMED_ALLOW_FAILED_CHECKS is on, but the engine wrote no script to fall back on. %s",
                reason,
            )
        raise RuntimeError(
            "Engine could not produce a script that passed its checks this time. "
            "Please regenerate the session. Details: "
            + _status_message(run_dir, "see run-status.json")
        )
    tail = (proc.stderr or proc.stdout or "").strip()[-500:]
    raise RuntimeError(
        _status_message(run_dir, f"Engine failed (exit {proc.returncode})")
        + (f": {tail}" if tail else "")
    )


def generate_session_scripts(
    profile: PatientProfile,
    session_number: int,
    intervention_type: str,
    valence_dial: float,
    previous_feedback: list,
    session: RitualSession | None = None,
) -> tuple[str, list[dict[str, Any]]]:
    """Return (spoken text, timeline with pauses). Extra args kept for call-site compatibility."""
    del session_number, intervention_type, valence_dial, previous_feedback
    if session is None:
        raise ValueError("session is required for Psymedics generation")

    run_dir = run_dir_for(session.id)
    _write_inputs(run_dir, profile, session)
    _run_engine(run_dir)

    script_path = run_dir / "script.json"
    if not script_path.exists():
        raise RuntimeError("Engine reported success but script.json is missing")
    script = json.loads(script_path.read_text())
    timeline = build_timeline(script)
    text = spoken_script(timeline)
    if not text:
        raise RuntimeError("Engine script contained no spoken passages")
    session.duration_seconds = script.get("target_s")
    return text, timeline
