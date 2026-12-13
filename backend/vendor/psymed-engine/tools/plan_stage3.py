#!/usr/bin/env python3
"""Stage 3 — bind adaptation & safety rules to one session; render the plan.

Reads a run directory holding Stage 1 and Stage 2 outputs and writes:
  03-adaptation-rules.json (+ .md)  every rule in rules/adaptation.yaml, bound
                                    to THIS session: applicability, when its
                                    phase runs, what content it could fall back
                                    on and whether that content is vetted,
                                    timing impact, and any collision with the
                                    patient's personalization constraints
  script-plan.md                    the backbone shown to the SME: phases,
                                    timings, dimensions, rules, coverage, and
                                    what each adaptation/safety rule would do

Nothing executes: there is no runtime. Every rule stays `executable: false`.
Stage 3's quality-review and compatibility roles are declared not_implemented.

Usage:
    python3 -I tools/plan_stage3.py <run-dir>
"""
from __future__ import annotations

import argparse
import sys
import json
import re
from datetime import date
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import rel as common_rel  # noqa: E402

BINDER_VERSION = "v2"   # v2 (2026-11-30): bridges for the engagement spectrum
AXES = ("orientation", "processing", "representation")

DEFERRED = [
    {"id": "runtime_execution", "status": "not_implemented",
     "what": "Detecting signals and executing rules during a live session. No runtime exists."},
    {"id": "safe_reentry_selection", "status": "not_implemented",
     "what": "Choosing WHERE to resume after a return_to_phase. The rule says 'resume at a safe re-entry' but no rule defines one."},
    {"id": "duration_compensation", "status": "not_implemented",
     "what": "Shortening later phases to absorb time an adaptation adds. A static script cannot do this; only a runtime could."},
    {"id": "quality_review", "status": "not_implemented",
     "what": "Stage 3's later role: reviewing the generated script for flow and adherence to plan."},
    {"id": "compatibility_check", "status": "not_implemented",
     "what": "Stage 3's later role: checking the script against the full patient history."},
]


def ly(p: Path):
    return yaml.safe_load(p.read_text())


def mmss(s: int) -> str:
    return f"{s // 60:02d}:{s % 60:02d}"


