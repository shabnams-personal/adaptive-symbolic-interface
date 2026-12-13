#!/usr/bin/env python3
"""Stage 2 (deterministic half) — personalization and snippet selection.

Reads a run directory holding 00-profile.yaml and a Stage 1
01-template-selection.json, and writes:
  02-personalization.json (+ .md)  rules fired/not fired, duration resolution
                                   per phase with every factor, and the cell
                                   requirements each phase must meet
  02-selection.json       (+ .md)  per phase: eligible snippets, rejected
                                   snippets with the filter and rule that
                                   rejected them, and coverage

The generative half — writing passages — consumes these and records what it
used in 02-provenance.json (validated by tools/validate_provenance.py).

Uses the patient profile; never re-decides the template (that is Stage 1).

Exit codes: 0 ok · 1 invalid input · 2 contradiction (empty constraint set).

Usage:
    python3 -I tools/plan_stage2.py <run-dir>
"""
from __future__ import annotations

import argparse
import sys
import json
import math
from datetime import date
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import active_constraints, lexeme_hits  # noqa: E402
PLANNER_VERSION = "v2"   # v2 (2026-11-30): template first (on-feedback rules), pacing, screening
AXES_KEYS = ("orientation", "processing", "representation")


def ly(p: Path):
    return yaml.safe_load(p.read_text())


def rel(p: Path) -> str:
    return str(p.relative_to(REPO)) if p.is_relative_to(REPO) else str(p)


# ----------------------------------------------------------------- inputs
def load_inputs(run: Path):
    errors = []
    sel_p = run / "01-template-selection.json"
    prof_p = run / "00-profile.yaml"
    for p in (sel_p, prof_p):
        if not p.exists():
            errors.append(f"missing {p.name}")
    if errors:
        return None, errors
    sel = json.loads(sel_p.read_text())
    if sel.get("outcome") != "selected":
        return None, [f"Stage 1 did not select a template (outcome: {sel.get('outcome')}); "
                      f"Stage 2 cannot run on a halted selection"]
    cand = next(c for c in sel["candidates_considered"] if c["template_id"] == sel["selected_template"])
    tpl_p = REPO / cand["path"]
    profile = ly(prof_p)

    rules = ly(REPO / "rules" / "personalization.yaml")
    bands = {ax: d["bands"] for ax, d in rules["axes"].items()}
    bands["dissociation"] = ["low", "high"]
    psy = profile.get("psychology", {})
    for ax in rules["axes"]:
        if ax not in psy:
            errors.append(f"profile.psychology.{ax} is required")
    for k, v in psy.items():
        if k not in bands:
            errors.append(f"profile.psychology.{k}: unknown axis (known: {', '.join(bands)})")
        elif v not in bands[k]:
            errors.append(f"profile.psychology.{k}: {v!r} not in {bands[k]}")
    psy.setdefault("dissociation", "low")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from common import screening_errors  # noqa: E402
    errors += screening_errors(profile)
    known = rules.get("feedback_signals") or {}
    signals = []
    for i, ps in enumerate(profile.get("prior_sessions") or [], 1):
        for sig in (ps or {}).get("feedback") or []:
            if sig not in known:
                errors.append(f"profile.prior_sessions[{i}].feedback: {sig!r} unknown (known: {', '.join(known)})")
            elif sig not in signals:
                signals.append(sig)
    return {"run": run, "sel": sel, "sel_path": sel_p, "tpl": ly(tpl_p), "tpl_path": tpl_p,
            "profile": profile, "profile_path": prof_p, "psy": psy, "rules": rules, "signals": signals,
            "ctx": sel["context"]}, errors


# ----------------------------------------------------------------- rules
def evaluate_rules(rules: dict, psy: dict, signals=()):
    """A rule fires when its `when` matches the profile and it applies now: pre_session rules
    always, on_feedback rules once their signal is in a prior session (the template comes first)."""
    fired, not_fired = [], []
    for r in rules["rules"]:
        mismatch = [f"{k} is {psy.get(k)} (rule needs {v})" for k, v in r["when"].items()
                    if psy.get(k) != v]
        ap = r.get("applies", "pre_session")
        sig = ap.get("on_feedback") if isinstance(ap, dict) else None
        held = (f"held until feedback: {sig} ({rules['feedback_signals'][sig]})"
                if sig and not mismatch and sig not in signals else None)
        rec = {"rule_id": r["id"], "when": r["when"], "applies": f"on_feedback: {sig}" if sig else ap,
               "effect": r["effect"], "effects": r.get("effects") or []}
        if mismatch or held:
            not_fired.append({**rec, "reason_not_fired": "; ".join(mismatch) or held})
        else:
            fired.append({**rec, **({"triggered_by_feedback": sig} if sig else {})})
    return fired, not_fired


