#!/usr/bin/env python3
"""Deterministic reconstruction: a script for a plan with no stored entry, rebuilt by code from
passages of stored deep scripts, with no model call (plan/NON-LLM-PATH.md, "The design").

Every passage of every servable library entry for the plan's template is a candidate: deep-written,
critic-reviewed, safety-checked when stored. For a plan:
  1. the base: the stored script of the same profile (its first-session entry), else the nearest
     profile (fewest differing bands; absorption counts double, as it decides representation);
  2. per phase, the base's passages are kept if they are inside this plan's allowed values, carry
     none of this patient's banned or screening words, and nothing on the assembler's avoid list;
  3. a phase too short for its seconds gets passages from other entries (same phase, allowed values,
     same absorption band first, then the nearest profile; never a near-duplicate), placed before
     the phase's last passage; a phase too long loses passages from its middle;
  4. pauses are re-fitted to the plan (library.refit); bridges come from the base.
The loss is only in the joins between passages from different entries. Each step is recorded.

    python3 -I tools/reconstruct.py <run-dir> [--exclude <entry-id>]   # dry run: print what it would build
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import yaml

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import library  # noqa: E402
from common import active_constraints, lexeme_hits  # noqa: E402

BANDS = ("absorption", "anxiety", "autonomy", "dissociation")
WEIGHT = {"absorption": 2}
AXES = ("orientation", "processing", "representation")


def said(p: dict) -> str:
    return " ".join(x["say"] for x in p["segments"] if "say" in x)


def n_words(t: str) -> int:
    from check_script_timing import count_spoken_words  # noqa: E402
    return count_spoken_words(t)


def distance(a: dict, b: dict) -> int:
    return sum(WEIGHT.get(k, 1) * ((a.get(k) or "low") != (b.get(k) or "low")) for k in BANDS)


def jaccard(a: str, b: str) -> float:
    x, y = set(re.findall(r"[a-z']+", a.lower())), set(re.findall(r"[a-z']+", b.lower()))
    return len(x & y) / max(1, len(x | y))


def pool(template: str, lib: Path, strict: bool, exclude: set[str]) -> list[dict]:
    """Every passage of every servable entry for this template, with its provenance record."""
    out = []
    for e in library.load_index(lib):
        if e["template"] != template or not library.servable(e, strict) or e["entry_id"] in exclude:
            continue
        d = lib / e["signature"] / e["entry_id"]
        S = json.loads((d / "script.json").read_text())
        prov = {r["passage_id"]: r for r in json.loads((d / "02-provenance.json").read_text())["passages"]}
        for p in sorted(S["passages"], key=lambda p: int(p["order"])):
            out.append({"entry": e, "p": p, "prov": prov.get(p["passage_id"]), "text": said(p), "words": n_words(said(p))})
    return out


def trim_last(x: dict) -> dict | None:
    """The passage without its last spoken sentence (and the pause after it), or None if one remains."""
    segs = x["p"]["segments"]
    says = [i for i, g in enumerate(segs) if "say" in g]
    if len(says) < 2:
        return None
    p = json.loads(json.dumps(x["p"]))
    p["segments"] = p["segments"][:says[-1]]
    if "pause_s" not in p["segments"][-1]:
        p["segments"].append({"pause_s": 20})
    t = said(p)
    return {**x, "p": p, "text": t, "words": n_words(t),
            "prov": {**(x["prov"] or {}), "text": t, "use_mode": "adapted"} if x["prov"] else x["prov"]}


def phase_fits(ps: list[dict], seconds: int, spw: float, g: dict) -> int:
    """0 if code can fit this phase's seconds with these passages' pauses; -1 too much speech; 1 too little."""
    spoken = sum(round(x["words"] * spw) for x in ps)
    slots = [(i, j == max(k for k, s in enumerate(x["p"]["segments"]) if "pause_s" in s))
             for i, x in enumerate(ps) for j, s in enumerate(x["p"]["segments"]) if "pause_s" in s]
    n_s = sum(last for _, last in slots)
    lo = n_s * g["settle_s"][0] + (len(slots) - n_s) * g["beat_s"][0]
    hi = n_s * g["settle_s"][1] + (len(slots) - n_s) * g["beat_s"][1]
    left = seconds - spoken
    m = 0.04 * (hi - lo)                        # a margin: library.refit must be able to land it too
    return -1 if left < lo + m else 1 if left > hi - m else 0


def build(P: dict, profile: dict, lib: Path | None = None, strict: bool = False, exclude: set[str] | None = None):
    """(S, prov_records, log) or (None, None, log) with log["why"]. S's passages keep their source
    ids and pauses; library.refit and library.relabel finish it."""
    lib = library.root(lib)
    gen = yaml.safe_load((REPO / "rules" / "generation.yaml").read_text())
    g = P.get("pacing") or gen["timing"]
    spw = P["speech_budget"]["seconds_per_word"]
    avoid = [a.lower() for a in (gen.get("standard") or {}).get("avoid_in_assembly", [])]
    hard = active_constraints(profile)
    allc = pool(P["template_id"], lib, strict, exclude or set())
    log = {"steps": []}
    if not allc:
        return None, None, {**log, "why": "the library has no servable entry for this template"}
    psy = P["psychology"]
    entries = {x["entry"]["entry_id"]: x["entry"] for x in allc}
    base = min(entries.values(), key=lambda e: (distance(e["profile"], psy), not e.get("first_session", True),
                                                e["review_status"] != "approved", e["entry_id"]))
    log["base"] = {"entry": base["entry_id"], "profile": base["profile"], "distance": distance(base["profile"], psy)}

    def ok(x, ph):
        c = P["cells"][ph]["allowed"]
        t = x["text"].lower()
        return (all(x["p"]["dimensions"][a] in c[a]["values"] for a in AXES)
                and not any(lexeme_hits(x["text"], k) for k in hard) and not any(a in t for a in avoid))

    chosen = []
    for d in P["durations"]:
        ph, secs = d["phase"], d["final_s"]
        mine = [x for x in allc if x["entry"]["entry_id"] == base["entry_id"] and x["p"]["phase"] == ph]
        keep = [x for x in mine if ok(x, ph)]
        for x in mine:
            if x not in keep:
                log["steps"].append(f"{ph}: dropped {x['p']['passage_id']} (outside the plan's values, or a banned, "
                                    "screening or avoided word)")
        others = sorted((x for x in allc if x["p"]["phase"] == ph and x["entry"]["entry_id"] != base["entry_id"] and ok(x, ph)),
                        key=lambda x: (x["entry"]["profile"].get("absorption") != psy.get("absorption"),
                                       distance(x["entry"]["profile"], psy), x["entry"]["entry_id"], int(x["p"]["order"])))
        budget = P["speech_budget"]["words_by_phase"][ph]
        for _ in range(12):
            state = phase_fits(keep, secs, spw, g) if keep else 1
            if state == 0:
                break
            if state == 1:                                       # too little speech: add a passage
                cand = [x for x in others if x not in keep and all(jaccard(x["text"], y["text"]) <= 0.4 for y in keep)]
                if not cand:
                    break
                words = sum(y["words"] for y in keep)
                pick = min(cand, key=lambda x: (abs(words + x["words"] - budget), cand.index(x)))
                keep.insert(max(len(keep) - 1, 0), pick)
                log["steps"].append(f"{ph}: added {pick['p']['passage_id']} from {pick['entry']['entry_id']}")
            else:                                                # too much speech: drop from the middle
                if len(keep) <= 1:                               # one passage left: cut whole sentences from its end
                    cut = trim_last(keep[0])
                    if cut is None:
                        break
                    keep[0] = cut
                    log["steps"].append(f"{ph}: shortened {cut['p']['passage_id']} by whole sentences")
                    continue
                mid = keep[1:-1] or keep[:1]
                words = sum(y["words"] for y in keep)
                drop = min(mid, key=lambda x: (abs(words - x["words"] - budget), -x["words"]))
                keep.remove(drop)
                log["steps"].append(f"{ph}: removed {drop['p']['passage_id']} (too long for {secs} s)")
        if not keep or phase_fits(keep, secs, spw, g) != 0:
            return None, None, {**log, "why": f"{ph}: no set of stored passages fits {secs} s"}
        chosen += keep

    skel = json.loads((lib / base["signature"] / base["entry_id"] / "script.json").read_text())
    S = {**skel, "passages": []}
    recs = []
    for n, x in enumerate(chosen, 1):
        p = json.loads(json.dumps(x["p"]))
        p["order"] = n
        p["passage_id"] = f"{x['entry']['entry_id']}::{x['p']['passage_id']}"   # unique; relabel renames it
        S["passages"].append(p)
        r = json.loads(json.dumps(x["prov"] or {"phase": p["phase"], "text": x["text"], "dimensions": p["dimensions"],
                                                "sources": [], "use_mode": "original"}))
        r["passage_id"] = p["passage_id"]
        tgt = P["cells"][p["phase"]]["target"]
        r["deviation_from_target"] = [
            {"axis": a, "target": tgt[a], "actual": p["dimensions"][a], "by": "reconstruction",
             "justification": f"Stored passage from {x['entry']['entry_id']} (written for "
                              f"{', '.join(f'{k} {v}' for k, v in x['entry']['profile'].items())}); within this phase's allowed values."}
            for a in AXES if p["dimensions"][a] != tgt[a]]
        recs.append(r)
    S["profile"] = psy
    S["generated_by"] = (f"reconstruction: stored deep passages, base {base['entry_id']}; "
                         f"{sum(x['entry']['entry_id'] != base['entry_id'] for x in chosen)} of {len(chosen)} passages from other entries")
    log["passages"] = len(chosen)
    log["from_base"] = sum(x["entry"]["entry_id"] == base["entry_id"] for x in chosen)
    log["words_from_base"] = round(sum(x["words"] for x in chosen if x["entry"]["entry_id"] == base["entry_id"])
                                   / max(1, sum(x["words"] for x in chosen)), 3)
    return S, recs, log


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("--exclude", action="append", default=[])
    a = ap.parse_args()
    P = json.loads((a.run / "02-personalization.json").read_text())
    S, _, log = build(P, yaml.safe_load((a.run / "00-profile.yaml").read_text()), exclude=set(a.exclude))
    print(json.dumps(log, indent=2))
    return 0 if S else 1


if __name__ == "__main__":
    sys.exit(main())
