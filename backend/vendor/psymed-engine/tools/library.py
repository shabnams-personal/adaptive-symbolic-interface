#!/usr/bin/env python3
"""The script library: deep-mode scripts stored by plan signature, served by fast mode.

A library entry is a finished deep run that passed every check: its script.json (with
bridges), 02-provenance.json, the plan it was written for (02-personalization.json), and a
small entry.json. Entries are filed under the plan's SIGNATURE: a hash of what shapes the
script (template, each phase's target / allowed / preferred values, the rules fired, the
pacing, the taxonomy version). Left out on purpose: the exact phase seconds (pauses are
re-fitted), the screening (checked when served), the case id, and the bank and prompt
versions (a stored script's text is checked again whenever it is served).

Layout (`library/` is git-ignored: its scripts may quote the book; the seed-only library that ships
in the engine package is `package/library/`, tracked):
    library/index.json                       every entry: signature, template, profile, length, status
    library/<signature>/<entry-id>/          script.json, 02-provenance.json, 02-personalization.json, entry.json
    library/queue.jsonl                      plans fast mode could not serve, for library_fill.py

Usage:
    python3 -I tools/library.py add <deep-run-dir>          # store a finished deep run
    python3 -I tools/library.py approve <entry-id>          # mark an entry approved (preferred when served)
    python3 -I tools/library.py list
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import date
from pathlib import Path

import yaml

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
sys.path.insert(0, str(TOOLS))
from check_script_timing import count_spoken_words  # noqa: E402

AXES = ("orientation", "processing", "representation")


def config() -> dict:
    return yaml.safe_load((REPO / "rules" / "generation.yaml").read_text()).get("library") or {}


def root(path: Path | None = None) -> Path:
    """The library folder: an explicit path, else $PSYMED_LIBRARY (tests, deployments), else the config."""
    env = os.environ.get("PSYMED_LIBRARY")
    return Path(path) if path else Path(env) if env else REPO / config().get("path", "library")


def signature(P: dict) -> str:
    """The plan signature: everything that shapes a script except its exact seconds and screening."""
    tax = yaml.safe_load((REPO / "taxonomy" / "dimensions.yaml").read_text())["taxonomy_version"]
    cells = {ph: {"target": c["target"], "allowed": {a: sorted(c["allowed"][a]["values"]) for a in AXES},
                  "prefer": {a: sorted(c["prefer"][a]["values"]) for a in AXES}} for ph, c in sorted(P["cells"].items())}
    key = {"template": P["template_id"], "phases": [d["phase"] for d in P["durations"]], "cells": cells,
           "rules_fired": sorted(r["rule_id"] for r in P["rules_fired"]),
           "pause_factor": (P.get("pacing") or {}).get("pause_factor", 1.0), "taxonomy": tax}
    return hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:16]


def load_index(lib: Path) -> list:
    p = lib / "index.json"
    return json.loads(p.read_text()) if p.exists() else []


def require_approved(options: dict) -> bool:
    """Serve only SME-approved entries: 00-run.yaml `require_approved`, else the library config."""
    return bool(options.get("require_approved", config().get("require_approved", False)))


def servable(e: dict, strict: bool = False) -> bool:
    """An entry fast mode may serve: it passed the safety check when stored (entries stored before
    the check existed have no record and count as passed), and, if `strict`, it is approved."""
    return (e.get("safety_check") or {}).get("passed", True) and (not strict or e["review_status"] == "approved")


def add(run: Path, lib: Path | None = None, safety: dict | None = None) -> dict:
    """Store a finished deep run (status done, every check passed). `safety`: the safety check's
    result on its script ({model, effort, passed, violations}); a failed one is kept but not served."""
    lib = root(lib)
    st = json.loads((run / "run-status.json").read_text())
    if st.get("status") != "done" or not st.get("checks_passed"):
        raise SystemExit(f"{run}: not a finished run with every check passed ({st.get('status')})")
    P = json.loads((run / "02-personalization.json").read_text())
    sig = signature(P)
    eid = f"{date.today().isoformat()}-{run.name}"
    d = lib / sig / eid
    d.mkdir(parents=True, exist_ok=True)
    from first_name import nameless, remove_token  # noqa: E402
    shutil.copy(run / "02-personalization.json", d / "02-personalization.json")
    (d / "script.json").write_text(json.dumps(nameless(json.loads((run / "script.json").read_text())), indent=2,
                                              ensure_ascii=False) + "\n")          # never a name (task B)
    prov = json.loads((run / "02-provenance.json").read_text())
    for r in prov["passages"]:
        r["text"] = remove_token(r["text"])
    (d / "02-provenance.json").write_text(json.dumps(prov, indent=2, ensure_ascii=False) + "\n")
    first = not any(r.get("triggered_by_feedback") for r in P["rules_fired"])
    entry = {"entry_id": eid, "signature": sig, "template": P["template_id"], "profile": P["psychology"],
             "first_session": first, "session_s": P["session_s"], "source_run": str(run),
             "review_status": "unreviewed", "added": date.today().isoformat(),
             "made_by": st.get("mode", "deep"),           # deep (writer and critic) or standard (assembly, one smoothing pass)
             **({"safety_check": safety} if safety is not None else {})}
    (d / "entry.json").write_text(json.dumps(entry, indent=2) + "\n")
    idx = [e for e in load_index(lib) if e["entry_id"] != eid] + [entry]
    lib.mkdir(parents=True, exist_ok=True)
    (lib / "index.json").write_text(json.dumps(idx, indent=1) + "\n")
    return entry


def candidates(sig: str, lib: Path | None = None, strict: bool = False) -> list:
    """Servable entries with this signature (approved only if `strict`): approved first, then newest."""
    es = sorted((e for e in load_index(root(lib)) if e["signature"] == sig and servable(e, strict)),
                key=lambda e: e["added"], reverse=True)
    return sorted(es, key=lambda e: e["review_status"] != "approved")      # stable: newest first within each group


def refit(S: dict, P: dict, spw: float) -> tuple[dict | None, str]:
    """Re-fit a stored script's pauses to this plan's phase seconds. The text stays as written; the
    last pause of each passage is its long pause (settle), the others are short (beats)."""
    from generate_script import fit  # noqa: E402
    g = P.get("pacing") or yaml.safe_load((REPO / "rules" / "generation.yaml").read_text())["timing"]
    S = json.loads(json.dumps(S))
    for d in P["durations"]:
        ps = [p for p in S["passages"] if p["phase"] == d["phase"]]
        if not ps:
            return None, f"{d['phase']}: no passage"
        spoken = sum(round(count_spoken_words(" ".join(x["say"] for x in p["segments"] if "say" in x)) * spw) for p in ps)
        slots = [(p, i, i == max(j for j, x in enumerate(p["segments"]) if "pause_s" in x))
                 for p in ps for i, x in enumerate(p["segments"]) if "pause_s" in x]
        n_s = sum(1 for *_, last in slots if last)
        budget = d["final_s"] - spoken
        share = g["settle_share"] if len(slots) > n_s else 1.0
        items = [(*g["settle_s"], budget * share / n_s) if last else (*g["beat_s"], budget * (1 - share) / max(len(slots) - n_s, 1))
                 for *_, last in slots]
        sec = fit(items, budget)
        if sec is None:
            return None, (f"{d['phase']}: {d['final_s']} s cannot be reached by re-fitting pauses "
                          f"({round(spoken + sum(i[0] for i in items))}–{round(spoken + sum(i[1] for i in items))} s possible)")
        for (p, i, _), v in zip(slots, sec):
            p["segments"][i]["pause_s"] = v
    S["target_s"] = P["session_s"]
    return S, "ok"


def relabel(S: dict, prov: dict, display: str, label: str | None, run: Path) -> tuple[dict, dict]:
    """Give a served script this case's id and label; passage ids follow."""
    S = json.loads(json.dumps(S))
    prov = json.loads(json.dumps(prov))
    ids = {}
    for n, p in enumerate(sorted(S["passages"], key=lambda p: p["order"]), 1):
        ids[p["passage_id"]] = p["passage_id"] = f"{display}_B{n:03d}"
    for r in prov["passages"]:
        r["passage_id"] = ids.get(r["passage_id"], r["passage_id"])
    S["case"] = {**S["case"], "case_id": run.name, "display_id": display, "label": label}
    from common import rel  # noqa: E402
    for k in ("personalization", "selection"):
        S["inputs"][k] = rel(run / f"02-{k}.json")
        prov["inputs"][k] = rel(run / f"02-{k}.json")
    prov["inputs"]["script"] = rel(run / "script.json")
    return S, prov