def resolve_pacing(fired: list, timing: dict, gen_timing: dict) -> dict:
    """The session's pacing: pause_factor from every fired pacing effect (multiplied) scales the
    pause share and the pause ranges; the speech share stays within delivery-timing's range and
    no pause exceeds its ceiling."""
    f, by = 1.0, []
    for r in fired:
        for e in r["effects"]:
            if e["type"] == "pacing":
                f *= e["pause_factor"]
                by.append(r["rule_id"])
    base = timing["speech_fraction"]["default"]
    lo, hi = timing["speech_fraction"]["acceptable_range"]
    sf = min(max(1 - (1 - base) * f, lo), hi)
    cap = timing["pause_limits"]["max_single_pause_seconds"]
    scale = lambda r: [round(min(r[0] * f, cap), 1), round(min(r[1] * f, cap), 1)]  # noqa: E731
    return {"pause_factor": round(f, 3), "by": by, "speech_fraction": round(sf, 3),
            "speech_fraction_default": base, "beat_s": scale(gen_timing["beat_s"]),
            "settle_s": scale(gen_timing["settle_s"]), "settle_share": gen_timing["settle_share"]}


def build_cells(tpl: dict, fired: list, axes_def: dict):
    codes = [p["code"] for p in tpl["phases"]]
    order = {ax: list(axes_def[ax]["values"]) for ax in AXES_KEYS}
    cells = {}
    for p in tpl["phases"]:
        cells[p["code"]] = {
            "target": dict(p["dimensions"]), "template_target": dict(p["dimensions"]),
            "allowed": {ax: {"values": list(order[ax]), "by": []} for ax in AXES_KEYS},
            "prefer": {ax: {"values": [], "by": []} for ax in AXES_KEYS},
            "target_changes": [], "factors": [], "notes": []}
    gen_notes, errors = [], []

    def phases_of(e):
        return codes if e.get("phases") == "all" else e["phases"]

    for r in fired:
        for e in r["effects"]:
            t = e["type"]
            if t == "pacing":                                  # session-wide: resolve_pacing
                continue
            if t == "generation_note":
                gen_notes.append({"rule_id": r["rule_id"], "text": e["text"]})
                continue
            for ph in phases_of(e):
                if ph not in cells:
                    continue
                c = cells[ph]
                if t == "duration_multiply":
                    c["factors"].append({"rule_id": r["rule_id"], "factor": e["factor"]})
                elif t == "constrain":
                    a = c["allowed"][e["axis"]]
                    keep = (set(e["allowed"]) if "allowed" in e
                            else set(a["values"]) - set(e["exclude"]))
                    a["values"] = [v for v in a["values"] if v in keep]
                    a["by"].append(r["rule_id"])
                    if not a["values"]:
                        errors.append(f"{ph}: constraints on {e['axis']} leave no legal value "
                                      f"(rules: {', '.join(a['by'])})")
                elif t == "set_target":
                    old = c["target"][e["axis"]]
                    if old != e["value"]:
                        c["target"][e["axis"]] = e["value"]
                        c["target_changes"].append({"axis": e["axis"], "from": old,
                                                    "to": e["value"], "by": [r["rule_id"]]})
                elif t == "prefer":
                    pr = c["prefer"][e["axis"]]
                    pr["values"] = sorted(set(pr["values"]) | set(e["values"]))
                    pr["by"].append(r["rule_id"])

    # A target outside its allowed set moves to the nearest allowed value along
    # the axis's spectrum (the value order in taxonomy/dimensions.yaml).
    for ph, c in cells.items():
        for ax in AXES_KEYS:
            allowed = c["allowed"][ax]["values"]
            tgt = c["target"][ax]
            if allowed and tgt not in allowed:
                i = order[ax].index(tgt)
                new = min(allowed, key=lambda v: abs(order[ax].index(v) - i))
                c["target"][ax] = new
                c["target_changes"].append({
                    "axis": ax, "from": tgt, "to": new, "by": c["allowed"][ax]["by"],
                    "why": f"{tgt} is excluded; moved to the nearest allowed value on the "
                           f"{ax} spectrum"})
    return cells, gen_notes, errors