def bind(rule, ctx) -> dict:
    tpl_phases, cells, windows = ctx["phases"], ctx["cells"], ctx["windows"]
    eligible, bank = ctx["eligible"], ctx["bank"]
    trig, act = rule["trigger"], rule["action"]
    b = {"rule_id": rule["id"], "kind": rule["kind"], "from_prose": rule["from_prose"],
         "trigger": trig, "action": act, "probe": rule.get("probe"),
         "executable": rule.get("executable", False), "findings": []}

    during = tpl_phases if trig.get("during") == "any" else trig.get("during", [])
    targets = [act[k] for k in ("phase", "go_to") if act.get(k)]
    missing = [p for p in list(during) + targets if p not in tpl_phases]
    if missing:
        b["applicable"] = False
        b["findings"].append(f"Not applicable: phase(s) {', '.join(missing)} are not in this template.")
        return b
    b["applicable"] = True
    b["active_during"] = [{"phase": p, "from": mmss(windows[p][0]), "to": mmss(windows[p][1])}
                          for p in during]

    def content_for(phase):
        ids = eligible.get(phase, [])
        vetted = [i for i in ids if bank[i].get("vetting") == "vetted"]
        return {"phase": phase, "eligible_snippets": ids, "vetted": len(vetted)}

    t = act["type"]
    if t == "return_to_phase":
        b["fallback_content"] = content_for(act["phase"])
        lo, hi = act["duration_s"]
        total = ctx["session_s"]
        b["timing_impact"] = {"adds_s": [lo, hi], "session_becomes_s": [total + lo, total + hi],
                              "procedure_window_s": ctx["procedure_s"]}
        buffer = ctx["procedure_s"] - total
        if hi > 0:
            used = f"{round(100 * lo / buffer)}-{round(100 * hi / buffer)}%" if buffer > 0 else "all"
            over = total + hi - ctx["procedure_s"]
            b["findings"].append(
                f"Adds {lo}-{hi} s with nothing shortened to compensate, using {used} of the {buffer} s "
                f"buffer between the audio ({total} s) and the procedure ({ctx['procedure_s']} s)."
                + (f" At the upper bound it overruns the procedure by {over} s." if over > 0 else
                   " At the upper bound no buffer is left." if over == 0 else "")
                + " Static scripts cannot absorb this (deferred: duration_compensation).")
        if act.get("then") == "resume_at_safe_reentry":
            b["findings"].append("'Resume at a safe re-entry' is not defined anywhere (deferred: safe_reentry_selection).")
    elif t == "skip_to_phase":
        to = tpl_phases.index(act["phase"])
        b["fallback_content"] = content_for(act["phase"])
        b["drops_phases_before"] = act["phase"]
        b["findings"].append("Drops whichever phases remain before "
                             f"{ctx['names'][act['phase']]}, from wherever the session is when it fires — "
                             f"up to {', '.join(ctx['names'][p] for p in tpl_phases[:to])}.")
    elif t == "terminate":
        b["fallback_content"] = content_for(act["go_to"])
    elif t == "switch_dimensions":
        want = {ax: act[ax] for ax in AXES if ax in act}
        matches = [s["id"] for s in bank.values()
                   if all(s["tags"].get(ax) == v for ax, v in want.items())]
        vetted = [i for i in matches if bank[i].get("vetting") == "vetted"]
        b["fallback_content"] = {"dimensions": want, "matching_snippets": matches, "vetted": len(vetted)}
        if not matches:
            b["findings"].append("No snippet in the bank matches the override's dimensions — there is "
                                 "no prepared content to switch to.")

        collisions, already = [], True
        for ph in tpl_phases:
            c = cells[ph]
            for ax, v in want.items():
                if v not in c["allowed"][ax]["values"]:
                    collisions.append({"phase": ph, "axis": ax, "override_value": v,
                                       "patient_allows": c["allowed"][ax]["values"],
                                       "constraint_by": c["allowed"][ax]["by"]})
                if c["target"][ax] != v:
                    already = False
        if collisions:
            rules_hit = sorted({r for x in collisions for r in x["constraint_by"]})
            b["collisions"] = collisions
            if rule["kind"] == "safety_override":
                b["findings"].append(
                    f"Collides with this patient's personalization ({', '.join(rules_hit)}) in "
                    f"{len({x['phase'] for x in collisions})} phase(s). As a safety override it would "
                    f"take precedence — the patient would hear the style their profile otherwise excludes.")
            else:
                b["findings"].append(f"Collides with {', '.join(rules_hit)}; a non-safety rule cannot "
                                     f"override personalization, so it could not apply as written.")
        b["already_in_effect"] = already
        if already:
            b["findings"].append("Already in effect: every phase of this session already targets these "
                                 "dimensions, so the override would change nothing.")
        if act.get("hold_until") == "signals_normalize":
            b["findings"].append("'Hold until stable' needs a live signal to end it (deferred: runtime_execution).")

    fc = b.get("fallback_content", {})
    n = len(fc.get("eligible_snippets", fc.get("matching_snippets", [])))
    if n and fc.get("vetted", 0) == 0:
        b["findings"].append(f"None of the {n} available fallback snippet(s) is SME-vetted — all are provisional.")
    if not rule.get("probe"):
        b["findings"].append("No SME probe exercises this rule; it is untested.")
    return b


def probe_ids() -> dict[str, str]:
    text = (REPO / "process" / "rubric" / "adaptation-probes.md").read_text()
    return {m.group(1): re.sub(r"\*\*", "", m.group(2)).strip()
            for m in re.finditer(r"^\| (P\d+) \| ([^|]+)\|", text, re.M)}


def resolve_bridges(adapt: dict, bound: list, P: dict) -> list[dict]:
    """The bridges this session needs: one per bridge named by an applicable rule, with its
    dimensions resolved for the profile and a word budget from the case's speech share."""
    psy, sb, used = P["psychology"], P["speech_budget"], {}
    named = {r["id"]: r.get("bridge") for r in adapt["rules"]}
    for b in bound:
        if b.get("applicable") and named.get(b["rule_id"]):
            used.setdefault(named[b["rule_id"]], []).append(b["rule_id"])
    out = []
    for bid, rules in used.items():
        d = adapt["bridges"][bid]
        dims = d.get("dimensions") or next(v[psy[ax]] for ax, v in d["by_profile"].items())
        mid = sum(d["seconds"]) / 2
        out.append({"bridge_id": bid, "for": d["for"], "aim": d["aim"], "used_by": rules, "dimensions": dims,
                    "seconds": d["seconds"], "target_s": round(mid),
                    "word_budget": round(mid * sb["speech_fraction"] / sb["seconds_per_word"])})
    return out


