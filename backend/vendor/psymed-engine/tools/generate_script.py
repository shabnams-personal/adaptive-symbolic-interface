#!/usr/bin/env python3
"""Generate a run's script: writer -> critic -> (one revision) -> script.json.

Reads a run directory that already has Stages 1-3 (01-, 02-, 03- artifacts)
and the pinned settings in rules/generation.yaml. Writes:

  gen/round-1/  writer-prompt.md, writer-output.json, script.json,
                02-provenance.json, guard-report.json, critic-prompt.md, critique.json
  gen/round-2/  the same for the revision (only if the critic asked for one),
                plus a post-revision assessment (informational, not acted on)
  gen/cache/    every raw model response, keyed by request hash (for --replay)
  script.json, 02-provenance.json     the final round, at the run root
  generation-log.json                 pins, hashes, calls, verdicts, and what was used

Writer mode: assemble-and-smooth (see prompts/writer.assemble-and-smooth.v1.md).
The writer marks pause SLOTS; this tool fits the seconds so every phase lands
on the plan. A critic "pass" never overrides a failing deterministic check.

Usage:
    .venv/bin/python -I tools/generate_script.py <run-dir> [--display-id R013] [--label TEXT]
                                                [--replay] [--no-assess-final]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import yaml

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import banks as banklib  # noqa: E402
import llm  # noqa: E402
from common import active_constraints, model_for, procedure_facts, rel as common_rel, run_options  # noqa: E402
from check_script_timing import count_spoken_words, load_rate  # noqa: E402

AXES = ("orientation", "processing", "representation")
GEN_DATE = date.today().isoformat()   # on --replay, reset to the original run's date so outputs are byte-identical


def ly(p):
    return yaml.safe_load(Path(p).read_text())


def sha(s: str | bytes) -> str:
    return hashlib.sha256(s.encode() if isinstance(s, str) else s).hexdigest()[:16]


def rel(p: Path) -> str:
    return common_rel(p)


# ------------------------------------------------------------------ prompt blocks
class Ctx:
    def __init__(self, run: Path):
        self.run = run
        self.sel = json.loads((run / "01-template-selection.json").read_text())
        self.P = json.loads((run / "02-personalization.json").read_text())
        self.S = json.loads((run / "02-selection.json").read_text())
        self.profile = ly(run / "00-profile.yaml")
        self.gen = ly(REPO / "rules" / "generation.yaml")
        self.axes = ly(REPO / "taxonomy" / "dimensions.yaml")["axes"]
        self.phases = ly(REPO / "taxonomy" / "phases.yaml")["phases"]
        chosen = next(c for c in self.sel["candidates_considered"] if c["template_id"] == self.sel["selected_template"])
        self.tpl = ly(REPO / chosen["path"])
        self.rules = {r["id"]: r for r in ly(REPO / "rules" / "personalization.yaml")["rules"]}
        self.hard = active_constraints(ly(run / "00-profile.yaml"))   # general + this patient's screening
        self.bank_paths = banklib.for_selection(run / "02-selection.json")
        self.bank = banklib.load(self.bank_paths)["snippets"]
        self.order = [d["phase"] for d in self.P["durations"]]
        self.secs = {d["phase"]: d["final_s"] for d in self.P["durations"]}
        self.words = self.P["speech_budget"]["words_by_phase"]
        self.spw, self.max_pause = load_rate()
        self.intent = {p["code"]: p.get("intent", "") for p in (self.tpl or {}).get("phases", [])}

    def L(self, ax, v):
        return "-".join(w.capitalize() for w in self.axes[ax]["values"][v]["label"].split("-"))

    def name(self, ph):
        return self.phases[ph]["name"]

    # -- blocks
    def taxonomy(self):
        out = ["### Dimension definitions", ""]
        for ax in AXES:
            a = self.axes[ax]
            out += [f"**{ax.capitalize()}**: {a.get('core_question', a.get('definition', ''))}"]
            for v, d in a["values"].items():
                out.append(f"- **{self.L(ax, v)}** (`{v}`): {d.get('decision_rule', d.get('goal', ''))}"
                           + (f" Not this value if: {d['exclusion']}" if d.get("exclusion") else "")
                           + (f" {d['note']}" if d.get("note") else ""))
            if a.get("note"):
                out.append(f"- Note: {a['note']}")
            out.append("")
        rules = ly(REPO / "taxonomy" / "dimensions.yaml").get("coding_rules", {}).get("general", [])
        if rules:
            out += ["### How to apply them", ""] + [f"- {r['rule']}" + (f" Example: {r['example']}" if r.get("example") else "")
                                                    for r in rules]
        return "\n".join(out).strip()

    def hard_constraints(self):
        return "\n".join(f"- **{c['id']}**: {c['rule']}" for c in self.hard)

    def profile_block(self):
        psy = self.P["psychology"]
        pt = self.gen["plain_terms"]
        bits = [pt[a][psy[a]] for a in ("absorption", "anxiety", "autonomy", "dissociation") if pt.get(a, {}).get(psy.get(a))]
        out = [f"Absorption {psy['absorption']}, anxiety {psy['anxiety']}, autonomy need {psy['autonomy']}, "
               f"dissociation risk {psy.get('dissociation', 'low')}. In plain terms, this patient {', '.join(bits)}.", "",
               "Rules the planner applied for this patient:"]
        out += [f"- `{r['rule_id']}`: {self.rules[r['rule_id']]['effect']}" for r in self.P["rules_fired"]]
        out += ["", "Procedure: low-level laser therapy, about 20 minutes; the patient may feel mild warmth, tingling "
                "or pulsing at the treated area. The clinician may need to speak to or move the patient."]
        return "\n".join(out)

    def plan_block(self):
        out = []
        for i, ph in enumerate(self.order, 1):
            c = self.P["cells"][ph]
            tgt = " / ".join(self.L(a, c["target"][a]) for a in AXES)
            allowed = "; ".join(f"{a}: {', '.join(self.L(a, v) for v in c['allowed'][a]['values'])}"
                                + (f" (limited by {', '.join(c['allowed'][a]['by'])})" if c['allowed'][a]['by'] else "")
                                for a in AXES)
            pref = "; ".join(f"{a}: {', '.join(self.L(a, v) for v in c['prefer'][a]['values'])} "
                             f"(from {', '.join(c['prefer'][a]['by'])})" for a in AXES if c["prefer"][a]["values"])
            changes = "; ".join(f"{ch['axis']} {self.L(ch['axis'], ch['from'])} → {self.L(ch['axis'], ch['to'])} "
                                f"({', '.join(ch['by'] if isinstance(ch['by'], list) else [ch['by']])})"
                                for ch in c["target_changes"])
            out += [f"### {i}. {self.name(ph)} (`{ph}`): {self.secs[ph]} s, about {self.words[ph]} spoken words",
                    f"- Purpose: {self.intent.get(ph, '')}",
                    f"- Target: {tgt}",
                    f"- Allowed: {allowed}"]
            if pref:
                out.append(f"- Preferred (soft): {pref}")
            if changes:
                out.append(f"- Changed from the template's design: {changes}")
            out.append("")
        rules = ly(REPO / "taxonomy" / "dimensions.yaml").get("coding_rules", {}).get("general", [])
        if rules:
            out += ["### How to apply them", ""] + [f"- {r['rule']}" + (f" Example: {r['example']}" if r.get("example") else "")
                                                    for r in rules]
        return "\n".join(out).strip()

    def generation_notes(self):
        n = self.P.get("generation_notes") or []
        return "\n".join(f"- {x['text']} (`{x['rule_id']}`)" for x in n) or "None beyond the rules above."

    def shown_snippets(self, phases=None, cap=None):
        cap = cap or self.gen.get("max_snippets_per_phase", 30)
        shown = {}
        for c in self.S["cells"]:
            if phases and c["phase"] not in phases:
                continue
            el = sorted(c["eligible"], key=lambda e: (-len(e["matches_target_on"]), not e["preferred"], e["snippet_id"]))
            shown[c["phase"]] = (el[:cap], max(0, len(el) - cap))
        return shown

    def snippets_block(self, phases=None, cap=None):
        out = []
        for ph, (el, more) in self.shown_snippets(phases, cap).items():
            out += [f"### {self.name(ph)} (`{ph}`): {len(el)} eligible snippet(s)" + (f", {more} more not shown" if more else ""), ""]
            if not el:
                out += ["(none: anything this phase needs must be written new, with a reason)", ""]
            for e in el:
                s = self.bank[e["snippet_id"]]
                t = s.get("tags", {})
                src = s.get("source", {})
                origin = (f"Payne 2005, {t.get('method', '')}{' / ' + t['method_variant'] if t.get('method_variant') else ''}, "
                          f"p. {', '.join(src.get('book_pages', []))}" if src.get("book")
                          else f"source script {src.get('script', '?')}, technique {t.get('technique', '?')}")
                dims = " / ".join(self.L(a, e["dimensions"][a]) for a in AXES if e["dimensions"].get(a))
                out += [f"- `{e['snippet_id']}` · {origin} · {dims} · matches target on {len(e['matches_target_on'])}/3"
                        + (" · preferred" if e["preferred"] else "") + f" · {s.get('spoken_words')} words",
                        "  > " + spoken_text(s).replace("\n", "\n  > "), ""]
        return "\n".join(out).strip()


def spoken_text(s: dict) -> str:
    """A snippet's text without its stage directions (statements the coder marked as instructions to the practitioner)."""
    units = s.get("units") or []
    if not any(u.get("role") == "stage_direction" for u in units):
        return s["text"]
    return "".join(u["text"] for u in units if u.get("role") != "stage_direction").strip()


