#!/usr/bin/env python3
"""Standard mode: code assembles the script from the bank, one model call smooths it, one short
model call checks its meaning for safety. No loop and no critic (plan/STANDARD-MODE.md).

This module holds the parts:
  assemble(ctx)           code: a draft per phase from the eligible passages, near each phase's word budget
  smooth_prompt(...)      the smoothing call's prompt and schema (prompts/writer.smooth.v1.md)
  safety_prompt(...)      the safety check's prompt and schema (prompts/safety.check.v1.md)
  overlap(a, b)           code: how much of the draft survived, for honest use modes

Assembly rules (all deterministic):
  - candidates per phase in the plan's own ranking: target match, then preferred, then id;
  - coherence: in the immersive phases (ABS, PRO, TRN) a passage from the same source as the
    first one chosen there ranks ahead of others (one scene, not three);
  - a passage is used once in the whole script;
  - book passages are trimmed at coded segment boundaries to fit the remaining budget, and
    stage directions are never included;
  - a phase stops at about 90% of its word budget or three passages; below 60%, a gap is marked
    for the smoothing call to fill, with the phase's aim.
"""
from __future__ import annotations

import difflib
import re
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
sys.path.insert(0, str(TOOLS))

AXES = ("orientation", "processing", "representation")
IMMERSIVE = ("ABS", "PRO", "TRN")


def words(t: str) -> int:
    return len(t.split())


def source_key(s: dict) -> str:
    src = s.get("source", {})
    return src.get("script") or src.get("chapter") or s["id"]


def spoken_segments(s: dict) -> list[str]:
    """A passage as its coded segments, in order (stage directions dropped); a passage without
    units is one segment."""
    units = [u for u in s.get("units") or [] if u.get("role") != "stage_direction"]
    if not units:
        return [" ".join(s["text"].split())]
    segs, cur, last = [], [], None
    for u in units:
        if last is not None and u.get("segment") != last:
            segs.append(" ".join(" ".join(cur).split()))
            cur = []
        cur.append(u["text"])
        last = u.get("segment")
    segs.append(" ".join(" ".join(cur).split()))
    return [x for x in segs if x]


def jaccard(a: str, b: str) -> float:
    x, y = set(re.findall(r"[a-z']+", a.lower())), set(re.findall(r"[a-z']+", b.lower()))
    return len(x & y) / max(1, len(x | y))


def suitable(s: dict, avoid: list[str]) -> bool:
    t = " ".join(spoken_segments(s)).lower()
    return not any(a.lower() in t for a in avoid)


def assemble(ctx, stop_at: float = 0.9, gap_below: float = 0.6) -> list[dict]:
    cfg = ctx.gen.get("standard") or {}
    avoid, seed_first = cfg.get("avoid_in_assembly", []), cfg.get("prefer_seed_bank", True)
    max_passages = cfg.get("max_passages_per_phase", 3)
    used, anchor, draft = set(), None, []
    for c in ctx.S["cells"]:
        ph, budget = c["phase"], ctx.words[c["phase"]]
        ranked = sorted((e for e in c["eligible"] if suitable(ctx.bank[e["snippet_id"]], avoid)),
                        key=lambda e: (-len(e["matches_target_on"]), not e["preferred"],
                                       seed_first and bool(ctx.bank[e["snippet_id"]].get("source", {}).get("book")),
                                       e["snippet_id"]))
        if ph in IMMERSIVE and anchor:
            ranked.sort(key=lambda e: source_key(ctx.bank[e["snippet_id"]]) != anchor)   # stable: keeps the ranking
        got, n = [], 0
        cap = max_passages + (1 if budget > 180 else 0)          # as the writer prompt: 4 above 180 words
        for e in ranked:
            if e["snippet_id"] in used or len(got) == cap or n >= stop_at * budget:
                continue
            s = ctx.bank[e["snippet_id"]]
            if any(jaccard(" ".join(spoken_segments(s)), x["text"]) > 0.4 for x in got):
                continue                                            # largely repeats a passage already chosen
            take = []
            for seg in spoken_segments(s):
                if n + words(" ".join(take + [seg])) > budget:
                    break
                take.append(seg)
            if not take:
                continue
            text = " ".join(take)
            got.append({"phase": ph, "source_id": s["id"], "text": text, "words": words(text),
                        "trimmed": len(take) < len(spoken_segments(s)), "gap": False})
            used.add(s["id"])
            n += words(text)
            if ph in IMMERSIVE and anchor is None:
                anchor = source_key(s)
        if n < gap_below * budget:
            got.append({"phase": ph, "source_id": "", "text": "", "words": budget - n, "gap": True,
                        "aim": ctx.intent.get(ph, "")})
        draft += got
    return draft