def render_rules_md(R: dict, names: dict) -> str:
    L = ["<!-- GENERATED from 03-adaptation-rules.json by tools/plan_stage3.py — do not edit -->", "",
         "# Stage 3 — Adaptation & Safety Rules", "",
         "> **Nothing here executes.** There is no runtime and no live signal. This shows what each "
         "rule *would* do in this session, so it can be reviewed now.", ""]
    for kind, title in (("safety_override", "Safety overrides"), ("adaptation", "Adaptations")):
        L += [f"## {title}", ""]
        for b in [x for x in R["rules"] if x["kind"] == kind]:
            L += [f"### `{b['rule_id']}`", "", f"*{b['from_prose']}*", ""]
            if b.get("active_during"):
                win = ", ".join(f"{names[w['phase']]} ({w['from']}–{w['to']})" for w in b["active_during"])
                L += [f"**Watches during:** {win}", ""]
            fc = b.get("fallback_content")
            if fc:
                ids = fc.get("eligible_snippets", fc.get("matching_snippets", []))
                L += [f"**Content it could use:** {len(ids)} snippet(s), {fc['vetted']} vetted"
                      + (f" — {', '.join(f'`{i}`' for i in ids)}" if ids else ""), ""]
            L += [f"**Probe:** {b['probe'] or 'none'}", ""]
            for f in b["findings"]:
                L.append(f"- ⚠ {f}")
            L.append("")
    if R.get("bridges"):
        L += ["## Bridges", "", "Short passages written with the script, played when a rule fires (nothing "
              "switches automatically).", "", "| Bridge | For | Used by | Dimensions | Length |", "|---|---|---|---|---|",
              *[f"| {b['bridge_id']} | {b['for']} | {', '.join(f'`{r}`' for r in b['used_by'])} | "
                f"{' / '.join(b['dimensions'].values())} | {b['seconds'][0]}–{b['seconds'][1]} s |" for b in R["bridges"]], ""]
    cov = R["probe_coverage"]
    L += ["## Coverage against SME probes", "",
          "| Probe | Scenario | Rule |", "|---|---|---|",
          *[f"| {p} | {d} | {', '.join(f'`{r}`' for r in cov['by_probe'].get(p, [])) or '**none**'} |"
            for p, d in cov["probes"].items()], "",
          f"*Rules no probe tests:* {', '.join(f'`{r}`' for r in cov['rules_without_probe']) or 'none'}", "",
          "## Not implemented", "", "| Item | What is missing |", "|---|---|",
          *[f"| {d['id']} | {d['what']} |" for d in R["deferred"]]]
    return "\n".join(L) + "\n"


def lab(axes_def, ax, v):
    return "-".join(w.capitalize() for w in axes_def[ax]["values"][v]["label"].split("-"))


DIM_WORD = {"orientation": "", "processing": "", "representation": ""}


def plain_situation(b, names, signals) -> str:
    sig = signals[b["trigger"]["signal"]]["meaning"]
    during = b["trigger"]["during"]
    where = "" if during == "any" else " during " + ", ".join(names[p] for p in during)
    return f"{sig}{where}"


def plain_response(b, names, axes_def) -> str:
    a = b["action"]; t = a["type"]
    if t == "return_to_phase":
        lo, hi = a["duration_s"]
        return (f"Go back to {names[a['phase']]} for {lo // 60}–{hi // 60} min, then resume where it is "
                f"safe to")
    if t == "adjust_delivery":
        ch = a["changes"]
        bits = {"sensory_specificity": "more concrete sensory detail", "pacing": "slower pacing"}
        return "Keep going, with " + " and ".join(bits.get(k, f"{k} {v}") for k, v in ch.items())
    if t == "skip_to_phase":
        return f"Skip straight to {names[a['phase']]} from wherever the session is"
    if t == "terminate":
        return f"Stop the current phase and go to {names[a['go_to']]}"
    if t == "switch_dimensions":
        want = [lab(axes_def, ax, a[ax]) for ax in AXES if ax in a]
        return "Switch at once to " + " / ".join(want) + " language, and hold until the patient settles"
    return t