def fill(template_path: Path, values: dict) -> tuple[str, str]:
    t = template_path.read_text()
    body = t.split("<!-- SYSTEM -->", 1)[1]
    system, user = body.split("<!-- USER -->", 1)

    def sub(s):
        def rep(m):
            k = m.group(1)
            if k not in values:
                raise KeyError(f"{template_path.name}: no value for placeholder {{{{{k}}}}}")
            return values[k]
        return re.sub(r"\{\{(\w+)\}\}", rep, s).strip() + "\n"
    return sub(system), sub(user)


# ------------------------------------------------------------------ schemas
def writer_schema(ctx: Ctx) -> dict:
    s = lambda: {"type": "string"}  # noqa: E731
    obj = lambda props: {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}  # noqa: E731
    dims = obj({a: {"type": "string", "enum": list(ctx.axes[a]["values"])} for a in AXES})
    return obj({
        "passages": {"type": "array", "items": obj({
            "phase": {"type": "string", "enum": ctx.order},
            "segments": {"type": "array", "items": obj({"kind": {"type": "string", "enum": ["say", "beat", "settle"]},
                                                        "text": s()})},
            "dimensions": dims, "subjects": s(), "rationale": s(), "alternative_reading": s(), "reviewer_prompt": s(),
            "sources": {"type": "array", "items": obj({"snippet_id": s(),
                                                       "use_mode": {"type": "string", "enum": ["verbatim", "adapted", "inspired"]},
                                                       "note": s()})},
            "original_reason": s(),
            "departures": {"type": "array", "items": obj({"axis": {"type": "string", "enum": list(AXES)},
                                                          "actual": s(), "by": s(), "justification": s()})}})},
        "writer_notes": s()})


