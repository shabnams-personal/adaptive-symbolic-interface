#!/usr/bin/env python3
"""Validate a 02-provenance.json and render its .md twin.

Guarantees checked:
  P1 every cited snippet exists in the bank
  P2 every cited snippet was ELIGIBLE for that phase in 02-selection.json —
     citing a rejected or out-of-phase snippet is an error. This is what makes
     the selection step binding rather than advisory.
  P3 use_mode is one of verbatim / adapted / inspired / original
  P4 original passages cite nothing and give a reason; all others cite >= 1
     source, and adapted/inspired sources carry a note
  P5 a verbatim source's text actually appears in the passage
  P6 every deviation from the cell target names a fired rule (or `operator`, or `standard_mode` for the smoothing pass)
     and a justification
  P7 the passage's recorded text matches the script it claims to come from
  P8 dimension values are legal
  P9 a file marked `covers_whole_script` has a record for every passage

Usage:
    python3 -I tools/validate_provenance.py <path/to/02-provenance.json>
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
USE_MODES = {
    "verbatim": "snippet text used unchanged",
    "adapted": "snippet reworded for flow, timing, or tone; therapeutic move unchanged",
    "inspired": "snippet supplied the idea only; the wording is new",
    "original": "no snippet source; written fresh (reason required)",
}


def norm(s: str) -> str:
    s = s.lower().replace("…", " ").replace("...", " ")
    s = re.sub(r"[—–-]", " ", s)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", s)).strip()


def script_passages(script: Path) -> dict[str, str]:
    """passage id -> spoken text (pause markers removed), from script.json or a script.md."""
    if script.suffix == ".json":
        return {p["passage_id"]: " ".join(s.get("say_template", s["say"]) for s in p["segments"] if "say" in s)
                for p in json.loads(script.read_text())["passages"]}   # the template form: provenance holds no name
    out = {}
    for chunk in re.split(r"\n(?=### )", script.read_text().split("# Part 2")[0]):
        m = re.search(r"\| Blob \| (\S+) ·", chunk)
        if m and chunk.startswith("### "):
            head = chunk.split("\n")[0][4:]
            out[m.group(1)] = re.sub(r"\s+", " ", re.sub(r"\*?\[PAUSE for \d+ seconds\]\*?", " ", head)).strip()
    return out


def prov_bank(prov: dict) -> dict:
    """Snippets from the banks the run's Stage 2 selection drew on."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import banks as banklib
    return banklib.load(banklib.for_selection(REPO / prov["inputs"]["selection"]))["snippets"]


def validate(prov: dict) -> list[str]:
    e = []
    bank = prov_bank(prov)
    axes = yaml.safe_load((REPO / "taxonomy" / "dimensions.yaml").read_text())["axes"]
    sel = json.loads((REPO / prov["inputs"]["selection"]).read_text())
    per = json.loads((REPO / prov["inputs"]["personalization"]).read_text())
    eligible = {c["phase"]: {x["snippet_id"] for x in c["eligible"]} for c in sel["cells"]}
    rejected = {c["phase"]: {x["snippet_id"]: x["reason"] for x in c["rejected"]} for c in sel["cells"]}
    targets = {c["phase"]: c["target"] for c in sel["cells"]}
    fired = {r["rule_id"] for r in per["rules_fired"]}
    script = prov["inputs"].get("script")
    texts = script_passages(REPO / script) if script and (REPO / script).exists() else {}

    for p in prov["passages"]:
        pid, ph = p["passage_id"], p["phase"]
        for ax, v in p["dimensions"].items():                                   # P8
            if v not in axes[ax]["values"]:
                e.append(f"{pid}: {ax} value {v!r} not in taxonomy")
        srcs = p.get("sources", [])
        modes = {s["use_mode"] for s in srcs} or {p.get("use_mode")}
        for s in srcs:
            sid, um = s["snippet_id"], s["use_mode"]
            if um not in USE_MODES:                                             # P3
                e.append(f"{pid}: use_mode {um!r} not one of {', '.join(USE_MODES)}")
            if sid not in bank:                                                 # P1
                e.append(f"{pid}: cites {sid}, which is not in the bank")
                continue
            if sid not in eligible.get(ph, set()):                              # P2
                why = rejected.get(ph, {}).get(sid)
                e.append(f"{pid}: cites {sid}, which was not eligible for {ph}"
                         + (f" — it was rejected: {why}" if why else " — it is not tagged for this phase"))
            if um in ("adapted", "inspired") and not s.get("note"):             # P4
                e.append(f"{pid}: {sid} is {um} but has no note saying what changed")
            if um == "verbatim" and norm(bank[sid]["text"]) not in norm(p["text"]):  # P5
                e.append(f"{pid}: {sid} is marked verbatim but its text is not in the passage")
        if "original" in modes:                                                 # P4
            if srcs and any(s["use_mode"] != "original" for s in srcs):
                e.append(f"{pid}: mixes `original` with cited sources")
            if not p.get("original_reason"):
                e.append(f"{pid}: original content needs an `original_reason`")
        elif not srcs:
            e.append(f"{pid}: cites no sources; mark it original and give a reason")
        tgt = targets.get(ph, {})
        declared = {d["axis"] for d in p.get("deviation_from_target", [])}
        for ax, v in p["dimensions"].items():                                   # P6
            if tgt.get(ax) and v != tgt[ax] and ax not in declared:
                e.append(f"{pid}: {ax} is {v} but the cell target is {tgt[ax]}, and no deviation is declared")
        for d in p.get("deviation_from_target", []):
            if not d.get("justification"):
                e.append(f"{pid}: deviation on {d['axis']} has no justification")
            if d.get("by") not in ("operator", "standard_mode", "reconstruction") and d.get("by") not in fired:   # standard_mode: the smoothing pass; reconstruction: a stored passage
                e.append(f"{pid}: deviation on {d['axis']} cites {d.get('by')!r}, which did not fire")
        if texts:                                                               # P7
            if pid not in texts:
                e.append(f"{pid}: not found in {script}")
            elif norm(texts[pid]) != norm(p["text"]):
                e.append(f"{pid}: recorded text no longer matches {script}")
    if texts and prov.get("covers_whole_script"):                              # P9
        missing = sorted(set(texts) - {p["passage_id"] for p in prov["passages"]})
        if missing:
            e.append(f"claims to cover the whole script, but has no record for {', '.join(missing)}")
    return e


