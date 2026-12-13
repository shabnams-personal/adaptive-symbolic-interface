"""Snippet banks: which ones a run uses, and loading them as one.

A run's bank list is chosen at Stage 2 (`plan_stage2.py --bank`, default the
seed bank) and recorded in 02-selection.json under `banks`; every later tool
reads it from there, so a run is checked against exactly the banks it drew on.
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
DEFAULT = ["bank/snippets.yaml"]


def rel(p) -> str:
    """A bank path as recorded: relative paths are the engine's (relative to the repo), never the
    caller's working directory, so the engine runs the same from any directory."""
    p = Path(p)
    p = (p if p.is_absolute() else REPO / p).resolve()
    try:
        return str(p.relative_to(REPO))
    except ValueError:
        return str(p)


_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)   # libyaml: about 7x faster on the book bank, same safe semantics


def load(paths: list[str] | None = None) -> dict:
    """All snippets from the given banks, keyed by id. Duplicate ids are an error."""
    paths = [rel(p) for p in (paths or DEFAULT)]
    out: dict = {}
    for p in paths:
        for s in yaml.load((REPO / p).read_text(), Loader=_LOADER)["snippets"]:
            if s["id"] in out:
                raise ValueError(f"snippet id {s['id']} appears in more than one bank ({p})")
            out[s["id"]] = {**s, "_bank": p}
    return {"paths": paths, "snippets": out}


def for_selection(selection_json: Path) -> list[str]:
    """The bank list a Stage 2 selection recorded (older selections: one `bank`)."""
    S = json.loads(Path(selection_json).read_text())
    return S.get("banks") or [S.get("bank", DEFAULT[0])]