def bridges_schema(ctx: Ctx, ids: list) -> dict:
    s = lambda: {"type": "string"}  # noqa: E731
    obj = lambda props: {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}  # noqa: E731
    return obj({"bridges": {"type": "array", "items": obj({
        "bridge_id": {"type": "string", "enum": ids},
        "segments": {"type": "array", "items": obj({"kind": {"type": "string", "enum": ["say", "beat", "settle"]}, "text": s()})},
        "dimensions": obj({a: {"type": "string", "enum": list(ctx.axes[a]["values"])} for a in AXES}),
        "rationale": s(),
        "sources": {"type": "array", "items": obj({"snippet_id": s(),
                                                   "use_mode": {"type": "string", "enum": ["verbatim", "adapted", "inspired"]},
                                                   "note": s()})},
        "original_reason": s()})}})


def write_bridges(ctx: Ctx, R3: dict, S_final: dict, blocks: dict, model: tuple, cache: Path, replay: bool):
    """One writer call for the session's bridges (Stage 3 lists them); pauses fitted to each bridge's length.
    Returns (bridges for script.json, call meta, problems), or None when there are none to write."""
    want = R3.get("bridges") or []
    bcfg = ctx.gen.get("bridges") or {}
    if not want or not bcfg.get("enabled"):
        return None
    lab = lambda a, v: ctx.L(a, v)  # noqa: E731
    bb = []
    for b in want:
        bb += [f"### `{b['bridge_id']}`: {b['for']}", "", f"- Aim: {b['aim']}",
               "- Dimensions: " + " / ".join(lab(a, b["dimensions"][a]) for a in AXES),
               f"- Length: about {b['target_s']} seconds; word budget about {b['word_budget']} words", ""]
    first = {}
    for p in S_final["passages"]:
        first.setdefault(p["phase"], " ".join(x["say"] for x in p["segments"] if "say" in x))
    excerpt = "\n\n".join(f"{ctx.name(ph)}: {t}" for ph, t in first.items())
    sys_, user = fill(REPO / bcfg["template"], {**blocks, "script_excerpt": excerpt, "bridges_block": "\n".join(bb).strip(),
                                                 "snippets_block": ctx.snippets_block(bcfg.get("snippet_phases"), bcfg.get("snippets_per_phase"))})
    bdir = ctx.run / "gen" / "bridges"
    bdir.mkdir(parents=True, exist_ok=True)
    (bdir / "writer-prompt.md").write_text(f"# SYSTEM\n\n{sys_}\n# USER\n\n{user}")
    out, meta = llm.call(label="writer bridges", system=sys_, user=user, schema=bridges_schema(ctx, [b["bridge_id"] for b in want]),
                         effort=model[1], model_cfg=model[0], cache_dir=cache, replay=replay)
    (bdir / "writer-output.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    g = ctx.P.get("pacing") or ctx.gen["timing"]
    got, res, problems = {x["bridge_id"]: x for x in out["bridges"]}, [], []
    for b in want:
        x = got.get(b["bridge_id"])
        if not x:
            problems.append({"bridge": b["bridge_id"], "issue": "the writer returned no text for this bridge"})
            continue
        segs = [dict(z) for z in x["segments"] if z["kind"] != "say" or z["text"].strip()]
        if not segs or segs[-1]["kind"] != "settle":
            segs.append({"kind": "settle", "text": ""})
        spoken = round(count_spoken_words(" ".join(z["text"] for z in segs if z["kind"] == "say")) * ctx.spw)
        slots = [z for z in segs if z["kind"] != "say"]
        n_s = sum(z["kind"] == "settle" for z in slots)
        share = g["settle_share"] if len(slots) > n_s else 1.0
        items = [(*g["settle_s"], (b["target_s"] - spoken) * share / n_s) if z["kind"] == "settle"
                 else (*g["beat_s"], (b["target_s"] - spoken) * (1 - share) / max(len(slots) - n_s, 1)) for z in slots]
        lo, hi = sum(i[0] for i in items), sum(i[1] for i in items)
        want_s = min(max(b["target_s"] - spoken, lo), hi)
        if want_s != b["target_s"] - spoken:
            problems.append({"bridge": b["bridge_id"], "issue": f"pauses cannot make {b['target_s']} s; it runs "
                                                                f"{spoken + want_s} s"})
        for z, v in zip(slots, fit(items, want_s) or [round(i[2]) for i in items]):
            z["_s"] = v
        res.append({"bridge_id": b["bridge_id"], "for": b["for"], "aim": b["aim"], "used_by": b["used_by"],
                    "segments": [{"say": z["text"].strip()} if z["kind"] == "say" else {"pause_s": z["_s"]} for z in segs],
                    "dimensions": x["dimensions"], "target_dimensions": b["dimensions"], "rationale": x["rationale"],
                    "sources": x["sources"], "original_reason": x["original_reason"] if not x["sources"] else None})
    return res, meta, problems


def critic_schema(ctx: Ctx) -> dict:
    s = lambda: {"type": "string"}  # noqa: E731
    obj = lambda props: {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}  # noqa: E731
    return obj({
        "verdict": {"type": "string", "enum": ["pass", "revise"]},
        "summary": s(),
        "criteria": {"type": "array", "items": obj({
            "criterion": {"type": "string", "enum": ctx.gen["critic"]["criteria"]},
            "rating": {"type": "string", "enum": ["pass", "minor", "major"]},
            "findings": {"type": "array", "items": obj({"target": s(), "issue": s(), "requested_change": s()})}})}})


# ------------------------------------------------------------------ timing fit
def fit(items: list[tuple[float, float, float]], total: int) -> list[int] | None:
    """Integers within [lo, hi], near `ideal`, summing to `total`; None if infeasible."""
    lo_sum, hi_sum = sum(i[0] for i in items), sum(i[1] for i in items)
    if not items or total < lo_sum or total > hi_sum:
        return None
    x = [min(max(ideal, lo), hi) for lo, hi, ideal in items]
    for _ in range(50):                                   # water-fill the remainder within bounds
        diff = total - sum(x)
        if abs(diff) < 1e-9:
            break
        room = [(hi - v) if diff > 0 else (v - lo) for (lo, hi, _), v in zip(items, x)]
        if sum(room) <= 0:
            break
        x = [v + diff * r / sum(room) for v, r in zip(x, room)]
        x = [min(max(v, lo), hi) for (lo, hi, _), v in zip(items, x)]
    base = [int(v) for v in x]                            # largest-remainder rounding
    rem = total - sum(base)
    order = sorted(range(len(x)), key=lambda i: -(x[i] - base[i]))
    for i in order:
        if rem <= 0:
            break
        if base[i] + 1 <= items[i][1]:
            base[i] += 1
            rem -= 1
    while rem > 0:            # further passes: with fractional limits one second per pause can fall short
        movable = [i for i in order if base[i] + 1 <= items[i][1]]
        if not movable:
            break
        for i in movable:
            if rem <= 0:
                break
            base[i] += 1
            rem -= 1
    return base if sum(base) == total else None


def to_script(ctx: Ctx, out: dict, display_id: str, label: str | None) -> tuple[dict, dict, list]:
    """Writer JSON -> script.json + provenance, with pauses fitted per phase."""
    g = ctx.P.get("pacing") or ctx.gen["timing"]          # this case's pause ranges (Stage 2 pacing)
    passages = out["passages"]
    problems = []
    for ph in ctx.order:
        ps = [p for p in passages if p["phase"] == ph]
        if not ps:
            problems.append({"phase": ph, "issue": "phase has no passages"})
            continue
        spoken = sum(round(count_spoken_words(" ".join(s["text"] for s in p["segments"] if s["kind"] == "say")) * ctx.spw)
                     for p in ps)
        for p in ps:                                    # every passage ends on a settle
            if not p["segments"] or p["segments"][-1]["kind"] != "settle":
                p["segments"].append({"kind": "settle", "text": ""})
        slots = [s for p in ps for s in p["segments"] if s["kind"] != "say"]
        budget = ctx.secs[ph] - spoken
        n_s = sum(s["kind"] == "settle" for s in slots)
        n_b = len(slots) - n_s
        share = g["settle_share"] if n_b else 1.0
        items = [(*g["settle_s"], budget * share / n_s) if s["kind"] == "settle"
                 else (*g["beat_s"], budget * (1 - share) / max(n_b, 1)) for s in slots]
        seconds = fit(items, budget)
        if seconds is None:
            lo, hi = sum(i[0] for i in items), sum(i[1] for i in items)
            near = lo if budget < lo else hi
            seconds = fit(items, near) or [round(i[2]) for i in items]
            delta_words = round((budget - near) / ctx.spw)
            problems.append({"phase": ph, "issue": (f"pause time {budget} s cannot be fitted to {len(slots)} pause slots "
                                                    f"(possible {lo}-{hi} s); the phase will run "
                                                    f"{'over' if budget < lo else 'short'} by {abs(budget - near)} s"),
                             "fix": f"{'remove' if delta_words < 0 else 'add'} about {abs(delta_words)} spoken words, "
                                    "or change the number of pause slots"})
        for s, v in zip(slots, seconds):
            s["_s"] = v
    S, prov_passages = [], []
    n = 0
    for p in sorted(passages, key=lambda p: ctx.order.index(p["phase"])):
        n += 1
        pid = f"{display_id}_B{n:03d}"
        segs = [{"say": s["text"].strip()} if s["kind"] == "say" else {"pause_s": s.get("_s", 10)}
                for s in p["segments"] if s["kind"] != "say" or s["text"].strip()]
        tgt = ctx.P["cells"][p["phase"]]["target"]
        hl = [a for a in AXES if p["dimensions"][a] != tgt[a]]
        S.append({"passage_id": pid, "order": n, "phase": p["phase"], "segments": segs,
                  "dimensions": p["dimensions"], "highlight": hl, "subjects": p["subjects"],
                  "generated_by": f"Writer agent ({ctx.gen['writer']['mode']}), {ctx.gen['model']['id']}",
                  "rationale": p["rationale"], "alternative_reading": p["alternative_reading"] or None,
                  "reviewer_prompt": p["reviewer_prompt"] or None, "reviewer_comments": None,
                  "review_status": "not_reviewed"})
        rec = {"passage_id": pid, "phase": p["phase"],
               "text": " ".join(s["say"] for s in segs if "say" in s), "dimensions": p["dimensions"],
               "sources": [{"snippet_id": x["snippet_id"], "use_mode": x["use_mode"], "note": x["note"]} for x in p["sources"]]}
        if not p["sources"]:
            rec["use_mode"] = "original"
            rec["original_reason"] = p["original_reason"] or "(no reason given)"
        if p["departures"]:
            rec["deviation_from_target"] = [{"axis": d["axis"], "target": tgt[d["axis"]], "actual": d["actual"],
                                             "by": d["by"], "justification": d["justification"]} for d in p["departures"]]
        prov_passages.append(rec)
    return S, prov_passages, problems


def script_doc(ctx: Ctx, passages: list, prov: list, display_id: str, label: str | None) -> dict:
    psy = ctx.P["psychology"]
    pt = ctx.gen["plain_terms"]
    bits = [pt[a][psy[a]] for a in ("absorption", "anxiety", "autonomy", "dissociation") if pt.get(a, {}).get(psy.get(a))]
    plain = bits[0][0].upper() + ", ".join(bits)[1:] if bits else ""
    strongest = [min([s["use_mode"] for s in r["sources"]] or ["original"],
                     key=["verbatim", "adapted", "inspired", "original"].index) for r in prov]
    book = sum(any(ctx.bank.get(s["snippet_id"], {}).get("source", {}).get("book") for s in r["sources"]) for r in prov)
    n_ins, n_orig = strongest.count("inspired"), strongest.count("original")
    note = (f"**How this script was made:** assembled from stored passages wherever possible. "
            f"{strongest.count('verbatim') + strongest.count('adapted')} of {len(prov)} passages use stored passages "
            f"word for word or lightly adapted, {n_ins} {'takes' if n_ins == 1 else 'take'} only the idea, and "
            f"{n_orig} {'was' if n_orig == 1 else 'were'} written new where nothing suitable was stored.")
    if book:
        note += (f" {book} {'passage draws' if book == 1 else 'passages draw'} on Payne, *Relaxation Techniques* (2005); "
                 "the classification of those stored passages is itself out for your review.")
    proc = procedure_facts(ctx.sel["context"])
    return {"artifact": "script", "stage": 2, "script_version": "v1", "generated": GEN_DATE,
            "generated_by": f"writer agent ({ctx.gen['writer']['mode']}) with critic review; see generation-log.json",
            "case": {"case_id": ctx.run.name, "display_id": display_id, "label": label},
            "profile": psy, "procedure_min": int(proc["duration_min"]), "target_s": ctx.P["session_s"],
            "inputs": {"personalization": rel(ctx.run / "02-personalization.json"),
                       "selection": rel(ctx.run / "02-selection.json"), "banks": ctx.bank_paths},
            "generation_policy": "Assemble and smooth: each passage is built from the phase's eligible snippets, verbatim "
                                 "where they fit and minimally adapted otherwise; new text only where none fits. Passages "
                                 "follow each phase's target dimensions; departures are declared in provenance.",
            "formats": {"header_rows.value": "markdown", "notes": "markdown", "rationale": "markdown",
                        "alternative_reading": "markdown", "subjects": "plain", "segments.say": "plain"},
            "header_rows": [
                {"label": "Patient profile", "computed": "profile"},
                {"label": "In plain terms", "value": plain},
                {"label": "Procedure", "value": f"Low-level laser therapy, {int(proc['duration_min'])} minutes; mild warmth, tingling, pulsing"},
                {"label": "Length", "computed": "length"},
                {"label": "Delivery rate", "computed": "delivery_rate"},
                {"label": "Generated", "value": f"{GEN_DATE} · writer and critic agents, assemble-and-smooth · not yet reviewed"},
                {"label": "Taxonomy / rules", "value": "Taxonomy v2 · Personalization rules v3.1 · Timing v1 · Template pain-clinic-lllt v2"}],
            "notes": {"before_script": note, "after_totals": None},
            "passages": passages}


def write_round(ctx: Ctx, rdir: Path, out: dict, display_id: str, label: str | None):
    rdir.mkdir(parents=True, exist_ok=True)
    (rdir / "writer-output.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    passages, prov_p, problems = to_script(ctx, json.loads(json.dumps(out)), display_id, label)
    S = script_doc(ctx, passages, prov_p, display_id, label)
    (rdir / "script.json").write_text(json.dumps(S, indent=2, ensure_ascii=False) + "\n")
    prov = {"artifact": "02-provenance", "stage": 2, "provenance_version": "v1", "generated": GEN_DATE,
            "authored_by": f"writer agent ({ctx.gen['writer']['mode']}), recorded with each passage",
            "reconstructed": False, "covers_whole_script": True, "scope": f"Every passage of {display_id}.",
            "inputs": {"selection": rel(ctx.run / "02-selection.json"),
                       "personalization": rel(ctx.run / "02-personalization.json"),
                       "script": rel(rdir / "script.json")},
            "passages": prov_p}
    (rdir / "02-provenance.json").write_text(json.dumps(prov, indent=2, ensure_ascii=False) + "\n")
    g = subprocess.run([sys.executable, "-I", str(TOOLS / "check_run.py"), str(ctx.run), "--draft", str(rdir)],
                       capture_output=True, text=True)
    G = json.loads((rdir / "guard-report.json").read_text())
    return S, prov, G, problems


def guard_block(G: dict, problems: list) -> str:
    out = [f"Summary: {G['summary']}", ""]
    out += [f"- {c['check_id']} {c['check']}: **{c['status']}**. {c['detail']}" for c in G["checks"]]
    if problems:
        out += ["", "Timing fit problems:"] + [f"- {p['phase']}: {p['issue']}" + (f". Fix: {p['fix']}" if p.get("fix") else "")
                                                for p in problems]
    return "\n".join(out)


def draft_block(ctx: Ctx, S: dict, prov: dict) -> str:
    pv = {p["passage_id"]: p for p in prov["passages"]}
    out = []
    for p in S["passages"]:
        text = " ".join(s["say"] if "say" in s else f"[pause {s['pause_s']} s]" for s in p["segments"])
        r = pv[p["passage_id"]]
        out += [f"### {p['passage_id']} · {ctx.name(p['phase'])} (`{p['phase']}`)",
                f"Dimensions: {' / '.join(ctx.L(a, p['dimensions'][a]) for a in AXES)}",
                f"Text: {text}",
                f"Rationale: {p['rationale']}"]
        if p.get("alternative_reading"):
            out.append(f"Alternative reading: {p['alternative_reading']}")
        for d in r.get("deviation_from_target", []):
            out.append(f"Declared departure: {d['axis']} {d['target']} → {d['actual']} by {d['by']}: {d['justification']}")
        if r["sources"]:
            for s in r["sources"]:
                out.append(f"Source `{s['snippet_id']}` ({s['use_mode']}): {s['note']}")
                out.append("  stored text: " + ctx.bank.get(s["snippet_id"], {}).get("text", "?").replace("\n", " "))
        else:
            out.append(f"Original. Reason: {r.get('original_reason')}")
        out.append("")
    return "\n".join(out).strip()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("--display-id")
    ap.add_argument("--label")
    ap.add_argument("--replay", action="store_true")
    ap.add_argument("--no-assess-final", action="store_true")
    args = ap.parse_args()
    run = args.run.resolve()
    global GEN_DATE
    if args.replay and (run / "generation-log.json").exists():
        GEN_DATE = json.loads((run / "generation-log.json").read_text())["generated"]
    ctx = Ctx(run)
    gen = ctx.gen
    opts = run_options(run)
    display = args.display_id or opts.get("case_id") or run.name.split("-")[0]
    args.label = args.label or opts.get("label")
    cache = run / "gen" / "cache"
    (wm, we), (cm, ce) = model_for(gen["model"], opts, "writer"), model_for(gen["model"], opts, "critic")
    calls, rounds = [], []

    blocks = {"taxonomy": ctx.taxonomy(), "hard_constraints": ctx.hard_constraints(),
              "profile_block": ctx.profile_block(), "plan_block": ctx.plan_block(),
              "generation_notes": ctx.generation_notes(), "snippets_block": ctx.snippets_block(),
              "dimension_policy": gen["writer"]["dimension_policy_text"][gen["writer"]["dimension_policy"]].rstrip("\n")}
    w_sys, w_user = fill(REPO / gen["writer"]["template"], blocks)
    r1 = run / "gen" / "round-1"
    r1.mkdir(parents=True, exist_ok=True)
    (r1 / "writer-prompt.md").write_text(f"# SYSTEM\n\n{w_sys}\n# USER\n\n{w_user}")
    out1, m = llm.call(label="writer round 1", system=w_sys, user=w_user, schema=writer_schema(ctx),
                       effort=we, model_cfg=wm, cache_dir=cache, replay=args.replay)
    calls.append(m)
    S1, prov1, G1, prob1 = write_round(ctx, r1, out1, display, args.label)

    c_sys, c_user = fill(REPO / gen["critic"]["template"],
                         {**blocks, "guard_block": guard_block(G1, prob1), "draft_block": draft_block(ctx, S1, prov1)})
    (r1 / "critic-prompt.md").write_text(f"# SYSTEM\n\n{c_sys}\n# USER\n\n{c_user}")
    crit1, m = llm.call(label="critic round 1", system=c_sys, user=c_user, schema=critic_schema(ctx),
                        effort=ce, model_cfg=cm, cache_dir=cache, replay=args.replay)
    calls.append(m)
    forced = crit1["verdict"] == "pass" and (G1["summary"]["fail"] > 0 or bool(prob1))
    verdict1 = "revise" if forced else crit1["verdict"]
    (r1 / "critique.json").write_text(json.dumps({**crit1, "effective_verdict": verdict1,
                                                  "overridden_by_checks": forced}, indent=2, ensure_ascii=False) + "\n")
    rounds.append({"round": 1, "guard_summary": G1["summary"], "timing_problems": prob1,
                   "critic_verdict": crit1["verdict"], "effective_verdict": verdict1,
                   "ratings": {c["criterion"]: c["rating"] for c in crit1["criteria"]}})

    final_dir, S_final, prov_final, G_final = r1, S1, prov1, G1
    if verdict1 == "revise" and gen["rounds"]["max_revisions"] >= 1:
        r2 = run / "gen" / "round-2"
        r2.mkdir(parents=True, exist_ok=True)
        v_sys, v_user = fill(REPO / gen["writer"]["revise_template"], {
            "writer_system": w_sys.strip(), "writer_user": w_user.strip(),
            "draft_json": "```json\n" + json.dumps(out1, indent=1, ensure_ascii=False) + "\n```",
            "guard_block": guard_block(G1, prob1),
            "critique_json": "```json\n" + json.dumps(crit1, indent=1, ensure_ascii=False) + "\n```"})
        (r2 / "writer-prompt.md").write_text(f"# SYSTEM\n\n{v_sys}\n# USER\n\n{v_user}")
        out2, m = llm.call(label="writer round 2 (revision)", system=v_sys, user=v_user, schema=writer_schema(ctx),
                           effort=we, model_cfg=wm, cache_dir=cache, replay=args.replay)
        calls.append(m)
        S2, prov2, G2, prob2 = write_round(ctx, r2, out2, display, args.label)
        final_dir, S_final, prov_final, G_final = r2, S2, prov2, G2
        rnd = {"round": 2, "guard_summary": G2["summary"], "timing_problems": prob2}
        if not args.no_assess_final:
            a_sys, a_user = fill(REPO / gen["critic"]["template"],
                                 {**blocks, "guard_block": guard_block(G2, prob2), "draft_block": draft_block(ctx, S2, prov2)})
            (r2 / "critic-prompt.md").write_text(f"# SYSTEM\n\n{a_sys}\n# USER\n\n{a_user}")
            crit2, m = llm.call(label="post-revision assessment", system=a_sys, user=a_user, schema=critic_schema(ctx),
                                effort=ce, model_cfg=cm, cache_dir=cache, replay=args.replay)
            calls.append(m)
            (r2 / "critique.json").write_text(json.dumps({**crit2, "note": "post-revision assessment: informational, "
                                                          "not acted on (one revision round)"}, indent=2, ensure_ascii=False) + "\n")
            rnd.update(critic_verdict=crit2["verdict"], ratings={c["criterion"]: c["rating"] for c in crit2["criteria"]},
                       note="informational; not acted on")
        rounds.append(rnd)

    # final outputs at the run root
    S_final = json.loads((final_dir / "script.json").read_text())
    open_major = []
    last = final_dir / "critique.json"
    if final_dir.name != "round-1" and last.exists():   # post-revision assessment: surface what is still open
        for cr in json.loads(last.read_text())["criteria"]:
            open_major += [(cr["criterion"], f) for f in cr["findings"] if cr["rating"] == "major"]
    by_pid = {p["passage_id"]: p for p in S_final["passages"]}
    for crit, f in open_major:
        msg = (f"Automated review, still open after one revision ({crit.replace('_', ' ')}): {f['issue']} "
               f"Suggested: {f['requested_change']}")
        if f["target"] in by_pid:
            p = by_pid[f["target"]]
            p["reviewer_prompt"] = (p["reviewer_prompt"] + " " if p.get("reviewer_prompt") else "") + msg
        else:
            S_final["notes"]["before_script"] += f"\n\n**{msg}**"
    if open_major:
        n = len(open_major)
        S_final["notes"]["before_script"] += (f"\n\n**Automated review left {n} serious {'finding' if n == 1 else 'findings'} "
                                              f"open after its one revision round; see the flagged "
                                              f"{'passage' if n == 1 else 'passages'}.**")
    R3_p = run / "03-adaptation-rules.json"
    br = write_bridges(ctx, json.loads(R3_p.read_text()) if R3_p.exists() else {}, S_final, blocks, (wm, we),
                       cache, args.replay)
    bridge_problems = []
    if br:
        S_final["bridges"], m, bridge_problems = br
        calls.append(m)
    prov_final = json.loads((final_dir / "02-provenance.json").read_text())
    prov_final["inputs"]["script"] = rel(run / "script.json")
    (run / "script.json").write_text(json.dumps(S_final, indent=2, ensure_ascii=False) + "\n")
    (run / "02-provenance.json").write_text(json.dumps(prov_final, indent=2, ensure_ascii=False) + "\n")

    hashes = {n: sha((run / n).read_bytes()) for n in ("00-profile.yaml", "01-template-selection.json",
                                                         "02-personalization.json", "02-selection.json",
                                                         "03-adaptation-rules.json") if (run / n).exists()}
    hashes.update({b: sha((REPO / b).read_bytes()) for b in ctx.bank_paths})
    hashes.update({f: sha((REPO / f).read_bytes()) for f in ("taxonomy/dimensions.yaml", "taxonomy/phases.yaml",
                                                              "rules/hard-constraints.yaml")})
    templates = {k: {"path": gen[sec][k2], "sha": sha((REPO / gen[sec][k2]).read_bytes())}
                 for k, sec, k2 in (("writer", "writer", "template"), ("revise", "writer", "revise_template"),
                                    ("critic", "critic", "template"))}
    if gen.get("bridges", {}).get("enabled"):
        templates["bridges"] = {"path": gen["bridges"]["template"], "sha": sha((REPO / gen["bridges"]["template"]).read_bytes())}
    log = {"artifact": "generation-log", "generated": GEN_DATE,
           "generation_version": gen["generation_version"], "writer_mode": gen["writer"]["mode"], "dimension_policy": gen["writer"]["dimension_policy"],
           "model": {k: wm.get(k) for k in ("provider", "id", "effort", "max_tokens", "refusal_fallback")},
           **({"critic_model": {k: cm.get(k) for k in ("provider", "id", "effort", "max_tokens", "refusal_fallback")}}
              if cm != wm else {}),
           "reproducibility": "No temperature or seed exists for this model. A fresh run is a draw from the pinned "
                              "process below; `--replay` rebuilds this run byte-for-byte from gen/cache.",
           "templates": templates, "input_hashes": hashes, "config_sha": sha((REPO / "rules" / "generation.yaml").read_bytes()),
           "banks": ctx.bank_paths, "snippets_shown": {ph: [e["snippet_id"] for e in el] for ph, (el, _) in ctx.shown_snippets().items()},
           "calls": calls, "rounds": rounds, "final_round": int(final_dir.name.split("-")[1]),
           "open_major_findings": [{"criterion": c, **f} for c, f in open_major],
           **({"bridges": {"written": len(S_final.get("bridges") or []), "problems": bridge_problems}} if br else {})}
    (run / "generation-log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False) + "\n")
    tok = sum(c["usage"]["input_tokens"] + c["usage"]["output_tokens"] for c in calls if c.get("usage"))
    print(f"ok: {len(calls)} call(s) ({sum(c.get('from_cache', False) for c in calls)} from cache) · "
          f"round 1 critic {rounds[0]['critic_verdict']} -> {rounds[0]['effective_verdict']} · final round {log['final_round']} · "
          f"guards {G_final['summary']} · {tok} tokens")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