def render(prov: dict, path: Path) -> None:
    axes = yaml.safe_load((REPO / "taxonomy" / "dimensions.yaml").read_text())["axes"]
    phases = yaml.safe_load((REPO / "taxonomy" / "phases.yaml").read_text())["phases"]
    bank = prov_bank(prov)

    def lab(ax, v):
        return "-".join(w.capitalize() for w in axes[ax]["values"][v]["label"].split("-"))

    L = [f"<!-- GENERATED from {path.name} by tools/validate_provenance.py — do not edit -->", "",
         "# Stage 2 — Provenance", ""]
    if prov.get("reconstructed"):
        L += [f"> **⚠ Reconstructed after the fact.** {prov['reconstruction_note']}", ""]
    L += [f"*Scope:* {prov.get('scope', '—')}", "",
          "| Use mode | Meaning |", "|---|---|", *[f"| {k} | {v} |" for k, v in USE_MODES.items()], ""]
    for p in prov["passages"]:
        d = p["dimensions"]
        L += ["---", "", f"## `{p['passage_id']}` · {phases[p['phase']]['name']}", "",
              f"> {p['text']}", "",
              f"**Dimensions:** {lab('orientation', d['orientation'])} / "
              f"{lab('processing', d['processing'])} / {lab('representation', d['representation'])}", ""]
        for dv in p.get("deviation_from_target", []):
            L += [f"**Deviates from target** on {dv['axis']}: {lab(dv['axis'], dv['target'])} → "
                  f"{lab(dv['axis'], dv['actual'])} (`{dv['by']}`). {dv['justification']}", ""]
        if p.get("sources"):
            L += ["| Source | Use | Snippet text | What changed |", "|---|---|---|---|"]
            for s in p["sources"]:
                txt = bank.get(s["snippet_id"], {}).get("text", "?")
                L.append(f"| `{s['snippet_id']}` | **{s['use_mode']}** | {txt} | {s.get('note', '—')} |")
        else:
            L.append(f"**Original content.** {p.get('original_reason', '—')}")
        L.append("")
    path.with_suffix(".md").write_text("\n".join(L) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("provenance", type=Path)
    args = ap.parse_args()
    path = args.provenance.resolve()
    prov = json.loads(path.read_text())
    errs = validate(prov)
    render(prov, path)
    n = len(prov["passages"])
    if errs:
        print(f"FAIL — {len(errs)} problem(s) across {n} passages:")
        for x in errs:
            print(f"  x {x}")
        return 1
    srcs = sum(len(p.get("sources", [])) for p in prov["passages"])
    print(f"PASS — {n} passages, {srcs} sources; every source was eligible for its phase "
          f"(twin: {path.with_suffix('.md').name})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