# ----------------------------------------------------------------- durations
def resolve_durations(tpl: dict, cells: dict, session_s: int):
    """Water-fill: apply factors, normalize to the session, clamp to flex, repeat."""
    ph = [p["code"] for p in tpl["phases"]]
    pct = {p["code"]: p["duration_pct"] for p in tpl["phases"]}
    flex = {p["code"]: p["flex_pct"] for p in tpl["phases"]}
    base = {c: pct[c] / 100 * session_s for c in ph}
    mult = {c: math.prod(f["factor"] for f in cells[c]["factors"]) for c in ph}
    req = {c: base[c] * mult[c] for c in ph}
    lo = {c: flex[c][0] / 100 * session_s for c in ph}
    hi = {c: flex[c][1] / 100 * session_s for c in ph}

    fixed: dict[str, float] = {}
    for _ in range(len(ph) + 1):
        free = [c for c in ph if c not in fixed]
        budget = session_s - sum(fixed.values())
        scale = budget / sum(req[c] for c in free) if free else 0
        trial = {c: req[c] * scale for c in free}
        newly = {c: (lo[c] if v < lo[c] else hi[c]) for c, v in trial.items()
                 if v < lo[c] or v > hi[c]}
        if not newly:
            final = {**fixed, **trial}
            break
        fixed.update(newly)
    else:
        final = {**fixed}

    # Integer seconds that sum exactly to the session (largest remainder).
    floor = {c: math.floor(final[c]) for c in ph}
    short = session_s - sum(floor.values())
    for c in sorted(ph, key=lambda c: final[c] - floor[c], reverse=True)[:short]:
        floor[c] += 1

    rows = []
    for c in ph:
        rows.append({
            "phase": c, "template_pct": pct[c], "flex_pct": flex[c],
            "base_s": round(base[c], 1), "factors": cells[c]["factors"],
            "combined_factor": round(mult[c], 3), "requested_s": round(req[c], 1),
            "final_s": floor[c], "final_pct": round(100 * floor[c] / session_s, 1),
            "clamped": ("min" if c in fixed and fixed[c] == lo[c] else
                        "max" if c in fixed and fixed[c] == hi[c] else None)})
    return rows


# ----------------------------------------------------------------- selection
def select_snippets(cells: dict, psy: dict, bank: dict, budgets: dict, screen: list = ()):
    out = []
    for ph, c in cells.items():
        eligible, rejected, out_of_phase = [], [], 0
        for s in bank["snippets"]:
            tags = s["tags"]
            if ph not in tags.get("phase_affinity", []):            # F1
                out_of_phase += 1
                continue
            reason = None
            for k, v in (s.get("requires") or {}).items():           # F2
                if psy.get(k) != v:
                    reason = ("F2", f"gated: requires {k} {v}; patient {k} is {psy.get(k)}",
                              ["snippet.requires"])
                    break
            if not reason:                                            # F3
                for ax in AXES_KEYS:
                    if tags.get(ax) and tags[ax] not in c["allowed"][ax]["values"]:
                        reason = ("F3", f"{ax} {tags[ax]} not allowed here "
                                        f"(allowed: {', '.join(c['allowed'][ax]['values'])})",
                                  c["allowed"][ax]["by"])
                        break
            if not reason and s.get("vetting") == "rejected":         # F4
                reason = ("F4", "snippet is vetted as rejected", ["snippet.vetting"])
            if not reason:                                            # F5
                for c5 in screen:
                    hit = lexeme_hits(s["text"], c5)
                    if hit:
                        reason = ("F5", f"screening: contains {', '.join(repr(h) for h in hit)}", [c5["id"]])
                        break
            if reason:
                rejected.append({"snippet_id": s["id"], "filter": reason[0], "reason": reason[1],
                                 "by": reason[2], "technique": tags.get("technique")})
                continue
            tmatch = [ax for ax in AXES_KEYS if tags.get(ax) == c["target"][ax]]
            pmatch = [ax for ax in AXES_KEYS
                      if c["prefer"][ax]["values"] and tags.get(ax) in c["prefer"][ax]["values"]]
            pwant = [ax for ax in AXES_KEYS if c["prefer"][ax]["values"]]
            eligible.append({"snippet_id": s["id"], "technique": tags.get("technique"),
                             "dimensions": {ax: tags.get(ax) for ax in AXES_KEYS},
                             "matches_target_on": tmatch,
                             "matches_preference_on": pmatch,
                             "preferred": bool(pwant) and set(pwant) <= set(pmatch),
                             "spoken_words": s.get("spoken_words")})
        full = [e for e in eligible if len(e["matches_target_on"]) == len(AXES_KEYS)]
        if not eligible:
            cov, note = "gap", ("No eligible snippet. The generator must write original "
                                "content here and say why; this is a bank coverage gap.")
        elif not full:
            cov, note = "partial", ("Eligible snippets exist, but none matches the cell's target on "
                                    "all three dimensions. Expect adapted, inspired, or original content.")
        else:
            cov, note = "full", f"{len(full)} eligible snippet(s) match the target on all three dimensions."
        out.append({"phase": ph, "target": c["target"],
                    "word_budget": budgets[ph], "coverage": cov, "coverage_note": note,
                    "eligible": eligible, "rejected": rejected,
                    "not_considered_out_of_phase": out_of_phase})
    return out