def draft_block(ctx, draft: list[dict]) -> str:
    out, last = [], None
    for i, d in enumerate(draft, 1):
        if d["phase"] != last:
            c = ctx.P["cells"][d["phase"]]
            out += ["", f"### {ctx.name(d['phase'])} (`{d['phase']}`): about {ctx.words[d['phase']]} words in all · target "
                    + " / ".join(ctx.L(a, c["target"][a]) for a in AXES)
                    + " · allowed " + "; ".join(f"{a} {', '.join(ctx.L(a, v) for v in c['allowed'][a]['values'])}" for a in AXES)]
            last = d["phase"]
        if d["gap"]:
            out.append(f"{i}. [GAP: write about {d['words']} words that do this: {d['aim']}]")
        else:
            out.append(f"{i}. [source {d['source_id']} · {d['words']} words] {d['text']}")
    return "\n".join(out).strip()


PARTS = (("ENG", "GND"), ("ABS",), ("PRO",), ("TRN",), ("ENC", "REI"))   # small parts: a large one drops phases


def parts(draft: list[dict]) -> list[tuple[list[dict], str, str]]:
    """The draft in parts (opening, each immersive phase, closing), each with read-only context: the last
    sentence before it and the first sentence after it."""
    out = []
    for k, phs in enumerate(PARTS):
        own = [d for d in draft if d["phase"] in phs]
        before = [d for d in draft if d["phase"] in sum(PARTS[:k], ()) and not d["gap"]]
        after = [d for d in draft if d["phase"] in sum(PARTS[k + 1:], ()) and not d["gap"]]
        b = split_sentences(before[-1]["text"])[-1] if before else ""
        a = split_sentences(after[0]["text"])[0] if after else ""
        if own:
            out.append((own, b, a))
    return out


def balance_slots(passages: list, secs: dict, spw: float, g: dict) -> None:
    """Make each phase's pause slots able to absorb its pause time: split sentences with a short
    pause (beat) until the slots' maximum covers the time, or drop beats while their minimum exceeds it."""
    for ph, total in secs.items():
        ps = [p for p in passages if p["phase"] == ph]
        if not ps:
            continue
        for p in ps:
            if not p["segments"] or p["segments"][-1]["kind"] != "settle":
                p["segments"].append({"kind": "settle", "text": ""})
        spoken = sum(round(words(" ".join(x["text"] for x in p["segments"] if x["kind"] == "say")) * spw) for p in ps)
        budget = total - spoken

        def span():
            n_s = sum(x["kind"] == "settle" for p in ps for x in p["segments"])
            n_b = sum(x["kind"] == "beat" for p in ps for x in p["segments"])
            return n_s * g["settle_s"][0] + n_b * g["beat_s"][0], n_s * g["settle_s"][1] + n_b * g["beat_s"][1]
        while span()[1] < 1.1 * budget:                     # slack: pauses are whole seconds
            done = False
            for p in ps:
                for i, x in enumerate(p["segments"]):
                    sents = split_sentences(x["text"]) if x["kind"] == "say" else []
                    if len(sents) > 1:
                        p["segments"][i:i + 1] = [{"kind": "say", "text": sents[0]}, {"kind": "beat", "text": ""},
                                                  {"kind": "say", "text": " ".join(sents[1:])}]
                        done = True
                        break
                if done:
                    break
            if not done:                                   # no sentence left to split: a beat between two spoken segments
                for p in ps:
                    segs = p["segments"]
                    i = next((j for j in range(len(segs) - 1) if segs[j]["kind"] == "say" and segs[j + 1]["kind"] == "say"), None)
                    if i is not None:
                        segs.insert(i + 1, {"kind": "beat", "text": ""})
                        done = True
                        break
            if not done:                                   # still short: split a passage at a beat (adds a long pause)
                for p in ps:
                    segs = p["segments"]
                    j = next((j for j, x in enumerate(segs) if x["kind"] == "beat"), None)
                    if j is not None:
                        second = {**p, "segments": segs[j + 1:]}
                        p["segments"] = segs[:j] + [{"kind": "settle", "text": ""}]
                        passages.insert(passages.index(p) + 1, second)
                        ps.insert(ps.index(p) + 1, second)
                        done = True
                        break
            if not done:
                return                                     # the timing check will say so
        while span()[0] > 0.9 * budget:
            hit = next(((p, i) for p in ps for i, x in enumerate(p["segments"]) if x["kind"] == "beat"), None)
            if not hit:
                return
            del hit[0]["segments"][hit[1]]