def plain_notes(b, names) -> str:
    n = []
    ti = b.get("timing_impact")
    if ti:
        lo, hi = ti["adds_s"]
        buffer = ti["procedure_window_s"] - (ti["session_becomes_s"][0] - lo)
        share = f"{round(100 * lo / buffer)}–{round(100 * hi / buffer)}%" if buffer > 0 else "all"
        n.append(f"adds {lo // 60}–{hi // 60} min and nothing else is shortened, so it uses {share} of the "
                 f"{buffer // 60}-min buffer before the procedure ends")
    if b["action"].get("then") == "resume_at_safe_reentry":
        n.append("where to resume is not yet defined")
    if b.get("collisions"):
        n.append("**overrides this patient's profile** — they would hear the direct style their profile otherwise avoids")
    if b.get("already_in_effect"):
        n.append("already the case for this patient — would change nothing")
    if not b.get("probe"):
        n.append("not yet tested in an SME scenario")
    s = "; ".join(n)
    if not s:
        return "—"
    i = next((k for k, ch in enumerate(s) if ch.isalpha()), 0)   # skip leading markdown
    return s[:i] + s[i].upper() + s[i + 1:]   # not .capitalize(): it lowercases "SME"


def render_script_plan(sel, P, S, R, phases, axes_def, rules_def, signals) -> str:
    psy = P["psychology"]
    names = {c: phases[c]["name"] for c in P["cells"]}
    cov_icon = {"full": "full", "partial": "partial", "gap": "**gap**"}
    covs = {c["phase"]: c for c in S["cells"]}
    prose = {r["id"]: r["effect"] for r in rules_def["rules"]}
    structural = [r for r in P["rules_fired"]
                  if any(e["type"] != "generation_note" for e in r["effects"])]
    n_checks = next(c["checks_passed"] for c in sel["candidates_considered"]
                    if c["template_id"] == sel["selected_template"])
    L = ["<!-- GENERATED from 01-template-selection, 02-personalization, 02-selection and "
         "03-adaptation-rules by tools/plan_stage3.py — do not edit -->", "",
         "# Script Plan", "",
         "> The backbone of the script, before any wording is written: what each part of the "
         "session is for, how long it runs, and why. Review this first — a problem here is "
         "cheaper to fix than a problem in the text.", "",
         "| | |", "|---|---|",
         f"| **Template** | `{P['template_id']}` — the only template whose conditions all match this "
         f"context ({n_checks} checks) |",
         f"| **Patient profile** | Absorption **{psy['absorption']}** · Anxiety **{psy['anxiety']}** · "
         f"Autonomy need **{psy['autonomy']}** · Dissociation risk **{psy['dissociation']}** |",
         f"| **Length** | {P['session_s'] // 60} min {P['session_s'] % 60:02d} s of audio |",
         f"| **Prior sessions** | {P['prior_sessions']['note']} |", "",
         "## What this patient's profile changed", "",
         *[f"- {prose[r['rule_id']]}" for r in structural], ""]
    if P["generation_notes"]:
        L += ["**Wording guidance:** " + " ".join(n["text"] for n in P["generation_notes"]), ""]
    L += ["## Phase by phase", "",
          "| # | Phase | Time | Length | Orientation | Processing Style | Representation | Bank coverage |",
          "|---|---|---|---|---|---|---|---|"]
    t0 = 0
    for i, d in enumerate(P["durations"], 1):
        c = P["cells"][d["phase"]]["target"]
        L.append(f"| {i} | {names[d['phase']]} | {mmss(t0)}–{mmss(t0 + d['final_s'])} | "
                 f"{d['final_s']} s ({d['final_pct']}%) | {lab(axes_def, 'orientation', c['orientation'])} | "
                 f"{lab(axes_def, 'processing', c['processing'])} | "
                 f"{lab(axes_def, 'representation', c['representation'])} | {cov_icon[covs[d['phase']]['coverage']]} |")
        t0 += d["final_s"]
    changed = [(ph, ch) for ph, cc in P["cells"].items() for ch in cc["target_changes"]]
    if changed:
        L += ["", "**Where this plan departs from the template's defaults:**", ""]
        L += [f"- {names[ph]}: {ch['axis']} {lab(axes_def, ch['axis'], ch['from'])} → "
              f"{lab(axes_def, ch['axis'], ch['to'])}" for ph, ch in changed]
    gaps = [c for c in S["cells"] if c["coverage"] != "full"]
    if gaps:
        L += ["", "**Where the snippet bank falls short** — no stored snippet matches all three "
                  "dimensions, so expect adapted or newly written content: "
              + ", ".join(names[c["phase"]] for c in gaps) + "."]
    L += ["", "## If something happens during the session", "",
          "*Planned responses. None run automatically yet — there is no live monitoring.*", "",
          "| If… | Then… | Notes |", "|---|---|---|"]
    for kind in ("safety_override", "adaptation"):
        for b in [x for x in R["rules"] if x["kind"] == kind and x.get("applicable")]:
            tag = "**Safety.** " if kind == "safety_override" else ""
            L.append(f"| {tag}{plain_situation(b, names, signals)} | {plain_response(b, names, axes_def)} | "
                     f"{plain_notes(b, names)} |")
    unvetted = all(b.get("fallback_content", {}).get("vetted", 0) == 0 for b in R["rules"]
                   if b.get("fallback_content"))
    if unvetted:
        L += ["", "**None of the content these responses would fall back on has been SME-vetted yet.**"]
    unmatched = [d for p, d in R["probe_coverage"]["probes"].items()
                 if not R["probe_coverage"]["by_probe"].get(p)]
    if unmatched:
        L += ["", "**Situations with no planned response yet:** " + "; ".join(unmatched) + "."]
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    args = ap.parse_args()
    run = args.run.resolve()
    need = ["01-template-selection.json", "02-personalization.json", "02-selection.json"]
    miss = [n for n in need if not (run / n).exists()]
    if miss:
        print("invalid input: missing " + ", ".join(miss) + " (run Stages 1 and 2 first)")
        return 1

    sel = json.loads((run / need[0]).read_text())
    P = json.loads((run / need[1]).read_text())
    S = json.loads((run / need[2]).read_text())
    phases = ly(REPO / "taxonomy" / "phases.yaml")["phases"]
    axes_def = ly(REPO / "taxonomy" / "dimensions.yaml")["axes"]
    rules_def = ly(REPO / "rules" / "personalization.yaml")
    adapt = ly(REPO / "rules" / "adaptation.yaml")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import banks as banklib  # noqa: E402
    bank = banklib.load(banklib.for_selection(run / need[2]))["snippets"]
    from common import procedure_facts  # noqa: E402
    proc = procedure_facts(sel["context"])           # clinic spec minutes where given, else the procedure file

    order = [d["phase"] for d in P["durations"]]
    windows, t = {}, 0
    for d in P["durations"]:
        windows[d["phase"]] = (t, t + d["final_s"]); t += d["final_s"]
    ctx = {"phases": order, "cells": P["cells"], "windows": windows,
           "names": {c: phases[c]["name"] for c in order},
           "eligible": {c["phase"]: [e["snippet_id"] for e in c["eligible"]] for c in S["cells"]},
           "bank": bank, "session_s": P["session_s"], "procedure_s": int(proc["duration_min"] * 60)}

    live = [r["id"] for r in adapt["rules"] if r.get("executable")]
    if live:   # refuse rather than silently overwrite: there is no runtime to execute anything
        print("invalid input: rules/adaptation.yaml marks rule(s) executable, but no runtime exists: "
              + ", ".join(live))
        return 1
    bound = [bind(r, ctx) for r in adapt["rules"]]
    probes = probe_ids()
    by_probe: dict[str, list] = {}
    for r in adapt["rules"]:
        if r.get("probe"):
            by_probe.setdefault(r["probe"], []).append(r["id"])
    R = {"artifact": "03-adaptation-rules", "stage": 3, "binder_version": BINDER_VERSION,
         "generated": date.today().isoformat(),
         "inputs": {"rules": "rules/adaptation.yaml", "run": common_rel(run)},
         "executes": False, "rules": bound, "bridges": resolve_bridges(adapt, bound, P),
         "probe_coverage": {"probes": probes, "by_probe": by_probe,
                            "probes_without_rule": [p for p in probes if p not in by_probe],
                            "rules_without_probe": [r["id"] for r in adapt["rules"] if not r.get("probe")]},
         "deferred": DEFERRED}

    (run / "03-adaptation-rules.json").write_text(json.dumps(R, indent=2, ensure_ascii=False) + "\n")
    (run / "03-adaptation-rules.md").write_text(render_rules_md(R, ctx["names"]))
    (run / "script-plan.md").write_text(render_script_plan(sel, P, S, R, phases, axes_def, rules_def,
                                                          adapt["signals"]))

    nf = sum(len(b["findings"]) for b in bound)
    print(f"ok: {len(bound)} rules bound ({sum(b.get('applicable', False) for b in bound)} applicable) · "
          f"{nf} findings · probes without a rule: {R['probe_coverage']['probes_without_rule']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