# ----------------------------------------------------------------- render
def lab(axes_def, ax, v):
    lbl = axes_def[ax]["values"].get(v, {}).get("label", v) if v else "—"
    return "-".join(w.capitalize() for w in str(lbl).split("-"))


def render_personalization(P: dict, phases: dict, axes_def: dict) -> str:
    L = ["<!-- GENERATED from 02-personalization.json by tools/plan_stage2.py — do not edit -->", "",
         "# Stage 2 — Personalization", "",
         f"**Template:** `{P['template_id']}` · **Session:** {P['session_s']} s "
         f"({P['session_s'] / 60:.1f} min) from `{P['session_source']}`", "",
         "## Patient profile", "", "| Axis | Band |", "|---|---|",
         *[f"| {k.capitalize()} | {v} |" for k, v in P["psychology"].items()], "",
         f"*Prior sessions:* {P['prior_sessions']['note']}", "",
         f"*Screening:* {', '.join(P['screening']['active']) or 'none'}. {P['screening']['note'] if P['screening']['active'] else ''}", "",
         f"*Pacing:* pause ×{P['pacing']['pause_factor']} "
         f"({', '.join(f'`{b}`' for b in P['pacing']['by']) or 'no pacing rule'}): speech share "
         f"{P['pacing']['speech_fraction']:.0%} (default {P['pacing']['speech_fraction_default']:.0%}), short pauses "
         f"{P['pacing']['beat_s'][0]}–{P['pacing']['beat_s'][1]} s, long pauses "
         f"{P['pacing']['settle_s'][0]}–{P['pacing']['settle_s'][1]} s.", "",
         "## Rules that fired", "", "| Rule | Because | Effect |", "|---|---|---|"]
    for r in P["rules_fired"]:
        when = ", ".join(f"{k} {v}" for k, v in r["when"].items())
        if r.get("triggered_by_feedback"):
            when += f"; feedback {r['triggered_by_feedback']}"
        L.append(f"| `{r['rule_id']}` | {when} | {r['effect']} |")
    L += ["", "<details><summary>Rules that did not fire</summary>", "",
          "| Rule | Why not |", "|---|---|",
          *[f"| `{r['rule_id']}` | {r['reason_not_fired']} |" for r in P["rules_not_fired"]],
          "", "</details>", "", "## Durations", "",
          "| Phase | Template | Rule factors | Requested | Final | Share | Flexible range | Clamped |",
          "|---|---|---|---|---|---|---|---|"]
    for d in P["durations"]:
        fs = ", ".join(f"×{f['factor']} `{f['rule_id']}`" for f in d["factors"]) or "—"
        L.append(f"| {phases[d['phase']]['name']} | {d['template_pct']}% · {d['base_s']:.0f} s | {fs} | "
                 f"{d['requested_s']:.0f} s | **{d['final_s']} s** | {d['final_pct']}% | "
                 f"{d['flex_pct'][0]}–{d['flex_pct'][1]}% | {d['clamped'] or '—'} |")
    L += ["", f"*{P['duration_method']}*", "", "## What each phase must contain", ""]
    for code, c in P["cells"].items():
        L += [f"### {phases[code]['name']}", "",
              "| Dimension | Target | Allowed | Preferred |", "|---|---|---|---|"]
        for ax in AXES_KEYS:
            al = c["allowed"][ax]
            allv = ", ".join(lab(axes_def, ax, v) for v in al["values"])
            if al["by"]:
                allv += f" *(by {', '.join(f'`{b}`' for b in al['by'])})*"
            pr = ", ".join(lab(axes_def, ax, v) for v in c["prefer"][ax]["values"]) or "—"
            L.append(f"| {ax.capitalize()} | {lab(axes_def, ax, c['target'][ax])} | {allv} | {pr} |")
        for ch in c["target_changes"]:
            by = ch["by"] if isinstance(ch["by"], str) else ", ".join(ch["by"])
            L.append(f"\n*{ch['axis'].capitalize()} target changed from "
                     f"{lab(axes_def, ch['axis'], ch['from'])} to {lab(axes_def, ch['axis'], ch['to'])} "
                     f"by `{by}`.{(' ' + ch['why']) if ch.get('why') else ''}*")
        L.append("")
    if P["generation_notes"]:
        L += ["## Wording guidance for the generator", "",
              *[f"- {n['text']} *(`{n['rule_id']}`)*" for n in P["generation_notes"]], ""]
    return "\n".join(L) + "\n"