def library_bridges(ctx) -> list:
    """Bridges from a stored script for the same template and absorption band (the bridge that depends
    on the profile depends on absorption); none if the library has no such entry."""
    import json
    import library  # noqa: E402
    psy = ctx.P["psychology"]
    from common import run_options  # noqa: E402
    strict = library.require_approved(run_options(ctx.run))
    for e in library.load_index(library.root()):
        if e["template"] == ctx.P["template_id"] and e["profile"].get("absorption") == psy.get("absorption") \
                and library.servable(e, strict):
            S = json.loads((library.root() / e["signature"] / e["entry_id"] / "script.json").read_text())
            if S.get("bridges"):
                return S["bridges"]
    return []


def safety_rules(constraints: list[dict]) -> str:
    """The hard constraints that concern safety (not style), for the safety check."""
    return "\n".join(f"- **{c['id']}**: {c['rule']}" for c in constraints if not c["id"].startswith("style."))


def safety_request(gen: dict, constraints: list[dict], passages: list[tuple[str, str]]) -> tuple[str, str]:
    """The safety check's (system, user) text: `passages` are (phase, spoken text), numbered from 1.
    Shared by standard mode and tools/eval_safety.py, so a model is validated on the exact request."""
    import generate_script as g  # noqa: E402
    block = "\n".join(f"{i}. ({ph}) {t}" for i, (ph, t) in enumerate(passages, 1))
    tpl = REPO / (gen.get("standard") or {}).get("safety_template", "prompts/safety.check.v1.md")
    return g.fill(tpl, {"hard_constraints": safety_rules(constraints), "script_block": block})


def safety_model(gen: dict, options: dict) -> tuple[dict, str]:
    """The safety check's model: rules/generation.yaml `standard.safety_model` over the engine model,
    then 00-run.yaml `model` (every call of the run), then `agents.safety` (this check only).
    A provider change keeps only the generic settings (common.model_for)."""
    from common import model_for  # noqa: E402
    base = {**gen["model"], **((gen.get("standard") or {}).get("safety_model") or {})}
    cfg, effort = model_for(base, options, "safety")
    return cfg, effort or "low"


def check_script(gen: dict, constraints: list[dict], S: dict, model: dict, effort: str, cache: Path,
                 replay: bool = False, label: str = "safety check") -> tuple[list[dict], dict]:
    """The safety check on a finished script (its passages, then its bridges): (violations, call meta)."""
    import llm  # noqa: E402
    ss, us = safety_request(gen, constraints, [(p.get("phase") or f"bridge {p.get('bridge_id', '')}".strip(),
                                                " ".join(x["say"] for x in p["segments"] if "say" in x))
                                               for p in S["passages"] + (S.get("bridges") or [])])
    data, meta = llm.call(label=label, system=ss, user=us, schema=safety_schema(), effort=effort,
                          model_cfg=model, cache_dir=cache, replay=replay)
    return data["violations"], meta


def safety_schema() -> dict:
    s = {"type": "string"}
    item = {"type": "object", "properties": {"passage": {"type": "integer"}, "rule": s, "quote": s, "why": s},
            "required": ["passage", "rule", "quote", "why"], "additionalProperties": False}
    return {"type": "object", "properties": {"violations": {"type": "array", "items": item}},
            "required": ["violations"], "additionalProperties": False}


def schemas(ctx) -> tuple[dict, dict]:
    s = lambda: {"type": "string"}  # noqa: E731
    obj = lambda p: {"type": "object", "properties": p, "required": list(p), "additionalProperties": False}  # noqa: E731
    smooth = obj({"passages": {"type": "array", "items": obj({
        "phase": {"type": "string", "enum": ctx.order}, "source_id": s(),
        "segments": {"type": "array", "items": obj({"kind": {"type": "string", "enum": ["say", "beat", "settle"]}, "text": s()})},
        "dimensions": obj({a: {"type": "string", "enum": list(ctx.axes[a]["values"])} for a in AXES})})}})
    return smooth, safety_schema()


def overlap(a: str, b: str) -> float:
    """Share of the draft's words that survive, in order (0..1)."""
    x, y = a.lower().split(), b.lower().split()
    if not x:
        return 0.0
    m = difflib.SequenceMatcher(None, x, y, autojunk=False)
    return sum(bl.size for bl in m.get_matching_blocks()) / len(x)


