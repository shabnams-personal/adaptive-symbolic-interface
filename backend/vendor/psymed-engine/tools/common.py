"""Shared engine helpers: the repo root, how paths are recorded, procedure facts, run options.

The engine's contract with an app is three files in a run folder (see
process/80-engine-contract.md):
  00-context.yaml   the clinic spec
  00-profile.yaml   the client spec (survey results as bands, prior sessions)
  00-run.yaml       run options (optional): case id, label, feedback, model choice
Run folders may live anywhere; rules, prompts, banks and the taxonomy stay in the repo.
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
GENERIC_MODEL_KEYS = ("effort", "max_tokens", "timeout_s")   # meaningful for any provider


def rel(p) -> str:
    """How a path is written into an artifact: repo-relative inside the repo (outputs then carry no
    machine paths, and runs under runs/ stay byte-identical on replay), absolute outside it."""
    p = Path(p).resolve()
    return str(p.relative_to(REPO)) if p.is_relative_to(REPO) else str(p)


def procedure_facts(ctx: dict) -> dict:
    """The procedure's minutes for this case: the clinic spec's `procedure_duration_min` and
    `audio_target_min` where given, else the engine default in rules/procedures/<procedure>.yaml."""
    path = REPO / "rules" / "procedures" / f"{ctx['procedure']}.yaml"
    proc = yaml.safe_load(path.read_text())
    out = {"procedure_id": proc["procedure_id"], "name": proc["name"], "sensations": proc.get("sensations", [])}
    for key, ckey in (("duration_min", "procedure_duration_min"), ("audio_target_min", "audio_target_min")):
        if ctx.get(ckey) is not None:
            out[key], out[f"{key}_source"] = ctx[ckey], f"clinic spec {ckey}"
        else:
            out[key], out[f"{key}_source"] = proc[key], f"{rel(path)} {key}"
    return out


def run_options(run: Path) -> dict:
    """00-run.yaml if present, else {} (every option has a default)."""
    p = Path(run) / "00-run.yaml"
    return (yaml.safe_load(p.read_text()) or {}) if p.exists() else {}


def model_for(base: dict, options: dict, agent: str) -> tuple[dict, str]:
    """The model settings and effort for one agent (`writer`, `critic`, `coder`).

    Order: the engine config (`base`, from rules/*.yaml), then 00-run.yaml `model`, then
    00-run.yaml `agents.<agent>`. An override that changes the provider does not inherit the
    base's provider-specific keys (model id, region, refusal fallback), only GENERIC_MODEL_KEYS."""
    cfg = dict(base)
    for over in (options.get("model") or {}, (options.get("agents") or {}).get(agent) or {}):
        if over.get("provider") and over["provider"] != cfg.get("provider"):
            cfg = {k: cfg[k] for k in GENERIC_MODEL_KEYS if k in cfg}
        cfg.update(over)
    effort = cfg.get("effort")
    return cfg, (effort.get(agent) if isinstance(effort, dict) else effort)


SCREENING_PREFIX = {"phobias": "phobia.", "avoidances": "avoid.", "ptsd_topics": "ptsd."}


def screening_vocabulary() -> dict:
    """{category: {key: constraint}} from rules/hard-constraints.yaml `screening`; the key is the
    id after its prefix (phobia.spiders -> spiders), which is what a client spec lists."""
    H = yaml.safe_load((REPO / "rules" / "hard-constraints.yaml").read_text())
    return {cat: {c["id"].removeprefix(SCREENING_PREFIX[cat]): c for c in items}
            for cat, items in (H.get("screening") or {}).items()}


def screening_errors(profile: dict) -> list[str]:
    voc, errs = screening_vocabulary(), []
    for cat, keys in (profile.get("screening") or {}).items():
        if cat not in voc:
            errs.append(f"profile.screening.{cat}: unknown (known: {', '.join(voc)})")
            continue
        errs += [f"profile.screening.{cat}: {k!r} unknown (known: {', '.join(voc[cat])})"
                 for k in keys or [] if k not in voc[cat]]
    return errs


def active_constraints(profile: dict | None) -> list[dict]:
    """The hard constraints for this patient: every general one, plus the screening ones
    the client spec selects."""
    H = yaml.safe_load((REPO / "rules" / "hard-constraints.yaml").read_text())
    voc = screening_vocabulary()
    picked = [voc[cat][k] for cat, keys in ((profile or {}).get("screening") or {}).items()
              for k in keys or [] if cat in voc and k in voc[cat]]
    return list(H["constraints"]) + picked


def lexeme_hits(text: str, constraint: dict) -> list[str]:
    """The constraint's lexemes found in `text`: stems by default, whole words with match: word."""
    whole = constraint.get("match") == "word"
    out = []
    for lex in constraint.get("lexemes", []):
        word = whole or str(lex).startswith("=")           # "=numb": that whole word only (not "number")
        lex = str(lex).lstrip("=")
        pat = r"\b" + re.escape(lex.lower()).replace(r"\ ", r"\s+") + (r"\b" if word else "")
        if re.search(pat, text, re.I):
            out.append(lex)
    return out


def review_wanted(options: dict) -> bool:
    """Whether a run produces the SME review content (Stage 4, review layout): `feedback` in
    00-run.yaml, defaulting to true in deep mode only."""
    return options.get("feedback", options.get("mode", "deep") == "deep")