def render_selection(S: dict, phases: dict, axes_def: dict) -> str:
    icon = {"full": "✅ full", "partial": "⚠ partial", "gap": "⛔ gap"}
    L = ["<!-- GENERATED from 02-selection.json by tools/plan_stage2.py — do not edit -->", "",
         "# Stage 2 — Snippet Selection", "",
         f"Banks: {', '.join(f'`{b}`' for b in S['banks'])} · {S['bank_size']} snippets", "",
         "## Coverage by phase", "", "| Phase | Coverage | Eligible | Rejected | Word budget |",
         "|---|---|---|---|---|",
         *[f"| {phases[c['phase']]['name']} | {icon[c['coverage']]} | {len(c['eligible'])} | "
           f"{len(c['rejected'])} | ~{c['word_budget']} |" for c in S["cells"]], "",
         "*Filters, in order: F1 phase affinity · F2 gating (`requires`) · F3 the phase's allowed "
         "dimensions · F4 vetting · F5 screening. A snippet stops at the first filter it fails.*", ""]
    for c in S["cells"]:
        t = c["target"]
        L += ["---", "", f"## {phases[c['phase']]['name']}", "",
              f"**Target:** {lab(axes_def, 'orientation', t['orientation'])} / "
              f"{lab(axes_def, 'processing', t['processing'])} / "
              f"{lab(axes_def, 'representation', t['representation'])} · "
              f"**Coverage:** {icon[c['coverage']]} — {c['coverage_note']}", ""]
        if c["eligible"]:
            L += ["**Eligible**", "", "| Snippet | Technique | Matches target on | Preferred |",
                  "|---|---|---|---|"]
            for e in c["eligible"]:
                L.append(f"| `{e['snippet_id']}` | {e['technique']} | "
                         f"{', '.join(e['matches_target_on']) or 'none'} | {'yes' if e['preferred'] else '—'} |")
            L.append("")
        if c["rejected"]:
            L += ["**Rejected**", "", "| Snippet | Technique | Filter | Why | By |", "|---|---|---|---|---|"]
            for r in c["rejected"]:
                L.append(f"| `{r['snippet_id']}` | {r['technique']} | {r['filter']} | {r['reason']} | "
                         f"{', '.join(f'`{b}`' for b in r['by'])} |")
            L.append("")
    return "\n".join(L) + "\n"