def use_mode(o: float, src: str = "", said: str = "") -> str:
    """verbatim only when the source text appears unchanged (as provenance validation requires)."""
    if src and " ".join(src.split()) in " ".join(said.split()):
        return "verbatim"
    return "adapted" if o >= 0.6 else "inspired"


def compact_taxonomy(ctx) -> str:
    out = []
    for a in AXES:
        out.append(f"**{a.capitalize()}**: " + "; ".join(
            f"{ctx.L(a, v)} = {d.get('goal', '')}" for v, d in ctx.axes[a]["values"].items()))
    return "\n".join(out)


def split_sentences(t: str) -> list[str]:
    return [x for x in re.split(r"(?<=[.?!…])\s+", t.strip()) if x]


# ------------------------------------------------------------------ the standard-mode run
def generate(run: Path, display: str, label: str | None, replay: bool = False) -> dict:
    """Assemble, smooth (three parallel calls), write bridges (in parallel), check safety, then
    hand back what generate_script's finishing steps need. Returns a result dict:
      {"ok": bool, "why": str, "S": script.json, "prov": 02-provenance.json, "timings": {...}, "calls": [...]}"""
    import json
    import time
    from concurrent.futures import ThreadPoolExecutor
    import generate_script as g  # noqa: E402
    import llm  # noqa: E402
    from common import model_for, run_options  # noqa: E402

    T, calls, retries = {}, [], []
    t0 = time.time()
    ctx = g.Ctx(run)
    gen = ctx.gen
    cfg = gen.get("standard") or {}
    model, effort = model_for({**gen["model"], **(cfg.get("model") or {})}, run_options(run), "writer")
    draft = assemble(ctx)
    T["assemble_s"] = round(time.time() - t0, 2)
    sm, sf = schemas(ctx)
    common = {"taxonomy": compact_taxonomy(ctx), "hard_constraints": ctx.hard_constraints(),
              "profile_block": ctx.profile_block(), "generation_notes": ctx.generation_notes()}
    cache = run / "gen" / "cache"
    (run / "gen" / "standard").mkdir(parents=True, exist_ok=True)
    (run / "gen" / "standard" / "draft.json").write_text(json.dumps(draft, indent=2, ensure_ascii=False) + "\n")

    gp = ctx.P.get("pacing") or gen["timing"]

    def fits(passages, ph):
        """Can code fit this phase's timing (after balancing its pause slots) from what the part returned?"""
        trial = [json.loads(json.dumps(p)) for p in passages if p["phase"] == ph]
        balance_slots(trial, {ph: ctx.secs[ph]}, ctx.spw, gp)
        spoken = sum(round(words(" ".join(x["text"] for x in p["segments"] if x["kind"] == "say")) * ctx.spw) for p in trial)
        slots = [x for p in trial for x in p["segments"] if x["kind"] != "say"]
        n_s = sum(x["kind"] == "settle" for x in slots)
        items = [(*gp["settle_s"], 30) if x["kind"] == "settle" else (*gp["beat_s"], 8) for x in slots]
        return bool(n_s) and g.fit(items, ctx.secs[ph] - spoken) is not None

    def smooth(job):
        k, (own, before, after) = job
        phs = sorted({d["phase"] for d in own}, key=ctx.order.index)
        block = ((f"Context before (read-only): {before}\n\n" if before else "") + draft_block(ctx, own)
                 + (f"\n\nContext after (read-only): {after}" if after else ""))
        s_, u_ = g.fill(REPO / cfg.get("template", "prompts/writer.smooth.v1.md"), {**common, "draft_block": block})
        why, note = "", ""
        for attempt in range(2):                     # one retry: a dropped phase, a label not allowed, or the length off
            data, meta = llm.call(label=f"smooth part {k + 1}" + (" retry" if attempt else ""), system=s_, user=u_ + note,
                                  schema=sm, effort=effort, model_cfg=model, cache_dir=cache, replay=replay,
                                  draw=None if not attempt else "retry-1")
            calls.append(meta)
            got = {p["phase"] for p in data["passages"]}
            bad = [f"{p['phase']} {a} {p['dimensions'][a]}" for p in data["passages"] for a in AXES
                   if p["phase"] in ctx.P["cells"] and p["dimensions"][a] not in ctx.P["cells"][p["phase"]]["allowed"][a]["values"]]
            missing = [ph for ph in phs if ph not in got]
            n = {ph: sum(words(x["text"]) for p in data["passages"] if p["phase"] == ph for x in p["segments"] if x["kind"] == "say")
                 for ph in phs}
            off = [f"{ph} has {n[ph]} words, needs about {ctx.words[ph]}" for ph in phs
                   if ph in got and (abs(n[ph] - ctx.words[ph]) > cfg.get("length_tolerance", 0.25) * ctx.words[ph]
                                     or not fits(data["passages"], ph))]
            if not missing and not bad and not off and got <= set(phs):
                return k, data["passages"], ""
            why = f"part {k + 1}: " + "; ".join(([f"missing {', '.join(missing)}"] if missing else [])
                                                + ([f"labels not allowed: {', '.join(bad)}"] if bad else []) + off)
            retries.append({"part": k + 1, "phases": phs, "attempt": attempt + 1, "why": why})
            note = (f"\n\nYour previous answer was not usable: {why}. Return every phase listed, with labels within "
                    "the allowed values and each phase within 10% of its word count.")
        return k, None, why

    t1 = time.time()
    with ThreadPoolExecutor(len(PARTS)) as ex:
        results = sorted(ex.map(smooth, enumerate(parts(draft))), key=lambda r: r[0])
    T["smooth_s"] = round(time.time() - t1, 2)
    if any(r[1] is None for r in results):
        return {"ok": False, "why": "; ".join(r[2] for r in results if r[2]), "timings": T, "calls": calls, "draft": draft, "retries": retries}
    passages = [p for r in results for p in r[1]]
    balance_slots(passages, ctx.secs, ctx.spw, ctx.P.get("pacing") or gen["timing"])
    drafts = {d["source_id"]: d["text"] for d in draft if not d["gap"]}
    out = {"writer_notes": "standard mode: code assembly, one smoothing pass", "passages": []}
    for p in passages:
        said = " ".join(x["text"] for x in p["segments"] if x["kind"] == "say")
        src = drafts.get(p["source_id"])
        o = overlap(src, said) if src else 0.0
        tgt = ctx.P["cells"][p["phase"]]["target"]
        out["passages"].append({
            "phase": p["phase"], "segments": p["segments"], "dimensions": p["dimensions"], "subjects": "",
            "rationale": (f"Standard mode: labels from the smoothing pass; source {p['source_id']}, {o:.0%} of the drafted "
                          "passage kept." if src else "Standard mode: written in the smoothing pass; labels from that pass."),
            "alternative_reading": "", "reviewer_prompt": "",
            "sources": ([{"snippet_id": p["source_id"], "use_mode": use_mode(o, src, said), "note": f"{o:.0%} of the drafted passage kept"}]
                        if src and o >= 0.3 else []),
            "original_reason": "" if src and o >= 0.3 else "written in the smoothing pass (a gap, or the drafted passage replaced)",
            "departures": [{"axis": a, "actual": p["dimensions"][a], "by": "standard_mode",
                            "justification": "Label of the passage after the smoothing pass; within the phase's allowed values."}
                           for a in AXES if p["dimensions"][a] != tgt[a]]})
    t2 = time.time()
    S, prov, G, problems = g.write_round(ctx, run / "gen" / "standard", out, display, label)
    T["finish_s"] = round(time.time() - t2, 2)
    if G["summary"]["fail"] or problems:
        return {"ok": False, "why": "checks failed: " + "; ".join(c["check_id"] for c in G["checks"] if c["status"] == "fail")
                + ("; timing: " + "; ".join(x["issue"] for x in problems) if problems else ""),
                "timings": T, "calls": calls, "draft": draft, "retries": retries}
    S["bridges"] = library_bridges(ctx)              # no model call: the library's set for this absorption band
    T["bridges"] = f"{len(S['bridges'])} from the library" if S["bridges"] else "none in the library yet"
    t3 = time.time()
    scfg, seffort = safety_model(gen, run_options(run))
    violations, m = check_script(gen, ctx.hard, S, scfg, seffort, cache, replay)
    calls.append(m)
    T["safety_s"] = round(time.time() - t3, 2)
    if violations:
        return {"ok": False, "why": "safety check: " + "; ".join(f"passage {v['passage']} {v['rule']}: {v['quote']}"
                                                                 for v in violations),
                "timings": T, "calls": calls, "draft": draft, "violations": violations, "retries": retries}
    S["generated_by"] = "standard mode: code assembly, one smoothing pass, safety check; not reviewed by the critic"
    T["total_s"] = round(time.time() - t0, 2)
    return {"ok": True, "S": S, "prov": prov, "timings": T, "calls": calls, "draft": draft, "retries": retries}