def queue(item: dict, lib: Path | None = None):
    lib = root(lib)
    lib.mkdir(parents=True, exist_ok=True)
    with (lib / "queue.jsonl").open("a") as fh:
        fh.write(json.dumps({"queued": date.today().isoformat(), **item}, default=str) + "\n")   # YAML dates


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a1 = sub.add_parser("add"); a1.add_argument("run", type=Path)  # noqa: E702
    a2 = sub.add_parser("approve"); a2.add_argument("entry_id")  # noqa: E702
    sub.add_parser("list")
    for s in sub.choices.values():
        s.add_argument("--library", type=Path)
    a = ap.parse_args()
    lib = root(a.library)
    if a.cmd == "add":
        e = add(a.run.resolve(), lib)
        print(f"ok: {e['entry_id']} · signature {e['signature']} · {'first session' if e['first_session'] else 'after feedback'}")
    elif a.cmd == "approve":
        idx = load_index(lib)
        hit = [e for e in idx if e["entry_id"] == a.entry_id]
        if not hit:
            raise SystemExit(f"no entry {a.entry_id}")
        hit[0]["review_status"] = "approved"
        (lib / "index.json").write_text(json.dumps(idx, indent=1) + "\n")
        (lib / hit[0]["signature"] / a.entry_id / "entry.json").write_text(json.dumps(hit[0], indent=2) + "\n")
        print(f"ok: {a.entry_id} approved")
    else:
        for e in load_index(lib):
            print(f"{e['entry_id']}  {e['signature']}  {e['template']}  "
                  f"{'/'.join(e['profile'][k] for k in ('absorption', 'anxiety', 'autonomy'))}  "
                  f"{e['session_s'] // 60} min  {'first' if e['first_session'] else 'feedback'}  {e['review_status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