# ----------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("--bank", action="append", help="bank file(s) to source from (default bank/snippets.yaml)")
    args = ap.parse_args()
    run = args.run.resolve()

    I, errors = load_inputs(run)
    if errors:
        print("invalid input:"); [print(f"  x {e}") for e in errors]
        return 1

    axes_def = ly(REPO / "taxonomy" / "dimensions.yaml")["axes"]
    phases = ly(REPO / "taxonomy" / "phases.yaml")["phases"]
    timing = ly(REPO / "rules" / "delivery-timing.yaml")
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import banks as banklib  # noqa: E402
    B = banklib.load(args.bank)
    bank = {"snippets": list(B["snippets"].values())}

    from common import procedure_facts  # noqa: E402
    facts = procedure_facts(I["ctx"])                # clinic spec minutes where given, else the procedure file
    session_s = int(facts["audio_target_min"] * 60)

    fired, not_fired = evaluate_rules(I["rules"], I["psy"], I["signals"])
    screen = [c for c in active_constraints(I["profile"]) if c["id"].split(".")[0] in ("phobia", "avoid", "ptsd")]
    cells, gen_notes, contra = build_cells(I["tpl"], fired, axes_def)
    if contra:
        print("contradiction:"); [print(f"  x {e}") for e in contra]
        return 2
    durations = resolve_durations(I["tpl"], cells, session_s)

    spw = timing["speech_rate"]["seconds_per_word"]
    pacing = resolve_pacing(fired, timing, ly(REPO / "rules" / "generation.yaml")["timing"])
    frac = pacing["speech_fraction"]
    budgets = {d["phase"]: round(d["final_s"] * frac / spw) for d in durations}

    stamp = {"stage": 2, "planner_version": PLANNER_VERSION, "generated": date.today().isoformat(),
             "inputs": {"profile": rel(I["profile_path"]), "selection": rel(I["sel_path"]),
                        "template": rel(I["tpl_path"]), "banks": B["paths"],
                        "personalization_rules": "rules/personalization.yaml"}}
    P = {"artifact": "02-personalization", **stamp,
         "template_id": I["tpl"]["template_id"], "session_s": session_s,
         "session_source": facts["audio_target_min_source"],
         "psychology": I["psy"],
         "prior_sessions": {"count": len(I["profile"].get("prior_sessions") or []), "feedback_signals": I["signals"],
                            "note": ("None recorded: the plan follows the mother template except for "
                                     "pre-session rules." if not I["profile"].get("prior_sessions") else
                                     f"Feedback from prior sessions: {', '.join(I['signals']) or 'none'}; "
                                     "on-feedback rules matching it and the profile were applied.")},
         "screening": {"active": [c["id"] for c in screen],
                       "note": "Passages containing a listed word are not offered (filter F5); the "
                               "writer and critic receive the rules; the final script is scanned (G7)."},
         "pacing": pacing,
         "rules_fired": fired, "rules_not_fired": not_fired,
         "durations": durations,
         "duration_method": ("Each phase starts at its template share of the session, is multiplied "
                             "by every fired duration factor, then all phases are rescaled together to "
                             "fill the session exactly. A phase pushed outside its flexible range is "
                             "fixed at the bound and the others are rescaled again. Seconds are rounded "
                             "so the total is exact."),
         "speech_budget": {"speech_fraction": frac, "seconds_per_word": spw,
                           "words_by_phase": budgets},
         "cells": cells, "generation_notes": gen_notes}
    S = {"artifact": "02-selection", **stamp, "banks": B["paths"],
         "bank_size": len(bank["snippets"]),
         "filters": {"F1": "phase_affinity includes the phase", "F2": "every `requires` key matches the profile",
                     "F3": "each dimension tag is within the phase's allowed values",
                     "F4": "vetting is not `rejected`",
                     "F5": "no word from the patient's screening constraints"},
         "cells": select_snippets(cells, I["psy"], bank, budgets, screen)}

    for name, obj, md in (("02-personalization", P, render_personalization(P, phases, axes_def)),
                          ("02-selection", S, render_selection(S, phases, axes_def))):
        (run / f"{name}.json").write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")
        (run / f"{name}.md").write_text(md)

    cov = {c["phase"]: c["coverage"] for c in S["cells"]}
    print(f"ok: {len(fired)} rules fired · session {session_s}s · coverage {cov}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
