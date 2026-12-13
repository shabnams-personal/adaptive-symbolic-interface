#!/usr/bin/env python3
"""Write run.json — the manifest of one run directory.

Lists every artifact in the run with its stage, role, format, the tool that
produces it, what it is derived from, and (for a markdown view) the JSON it is
a twin of. A future review page loads the manifest instead of globbing the
directory.

A file the registry below does not know is listed under `unregistered` and the
tool exits 1: a new artifact type must be registered here, not slip in
unannounced.

Usage:
    python3 -I tools/write_manifest.py <run-dir>
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import rel as common_rel, review_wanted, run_options  # noqa: E402

MANIFEST_VERSION = "v1"

S1, S2P, S2S, S3 = ("01-template-selection.json", "02-personalization.json", "02-selection.json",
                    "03-adaptation-rules.json")
# file -> (stage, role, produced_by, derived_from)
REGISTRY = {
    "00-context.yaml":           (1, "input", "intake", []),
    "00-profile.yaml":           (2, "input", "intake", []),
    "00-run.yaml":               (None, "input", "app (run options)", []),
    "run-status.json":           (None, "status", "tools/run_case.py", []),
    "fast-log.json":             (None, "status", "tools/run_case.py (fast mode)", []),
    "standard-log.json":         (None, "status", "tools/run_case.py (standard mode)", []),
    "02-personalization.requested.json": (2, "output", "tools/plan_stage2.py (the plan asked for; fast mode served the first-session plan)", ["00-profile.yaml", S1]),
    "02-selection.requested.json": (2, "output", "tools/plan_stage2.py (the plan asked for)", ["00-profile.yaml", S1]),
    "03-adaptation-rules.requested.json": (3, "output", "tools/plan_stage3.py (the plan asked for)", [S1]),
    "script-plan.requested.md":  (3, "view", "tools/plan_stage3.py (the plan asked for)", [S1]),
    S1:                          (1, "output", "tools/select_template.py", ["00-context.yaml"]),
    S2P:                         (2, "output", "tools/plan_stage2.py", ["00-profile.yaml", S1]),
    S2S:                         (2, "output", "tools/plan_stage2.py", ["00-profile.yaml", S1]),
    "02-provenance.json":        (2, "output", "generator (hand at M-C)", [S2S, S2P]),
    S3:                          (3, "output", "tools/plan_stage3.py", [S1, S2P, S2S]),
    "script-plan.md":            (3, "view", "tools/plan_stage3.py", [S1, S2P, S2S, S3]),
    "04-decisions.json":         (4, "output", "tools/build_stage4.py", [S1, S2P, S2S, S3]),
    "04-feedback.json":          (4, "output", "tools/build_stage4.py", ["04-decisions.json"]),
    "script.json":               (2, "output", "generator (hand at M-F)", [S2P, S2S, S3]),
    "guard-report.json":         (3, "output", "tools/check_run.py",
                                  [S2P, S2S, "02-provenance.json", "script.json", "04-feedback.json", "script.md"]),
    "generation-log.json":       (2, "output", "tools/generate_script.py", [S2P, S2S]),
    "round-log.md":              (None, "operator_notes", "hand", []),
    "diff-vs-R011.md":           (None, "operator_notes", "hand + tools/compare_scripts.py", ["script.json"]),
    "expected.yaml":             (None, "test_fixture", "hand", []),
    "case.yaml":                 (4, "input", "hand", []),
}
# A .md twin is rendered by its JSON's own tool unless listed here.
TWIN_RENDERER = {"02-provenance.json": "tools/validate_provenance.py",
                 "04-decisions.json": "tools/render_artifact.py",
                 "04-feedback.json": "tools/render_feedback.py",
                 "guard-report.json": "tools/render_artifact.py",
                 "script.json": "tools/render_script.py"}
# Extra sources of a twin beyond its own JSON. script.md is the SME deliverable:
# the script plus Part 2, the feedback form.
TWIN_EXTRA = {"script.json": ["04-feedback.json"]}


def entry(name: str) -> dict | None:
    if name in REGISTRY:
        stage, role, tool, src = REGISTRY[name]
        return {"file": name, "stage": stage, "role": role, "format": name.rsplit(".", 1)[1],
                "produced_by": tool, "derived_from": src, "twin_of": None}
    json_name = name.removesuffix(".md") + ".json"
    if name.endswith(".md") and json_name in REGISTRY:
        stage = REGISTRY[json_name][0]
        tool = TWIN_RENDERER.get(json_name, REGISTRY[json_name][2])
        return {"file": name, "stage": stage, "role": "view", "format": "md",
                "produced_by": tool, "derived_from": [json_name, *TWIN_EXTRA.get(json_name, [])],
                "twin_of": json_name}
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    args = ap.parse_args()
    run = args.run.resolve()
    files = sorted(p.name for p in run.iterdir() if p.is_file() and p.name != "run.json")
    delivery = not review_wanted(run_options(run))    # feedback off: no Stage 4; script.md from script.json alone
    if delivery:
        TWIN_EXTRA.pop("script.json", None)
    arts, unreg = [], []
    for f in files:
        e = entry(f)
        if e and delivery:
            e["derived_from"] = [x for x in e["derived_from"] if not x.startswith("04-")]
        (arts.append(e) if e else unreg.append(f))
    present = set(files)
    missing = sorted({s for a in arts for s in a["derived_from"] if s not in present})
    order = {"input": 0, "output": 1, "view": 2, "status": 3, "operator_notes": 4, "test_fixture": 5}
    arts.sort(key=lambda a: (a["stage"] if a["stage"] is not None else 9, order[a["role"]], a["file"]))
    M = {"artifact": "run", "manifest_version": MANIFEST_VERSION, "generated": date.today().isoformat(),
         "run": common_rel(run), "artifacts": arts,
         "missing_sources": missing, "unregistered": unreg}
    (run / "run.json").write_text(json.dumps(M, indent=2, ensure_ascii=False) + "\n")
    print(f"{'ok' if not unreg else 'FAIL'}: {len(arts)} artifacts"
          + (f" · missing sources: {missing}" if missing else "")
          + (f" · unregistered: {unreg}" if unreg else ""))
    return 1 if unreg else 0


if __name__ == "__main__":
    sys.exit(main())
