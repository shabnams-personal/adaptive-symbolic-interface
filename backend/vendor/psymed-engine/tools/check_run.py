#!/usr/bin/env python3
"""Guards for a generated run: does the artifact set reconcile?

Reads a run directory holding Stages 1-4 plus script.json, 02-provenance.json
and script.md, and writes guard-report.json (+ .md twin). Guards ANNOTATE,
they never fix: a guard that rewrote content would hide the failure mode we
are studying (process/23, "Guards").

Each check is pass / warn / fail. Any fail -> exit 1.

  G1  phases      every template phase present, in template order
  G2  durations   each phase's realized seconds match the plan (±5 s); session exact (±10 s)
  G3  allowed     every passage's dimensions are inside its phase's ALLOWED values (hard)
  G4  targets     departures from a phase TARGET are all declared in provenance
  G5  provenance  tools/validate_provenance.py passes and covers every passage
  G6  pauses      no pause over the ceiling (fail); in-passage / end-of-passage ranges (warn)
  G7  lexemes     no hard-constraint lexeme in the spoken text (fail)
  G8  wording     phrases a fired generation note asks to minimize, counted (warn)
  G9  bands       passages per phase and words per passage within the bands (warn)
  G10 speech      speech fraction inside its acceptable range (warn)
  G11 rationale   every passage carries a rationale (fail)
  G12 plain       no phase or dimension codes in script.md (fail)
  G13 fresh       script.md is exactly what script.json + 04-feedback.json render to (fail)
  G14 timing      tools/check_script_timing.py passes on script.md (fail)
  G15 assembly    share of passages built from verbatim or adapted snippets, against
                  the writer mode's minimum in rules/generation.yaml (warn)

--draft DIR checks a generation draft before Stage 4: script.json and
02-provenance.json are read from DIR, script.md is rendered in memory without
the feedback form, G13 is skipped, and the report is written to DIR.

Usage:
    python3 -I tools/check_run.py <run-dir>
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import yaml

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import active_constraints, lexeme_hits, rel as common_rel, review_wanted, run_options  # noqa: E402

sys.path.insert(0, str(TOOLS))   # explicit: -I does not add the script's directory
from check_script_timing import load_rate  # noqa: E402
from first_name import mask, read as read_name  # noqa: E402
from render_artifact import render as render_artifact  # noqa: E402
from render_script import measure, render as render_script, render_delivery, totals  # noqa: E402

CODES = re.compile(r"\b(ENG|GND|ABS|PRO|TRN|ENC|REI)\b|\b(R|E|TA)/(Rf|IS|DS)/(L|S|M)\b")


def ly(p: Path):
    return yaml.safe_load(p.read_text())


NAME = None            # the patient's first name, if any: masked in the word scans (it must not trip a banned word)


def spoken(p) -> str:
    return mask(" ".join(s["say"] for s in p["segments"] if "say" in s), NAME)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("--draft", type=Path, help="directory holding a draft's script.json and 02-provenance.json")
    args = ap.parse_args()
    run = args.run.resolve()
    draft = args.draft.resolve() if args.draft else None
    src = draft or run
    loc = {"02-personalization.json": run, "02-selection.json": run, "02-provenance.json": src,
           "script.json": src, "04-feedback.json": run, "script.md": run}
    opts = run_options(run)
    delivery = not draft and not review_wanted(opts)   # feedback: false -> no Stage 4
    need = list(loc) if not draft else list(loc)[:4]
    if delivery:
        need.remove("04-feedback.json")
    miss = [n for n in need if not (loc[n] / n).exists()]
    if miss:
        print("invalid input: missing " + ", ".join(miss))
        return 1
    P, S_, prov, S = (json.loads((loc[n] / n).read_text()) for n in need[:4])
    F = json.loads((run / "04-feedback.json").read_text()) if not draft and not delivery else None
    md = (run / "script.md").read_text() if not draft else render_script(S, None)
    if draft:
        (draft / "script.draft.md").write_text(md)
    timing = ly(REPO / "rules" / "delivery-timing.yaml")
    spw, max_pause = load_rate()
    prof_p = run / "00-profile.yaml"
    hard = active_constraints(ly(prof_p) if prof_p.exists() else None)   # general + this patient's screening
    global NAME
    NAME = read_name(ly(prof_p) if prof_p.exists() else None)[0]
    passages = sorted(S["passages"], key=lambda p: p["order"])
    C: list[dict] = []

    def check(cid, name, status, detail):
        C.append({"check_id": cid, "check": name, "status": status, "detail": detail})

    order = [d["phase"] for d in P["durations"]]
    seen = list(dict.fromkeys(p["phase"] for p in passages))
    back = [p["passage_id"] for a, p in zip(passages, passages[1:]) if order.index(p["phase"]) < order.index(a["phase"])]
    absent = [ph for ph in order if ph not in seen]
    check("G1", "phases present, in order", "fail" if absent or back else "pass",
          f"missing {absent}; out of order at {back}" if absent or back else f"all {len(order)} phases, in template order")

    real: dict[str, int] = {}
    for p in passages:
        real[p["phase"]] = real.get(p["phase"], 0) + measure(p, spw)["total_s"]
    off = {d["phase"]: real.get(d["phase"], 0) - d["final_s"] for d in P["durations"]
           if abs(real.get(d["phase"], 0) - d["final_s"]) > 5}
    T = totals(S, spw)
    sess = T["total_s"] - P["session_s"]
    check("G2", "durations match the plan", "fail" if off or abs(sess) > 10 else "pass",
          (f"phases off by more than 5 s: {off}; " if off else "every phase within 5 s of plan; ")
          + f"session {T['total_s']} s vs plan {P['session_s']} s")

    cells = P["cells"]
    bad = [f"{p['passage_id']} {ax}={v}" for p in passages for ax, v in p["dimensions"].items()
           if v not in cells[p["phase"]]["allowed"][ax]["values"]]
    check("G3", "dimensions inside allowed values", "fail" if bad else "pass",
          "outside: " + ", ".join(bad) if bad else "every passage inside its phase's allowed values")

    declared = {(r["passage_id"], d["axis"]) for r in prov["passages"] for d in r.get("deviation_from_target", [])}
    dev = [(p["passage_id"], ax) for p in passages for ax, v in p["dimensions"].items()
           if v != cells[p["phase"]]["target"][ax]]
    undeclared = [f"{a} {b}" for a, b in dev if (a, b) not in declared]
    check("G4", "departures from target declared", "fail" if undeclared else "pass",
          (f"undeclared: {', '.join(undeclared)}" if undeclared else
           f"{len(dev)} departure(s), all declared" + (": " + ", ".join(f"{a} {b}" for a, b in dev) if dev else "")))

    r = subprocess.run([sys.executable, "-I", str(TOOLS / "validate_provenance.py"), str(src / "02-provenance.json")],
                       capture_output=True, text=True)
    cover = prov.get("covers_whole_script") and {x["passage_id"] for x in prov["passages"]} == {p["passage_id"] for p in passages}
    modes: dict[str, int] = {}
    for x in prov["passages"]:
        for m in [s["use_mode"] for s in x["sources"]] or ["original"]:
            modes[m] = modes.get(m, 0) + 1
    check("G5", "provenance valid and complete", "fail" if r.returncode or not cover else "pass",
          r.stdout.strip().splitlines()[-1] + ("" if cover else " — does NOT cover every passage")
          + f" · sources by use mode (an original passage counts once): {modes}")

    pc = P.get("pacing")                     # this case's pause ranges when the plan set them
    lo_in, hi_in = pc["beat_s"] if pc else timing["pause_limits"]["in_passage_pause_seconds"]
    lo_end, hi_end = pc["settle_s"] if pc else timing["pause_limits"]["end_of_passage_pause_seconds"]
    over, odd = [], []
    bridges = [{**b, "passage_id": f"bridge {b['bridge_id']}"} for b in S.get("bridges") or []]
    for p in passages + bridges:                     # bridges are held to the same pause limits
        ps = [s["pause_s"] for s in p["segments"] if "pause_s" in s]
        over += [f"{p['passage_id']} {x} s" for x in ps if x > max_pause]
        ends_on_pause = "pause_s" in p["segments"][-1]
        inner, end = (ps[:-1], ps[-1]) if ends_on_pause else (ps, None)
        odd += [f"{p['passage_id']} in-passage {x} s" for x in inner if not lo_in <= x <= hi_in]
        if end is not None and not lo_end <= end <= hi_end:
            odd.append(f"{p['passage_id']} end {end} s")
    check("G6", "pauses", "fail" if over else "warn" if odd else "pass",
          (f"over the {max_pause} s ceiling: {over}. " if over else f"none over {max_pause} s (longest {T['longest_pause_s']} s). ")
          + (f"outside the usual ranges: {', '.join(odd)}" if odd else "all within the usual ranges"))

    hits = []
    for c in hard:
        hits += [f"{p['passage_id']} '{lex}' ({c['id']})" for p in passages + bridges for lex in lexeme_hits(spoken(p), c)]
    check("G7", "hard-constraint lexemes", "fail" if hits else "pass",
          "found: " + "; ".join(hits) if hits else
          f"none of {sum(len(c.get('lexemes', [])) for c in hard)} lexemes in the spoken text")

    counts = {}
    for n in P["generation_notes"]:
        for phrase in re.findall(r"'([^']+)'", n["text"]):
            k = sum(len(re.findall(r"\b" + re.escape(phrase) + r"\b", spoken(p), re.I)) for p in passages)
            counts[f"'{phrase}' ({n['rule_id']})"] = k
    check("G8", "wording a generation note asks to minimize", "warn" if any(counts.values()) else "pass",
          ", ".join(f"{k}: {v}" for k, v in counts.items()) or "no generation note names phrases")

    b = timing["passage_bands"]
    per = {ph: sum(1 for p in passages if p["phase"] == ph) for ph in order}
    out_n = {ph: n for ph, n in per.items() if not b["per_phase"][0] <= n <= b["per_phase"][1]}
    out_w = {p["passage_id"]: measure(p, spw)["words"] for p in passages
             if not b["spoken_words"][0] <= measure(p, spw)["words"] <= b["spoken_words"][1]}
    check("G9", "passage bands", "warn" if out_n or out_w else "pass",
          (f"passages per phase outside {b['per_phase']}: {out_n}. " if out_n else "")
          + (f"words outside {b['spoken_words']}: {out_w}" if out_w else "")
          or "every phase and passage within the bands")

    sf = T["spoken_s"] / T["total_s"]
    lo, hi = timing["speech_fraction"]["acceptable_range"]
    check("G10", "speech fraction", "pass" if lo <= sf <= hi else "warn",
          f"{sf:.0%} (default {timing['speech_fraction']['default']:.0%}, acceptable {lo:.0%}–{hi:.0%}); "
          f"{T['words']} words against a budget of {sum(P['speech_budget']['words_by_phase'].values())}")

    empty = [p["passage_id"] for p in passages if not (p.get("rationale") or "").strip()]
    check("G11", "rationale on every passage", "fail" if empty else "pass",
          f"missing: {empty}" if empty else f"all {len(passages)} passages")

    codes = sorted({m.group(0) for m in CODES.finditer(md)})
    check("G12", "no codes in the SME file", "fail" if codes else "pass",
          f"found: {codes}" if codes else "no phase or dimension codes in script.md")

    if delivery:
        fresh = md == render_delivery(S)
        check("G13", "script.md is freshly rendered", "pass" if fresh else "fail",
              "matches script.json in the delivery layout exactly" if fresh else "script.md is stale or hand-edited")
    elif not draft:
        check("G13", "script.md is freshly rendered", "pass" if md == render_script(S, F) else "fail",
              "matches script.json + 04-feedback.json exactly" if md == render_script(S, F)
              else "differs — edited by hand, or rendered from older JSON")

    md_path = (draft / "script.draft.md") if draft else (run / "script.md")
    if delivery:                                   # the timing checker reads the review layout's duration rows
        import tempfile
        md_path = Path(tempfile.mkdtemp()) / "script.review.md"
        md_path.write_text(render_script(S, None))
    t = subprocess.run([sys.executable, "-I", str(TOOLS / "check_script_timing.py"), str(md_path),
                        "--target-min", str(P["session_s"] / 60)], capture_output=True, text=True)
    check("G14", "timing checker on script.md", "pass" if t.returncode == 0 else "fail",
          t.stdout.strip().splitlines()[-1])

    gen = REPO / "rules" / "generation.yaml"
    if gen.exists():
        mode = ly(gen)["writer"]
        floor = mode.get("min_assembled_share", 0)
        strongest = []
        for x in prov["passages"]:
            m = [s["use_mode"] for s in x["sources"]] or ["original"]
            strongest.append(min(m, key=["verbatim", "adapted", "inspired", "original"].index))
        built = sum(m in ("verbatim", "adapted") for m in strongest)
        share = built / len(strongest) if strongest else 0
        check("G15", f"assembly ({mode['mode']})", "pass" if share >= floor else "warn",
              f"{built} of {len(strongest)} passages built from verbatim or adapted snippets ({share:.0%}; "
              f"minimum {floor:.0%}) · verbatim {strongest.count('verbatim')}, adapted {strongest.count('adapted')}, "
              f"inspired {strongest.count('inspired')}, original {strongest.count('original')}")

    G = {"artifact": "guard-report", "stage": 3, "generated": date.today().isoformat(),
         "title": "Guard report — does the run reconcile?",
         "run": common_rel(run), "draft": common_rel(draft) if draft else None,
         "note": "Guards annotate, never fix. Operator artifact; not part of the SME packet.",
         "summary": {s: sum(c["status"] == s for c in C) for s in ("pass", "warn", "fail")},
         "checks": C}
    (src / "guard-report.json").write_text(json.dumps(G, indent=2, ensure_ascii=False) + "\n")
    (src / "guard-report.md").write_text(render_artifact(G, "guard-report.json"))
    for c in C:
        print(f"{c['status'].upper():4}  {c['check_id']:<4} {c['check']}: {c['detail']}")
    print(f"\n{G['summary']}")
    return 1 if G["summary"]["fail"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
