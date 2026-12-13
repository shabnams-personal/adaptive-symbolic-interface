#!/usr/bin/env python3
"""Stage 4 — feedback generation (standalone, dev-phase only).

Reads a run directory holding Stage 1–3 outputs and writes:
  04-decisions.json (+ .md)  every decision Stages 1–3 made for this session,
                             with its rationale and the alternatives that were
                             considered. Close calls are marked `ask`.
  04-feedback.json  (+ .md)  the whole-script feedback form as a QUESTION SET:
                             case-specific questions first (hand-authored, or
                             derived from the decisions marked `ask`), then the
                             standing questions in
                             process/rubric/feedback-questions.yaml. Every
                             `answer` starts null.

Nothing in a run depends on this stage. It never feeds back into generation.

Usage:
    python3 -I tools/build_stage4.py <run-dir> [--script script.md]
                                    [--case case.yaml] [--out dir]
    python3 -I tools/build_stage4.py --blank-template
        regenerate process/rubric/feedback-template.md (standing questions only)

--script   measure the script so the pacing question can state the actual
           speech/silence balance: script.json directly, or a hand-written
           script.md through tools/check_script_timing.py --facts
--case     hand-authored case questions, display name, and derived questions
           they supersede (see tests/stage4/R011/case.yaml)
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

import yaml

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import rel as common_rel  # noqa: E402

sys.path.insert(0, str(TOOLS))   # explicit: -I does not add the script's directory
from plan_stage3 import lab, plain_notes, plain_response, plain_situation  # noqa: E402
from render_artifact import render as render_artifact  # noqa: E402
from render_feedback import HEADER as FEEDBACK_HEADER, render as render_feedback  # noqa: E402

BUILDER_VERSION = "v1"
QUESTIONS = REPO / "process" / "rubric" / "feedback-questions.yaml"
BLANK_TEMPLATE = REPO / "process" / "rubric" / "feedback-template.md"
AXES = ("orientation", "processing", "representation")
PROFILE_WORDS = {"absorption": "absorption", "anxiety": "anxiety", "autonomy": "autonomy need",
                 "dissociation": "dissociation risk"}
NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]

SECTIONS = [
    {"id": "template", "title": "Template selection", "level": 2, "stage": 1, "collapsed_by_default": False},
    {"id": "profile", "title": "What the patient's profile changed", "level": 2, "stage": 2, "collapsed_by_default": False},
    {"id": "targets", "title": "Where the plan departs from the template", "level": 2, "stage": 2, "collapsed_by_default": False},
    {"id": "durations", "title": "Phase lengths", "level": 2, "stage": 2, "collapsed_by_default": True},
    {"id": "coverage", "title": "Snippet bank coverage", "level": 2, "stage": 2, "collapsed_by_default": True},
    {"id": "adaptation", "title": "Adaptation and safety rules", "level": 2, "stage": 3, "collapsed_by_default": False},
    {"id": "scenarios", "title": "Scenarios with no planned response", "level": 2, "stage": 3, "collapsed_by_default": False},
]
VIEW = {"array": "decisions", "group_by": "section",
        "columns": [{"key": "decision", "label": "Decision"},
                    {"key": "rationale", "label": "Why"},
                    {"key": "alternatives", "label": "Alternatives considered"},
                    {"key": "ask", "label": "Asked in the feedback form"}]}


def ly(p: Path):
    return yaml.safe_load(p.read_text())


def and_list(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def as_list(v) -> list:
    return v if isinstance(v, list) else [v]


# ------------------------------------------------------------------ decisions
def build_decisions(sel, P, S, R, k) -> list[dict]:
    names, axes_def, effect, signals = k["names"], k["axes_def"], k["effect"], k["signals"]
    D: list[dict] = []

    def add(section, kind, decision, rationale, alternatives=(), *, phase=None, refs=(),
            source, ask=False, ask_reason=None, group=None):
        stage = next(s["stage"] for s in SECTIONS if s["id"] == section)
        D.append({"decision_id": f"d{stage}-{len([d for d in D if d['stage'] == stage]) + 1:02d}",
                  "stage": stage, "section": section, "kind": kind, "phase": phase,
                  "decision": decision, "rationale": rationale,
                  "alternatives": [{"option": o, "why_not": w} for o, w in alternatives],
                  "refs": list(refs), "source": source,
                  "ask": ask, "ask_reason": ask_reason, "group": group})

    # Stage 1 — one decision: which template.
    cands = sel["candidates_considered"]
    others = [(c["template_id"], "; ".join(f"{x['condition']} does not match"
                                            for x in c["checks"] if not x["pass"]) or c["verdict"])
              for c in cands if c["template_id"] != sel["selected_template"]]
    chosen = next(c for c in cands if c["template_id"] == sel["selected_template"])
    add("template", "template_selected", f"Use template {sel['selected_template']}", sel["rationale"],
        others or [("Write a new template",
                    f"Not needed: this template's conditions all hold ({chosen['checks_passed']} checks).")],
        refs=[sel["selected_template"]], source="01-template-selection")

    # Stage 2 — one decision per profile axis: what fired, and what did not.
    for axis, level in P["psychology"].items():
        fired = [r for r in P["rules_fired"] if axis in r["when"]]
        unfired = [r for r in P["rules_not_fired"] if axis in r["when"]]
        word = PROFILE_WORDS.get(axis, axis)
        if fired:
            dec = f"{word.capitalize()} is {level}: " + " ".join(effect[r["rule_id"]] for r in fired)
        else:
            dec = f"{word.capitalize()} is {level}: no rule applies."
        add("profile", "profile_rules", dec,
            f"Rules apply when the patient's {word} matches their condition; {len(fired)} of "
            f"{len(fired) + len(unfired)} {word} rule(s) matched.",
            [(effect[r["rule_id"]], r["reason_not_fired"].replace(axis, word, 1)) for r in unfired],
            refs=[r["rule_id"] for r in fired], source="02-personalization")

    # Stage 2 — every move away from the template's designed target.
    for ph, cell in P["cells"].items():
        for ch in cell["target_changes"]:
            by = as_list(ch["by"])
            ax = ch["axis"]
            frm, to = lab(axes_def, ax, ch["from"]), lab(axes_def, ax, ch["to"])
            why = ("Set directly by the patient's profile." if not ch.get("why")   # set_target, not a forced move
                   else f"{frm} is not allowed for this patient, so the nearest allowed {ax} was used.")
            add("targets", "target_moved", f"{names[ph]}: {ax} {frm} → {to}",
                why + " " + " ".join(effect[r] for r in by),
                [(f"Keep the template's {frm}", "Excluded by this patient's profile.")],
                phase=ph, refs=by, source="02-personalization",
                ask=True, ask_reason="Overrides what the template designed this phase to do.",
                group="target_moved:" + "+".join(by))

    # Stage 2 — durations.
    for d in P["durations"]:
        fs = d["factors"]
        why = (f"Template share {d['template_pct']}% ({d['base_s']:.0f} s)"
               + ("" if not fs else ", adjusted " + ", ".join(f"×{f['factor']}" for f in fs)
                  + f" by the patient's profile to {d['requested_s']:.0f} s")
               + ", then rescaled with the other phases to fill the session exactly."
               + (f" Held at its {d['clamped']} limit." if d["clamped"] else ""))
        add("durations", "duration", f"{names[d['phase']]}: {d['final_s']} s ({d['final_pct']}% of the session)",
            why, [(f"Template default, {d['base_s']:.0f} s", "Changed by the patient's profile.")] if fs else [],
            phase=d["phase"], refs=[f["rule_id"] for f in fs], source="02-personalization")

    # Stage 2 — snippet coverage.
    for c in S["cells"]:
        rej: dict[str, int] = {}
        for x in c["rejected"]:
            rej[S["filters"][x["filter"]]] = rej.get(S["filters"][x["filter"]], 0) + 1
        add("coverage", "coverage", f"{names[c['phase']]}: {c['coverage']} coverage, "
            f"{len(c['eligible'])} eligible snippet(s)", c["coverage_note"],
            [(f"{n} snippet(s) rejected", f"Did not pass the check: {why}.") for why, n in rej.items()],
            phase=c["phase"], refs=[e["snippet_id"] for e in c["eligible"]], source="02-selection")

    # Stage 3 — each adaptation / safety rule as bound to this session.
    for b in R["rules"]:
        if not b.get("applicable"):
            add("adaptation", "rule_not_applicable", f"Not applicable: {b['from_prose']}",
                " ".join(b["findings"]), refs=[b["rule_id"]], source="03-adaptation-rules")
            continue
        alt, ask, reason, group = [], False, None, None
        if b.get("collisions") and b["kind"] == "safety_override":
            alt = [("Respect the patient's profile during the override",
                    "A safety override takes precedence over personalization.")]
            ask, reason, group = True, "A safety response overrides this patient's profile.", \
                "override_collision:" + b["rule_id"]
        notes = [] if plain_notes(b, names) == "—" else [plain_notes(b, names).replace("**", "")]
        fc = b.get("fallback_content") or {}
        if fc.get("eligible_snippets", fc.get("matching_snippets")) and fc.get("vetted", 0) == 0:
            notes.append("none of the content it would fall back on is SME-vetted yet")
        why = "; ".join(notes) or "Fits this session as written; nothing to flag"
        add("adaptation", b["kind"],
            f"If {plain_situation(b, names, signals)[0].lower()}{plain_situation(b, names, signals)[1:]}: "
            f"{plain_response(b, names, axes_def)[0].lower()}{plain_response(b, names, axes_def)[1:]}.",
            why[0].upper() + why[1:] + ".", alt, refs=[b["rule_id"]],
            source="03-adaptation-rules", ask=ask, ask_reason=reason, group=group)

    # Stage 3 — scenarios the SME probes test that no rule answers.
    cov = R["probe_coverage"]
    for p in cov["probes_without_rule"]:
        add("scenarios", "no_planned_response", f"No planned response: {cov['probes'][p]}",
            "No rule in rules/adaptation.yaml covers this scenario.",
            [("Add a rule for this scenario", "Rules are added only on an SME decision, to keep them parsimonious.")],
            refs=[p], source="03-adaptation-rules")
    return D


# ------------------------------------------------------------------ questions
def question(spec: dict, origin: dict, target: dict, facts: dict | None) -> dict:
    ctx_text, ctx = None, None
    if spec.get("context_sentence") and facts:
        try:
            ctx_text = spec["context_sentence"].format(**facts)
            ctx = {k: facts[k] for k in facts if "{" + k + "}" in spec["context_sentence"]}
        except KeyError:
            pass
    return {"question_id": spec["id"], "section": spec["section"], "order": 0, "type": spec["type"],
            "origin": origin, "target": target, "prompt": spec["prompt"],
            "prompt_format": spec.get("prompt_format", "plain"),
            "context": ctx, "context_text": ctx_text,
            "options": [dict(o) for o in spec.get("options", [])],
            "allow_comment": spec.get("allow_comment", False), "comment_hint": spec.get("comment_hint"),
            "parent": spec.get("parent"), "answer": None, "comment": None}


def derive_questions(D: list[dict], bank: dict, R: dict | None, k: dict) -> list[dict]:
    groups: dict[str, list] = {}
    for d in D:
        if d["ask"]:
            groups.setdefault(d["group"], []).append(d)
    out = []
    for g, ds in groups.items():
        kind, key = g.split(":", 1)
        tpl = bank["derived"][kind]
        if kind == "target_moved":
            by_phase: dict[str, list] = {}
            for d in ds:
                by_phase.setdefault(d["phase"], []).append(d["decision"].split(": ", 1)[1])
            change_list = and_list([f"{k['names'][ph]} ({'; '.join(chs)})" for ph, chs in by_phase.items()])
            prompt = tpl["prompt"].format(rule_effect=" ".join(k["effect"][r] for r in ds[0]["refs"]),
                                          change_list=change_list)
            target = {"scope": "phases", "phases": list(by_phase)}
        elif kind == "override_collision":
            b = next(x for x in R["rules"] if x["rule_id"] == key)
            act = b["action"]
            style = " / ".join(lab(k["axes_def"], ax, act[ax]) for ax in AXES if ax in act)
            prof = sorted({r for c in b["collisions"] for r in c["constraint_by"]})
            prompt = tpl["prompt"].format(
                override_style=style,
                situation="when it detects " + k["signals"][b["trigger"]["signal"]]["meaning"].lower(),
                profile_rule_effect=" ".join(k["effect"][r] for r in prof))
            target = {"scope": "rule", "rule_id": key}
        else:
            raise ValueError(f"no derived-question template handles decision kind {kind!r}")
        spec = {**tpl, "id": "q-d-" + g.replace(":", "-").replace("+", "-"), "prompt": prompt}
        out.append(question(spec, {"kind": "derived", "decisions": [d["decision_id"] for d in ds]},
                            target, None))
    return out


def assemble(bank: dict, case: dict | None, derived: list[dict], facts: dict | None,
             case_heading: str) -> dict:
    case = case or {}
    hand = [question(q, {"kind": "hand_authored", "note": q.get("note")}, q.get("target", {"scope": "session"}),
                     facts) for q in case.get("questions", [])]
    sup = {s["question"]: s["reason"] for s in case.get("supersedes", [])}
    unknown = sorted(set(sup) - {q["question_id"] for q in derived})
    if unknown:
        raise SystemExit(f"invalid case file: supersedes question(s) this run does not derive: {', '.join(unknown)}")
    derived_kept = [q for q in derived if q["question_id"] not in sup]
    standing = [question(q, {"kind": "standing", "question_set_version": bank["question_set_version"]},
                         {"scope": "session"}, facts) for q in bank["questions"]]
    qs = []
    for sec in bank["sections"]:   # case-specific first in each section: they are this patient's close calls
        qs += [q for q in hand + derived_kept + standing if q["section"] == sec["id"]]
    for i, q in enumerate(qs, 1):
        q["order"] = i
    ids = [q["question_id"] for q in qs]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise SystemExit(f"invalid input: duplicate question id(s) {', '.join(dup)}")
    sections = []
    for sec in bank["sections"]:
        n = sum(1 for q in qs if q["section"] == sec["id"] and not q.get("parent"))
        s = {k: v for k, v in sec.items()}
        s["title"] = sec["title"].format(count=NUMBER_WORDS[n] if n < len(NUMBER_WORDS) else n)
        s["level"] = 2
        sections.append(s)
    return {"artifact": "04-feedback", "stage": 4, "builder_version": BUILDER_VERSION,
            "question_set_version": bank["question_set_version"], "generated": date.today().isoformat(),
            "case": {"case_id": case.get("case_id"), "heading": case_heading},
            "respondent": {"reviewer": None, "date": None},
            "answer_schema": {"open_text": "string", "single_select": "option id",
                              "multi_select": "list of option ids",
                              "pass_flag": {"result": "pass | flag", "quoted_text": "string",
                                            "rule_status": "missing | broken"}},
            "sections": sections, "questions": qs,
            "superseded": [{"question_id": q, "reason": r} for q, r in sup.items()]}


def blank_template(bank: dict) -> str:
    return ("<!-- GENERATED from process/rubric/feedback-questions.yaml by tools/build_stage4.py "
            "--blank-template — do not edit.\n"
            "The standing questions only. A real case's form is built per run (04-feedback.json) and\n"
            "adds that case's own questions first; it is Part 2 of the case's script.md. -->\n\n"
            + render_feedback(assemble(bank, None, [], None, "")))


def script_facts(script: Path) -> dict:
    if script.suffix == ".json":   # canonical: measured from the passages themselves
        from check_script_timing import load_rate
        from render_script import totals
        T = totals(json.loads(script.read_text()), load_rate()[0])
        return {"source": str(script), "passages": T["n"], "spoken_words": T["words"],
                "session_s": T["total_s"], "speech_s": T["spoken_s"], "pause_s": T["paused_s"],
                "speech_pct": T["speech_pct"], "silence_pct": 100 - T["speech_pct"],
                "longest_pause_s": T["longest_pause_s"], "reconciles": True}
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "facts.json"
        r = subprocess.run([sys.executable, "-I", str(TOOLS / "check_script_timing.py"), str(script),
                            "--facts", str(out)], capture_output=True, text=True)
        if not out.exists():
            raise SystemExit("could not measure the script:\n" + r.stdout[-800:])
        f = json.loads(out.read_text())
    if not f["reconciles"]:
        print("warning: the script's stated durations do not reconcile; pacing facts are computed values")
    return f


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path, nargs="?")
    ap.add_argument("--script", type=Path)
    ap.add_argument("--case", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--blank-template", action="store_true")
    args = ap.parse_args()
    bank = ly(QUESTIONS)

    if args.blank_template:
        BLANK_TEMPLATE.write_text(blank_template(bank))
        print(f"ok: wrote {BLANK_TEMPLATE.relative_to(REPO)}")
        return 0
    if not args.run:
        ap.error("run directory required (or --blank-template)")

    run = args.run.resolve()
    out = (args.out or args.run).resolve()
    need = ["01-template-selection.json", "02-personalization.json", "02-selection.json",
            "03-adaptation-rules.json"]
    miss = [n for n in need if not (run / n).exists()]
    if miss:
        print("invalid input: missing " + ", ".join(miss) + " (run Stages 1–3 first)")
        return 1
    sel, P, S, R = (json.loads((run / n).read_text()) for n in need)
    k = {"names": {c: p["name"] for c, p in ly(REPO / "taxonomy" / "phases.yaml")["phases"].items()},
         "axes_def": ly(REPO / "taxonomy" / "dimensions.yaml")["axes"],
         "effect": {r["id"]: r["effect"] for r in ly(REPO / "rules" / "personalization.yaml")["rules"]},
         "signals": ly(REPO / "rules" / "adaptation.yaml")["signals"]}

    D = build_decisions(sel, P, S, R, k)
    case = ly(args.case) if args.case else None
    facts = script_facts(args.script) if args.script else None
    psy = P["psychology"]
    profile = ", ".join(f"{PROFILE_WORDS[a]} {psy[a]}" for a in ("absorption", "anxiety", "autonomy"))
    if psy.get("dissociation") == "high":
        profile += ", dissociation risk high"
    display = (case or {}).get("display_id") or run.name
    label = (case or {}).get("label")
    heading = f"{display} — \"{label}\" ({profile})" if label else f"{display} ({profile})"
    F = assemble(bank, case, derive_questions(D, bank, R, k), facts, heading)
    F["inputs"] = {"run": common_rel(run), "questions": common_rel(QUESTIONS),
                   "case": common_rel(args.case.resolve()) if args.case else None,
                   "script": common_rel(args.script.resolve()) if args.script else None}

    Dj = {"artifact": "04-decisions", "stage": 4, "builder_version": BUILDER_VERSION,
          "generated": date.today().isoformat(),
          "title": "Stage 4 — Every decision, why, and what else was considered",
          "inputs": {n.removesuffix(".json"): common_rel(run / n) for n in need},
          "sections": SECTIONS, "view": VIEW, "decisions": D}
    out.mkdir(parents=True, exist_ok=True)
    (out / "04-decisions.json").write_text(json.dumps(Dj, indent=2, ensure_ascii=False) + "\n")
    (out / "04-decisions.md").write_text(render_artifact(Dj, "04-decisions.json"))
    (out / "04-feedback.json").write_text(json.dumps(F, indent=2, ensure_ascii=False) + "\n")
    (out / "04-feedback.md").write_text(FEEDBACK_HEADER.format(src="04-feedback.json") + "\n\n"
                                        + render_feedback(F))
    asks = [d["decision_id"] for d in D if d["ask"]]
    print(f"ok: {len(D)} decisions ({len(asks)} close calls) · {len(F['questions'])} questions, "
          f"derived: {[q['question_id'] for q in F['questions'] if q['origin']['kind'] == 'derived']}"
          + (f" · superseded: {[s['question_id'] for s in F['superseded']]}" if F["superseded"] else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
