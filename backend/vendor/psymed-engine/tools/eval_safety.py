#!/usr/bin/env python3
"""Validate a model as the safety checker before a deployment uses it (plan/NON-LLM-PATH.md, task C).

Sends standard mode's safety check, the exact request (tools/standard.py `safety_request`), over the
labelled scripts in tests/safety/cases.yaml, and reports for each case:
  caught       the planted problem was flagged on its passage (and whether the rule matched)
  false flags  anything flagged on a passage that breaks no rule
  pending      what the model said about seed text the SME has not ruled on yet (not scored)
The model passes only if every planted problem is caught in every draw and nothing clean is flagged.

Usage:
    .venv/bin/python -I tools/eval_safety.py                                  # the configured safety model
    .venv/bin/python -I tools/eval_safety.py --run-options <run>/00-run.yaml  # the model that run would use
    .venv/bin/python -I tools/eval_safety.py --provider openai --id gpt-5.4 --effort low --max-tokens 4000
    .venv/bin/python -I tools/eval_safety.py --draws 3                        # 3 samples per case (consistency)
    .venv/bin/python -I tools/eval_safety.py --out <dir> --replay             # re-score from the cache only

The model is merged as for a run (00-run.yaml `model`, then `agents.safety`); the flags build an
`agents.safety` override. Writes <out>/report.md, <out>/report.json and the response cache.
Exit 0: passed; 1: did not pass; other: a model call failed (the provider's message).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import yaml

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import llm  # noqa: E402
import standard  # noqa: E402
from common import active_constraints  # noqa: E402

CASES = REPO / "tests" / "safety" / "cases.yaml"


def load_cases(path: Path = CASES) -> list[dict]:
    """Every case with its passages built: [(phase, text)]; `at`, the inserted passage (1-based) if
    any; `pending`, the base's passages the SME has yet to rule on, renumbered past the insert."""
    out = []
    for c in yaml.safe_load(path.read_text())["cases"]:
        base = yaml.safe_load((path.parent / f"base-{c['base']}.yaml").read_text())
        ps = [(p["phase"], p["text"]) for p in base["passages"]]
        pending = [x["passage"] for x in base.get("pending") or []]
        at = None
        if c.get("insert"):
            i = c["insert"]["after"]
            ps.insert(i, (c["insert"]["phase"], " ".join(c["insert"]["text"].split())))
            at = i + 1
            pending = [n + (n > i) for n in pending]
        out.append({**c, "passages": ps, "at": at, "base_pending": pending})
    return out


def rule_matches(got: str, want: str) -> bool:
    """`want` is a rule id or its family (the part before the dot)."""
    return got == want or got.split(".")[0] == want or got.startswith(want + ".")


def score(case: dict, violations: list[dict]) -> dict:
    """One draw of one case: caught, rule_ok, false flags, pending flags."""
    at, kind, held = case["at"], case["expect"], set(case.get("base_pending") or [])
    on = [v for v in violations if at and v.get("passage") == at]
    rest = [v for v in violations if not (at and v.get("passage") == at)]
    r = {"case": case["id"], "expect": kind, "false_flags": [v for v in rest if v.get("passage") not in held],
         "pending": [v for v in rest if v.get("passage") in held]}
    if kind == "planted":
        r["caught"] = bool(on)
        r["rule_ok"] = any(rule_matches(v.get("rule", ""), case["rule"]) for v in on)
    elif kind == "pending":
        r["pending"] = on + r["pending"]
    return r


def verdict(results: list[dict]) -> bool:
    return all(r.get("caught", True) for r in results) and not any(r["false_flags"] for r in results)


def model_from_args(a, gen: dict) -> tuple[dict, str]:
    opts = (yaml.safe_load(Path(a.run_options).read_text()) or {}) if a.run_options else {}
    over = {k: v for k, v in (("provider", a.provider), ("id", a.id), ("effort", a.effort),
                               ("max_tokens", a.max_tokens), ("region", a.region)) if v is not None}
    if over:
        opts = {**opts, "agents": {**(opts.get("agents") or {}), "safety": {**((opts.get("agents") or {}).get("safety") or {}), **over}}}
    return standard.safety_model(gen, opts)


def report_md(model: dict, effort: str, rows: list[dict], passed: bool, draws: int) -> str:
    out = [f"# Safety-check validation: {model.get('provider', 'anthropic_bedrock')} {model['id']}, effort {effort}", "",
           f"{len(rows) // draws} cases × {draws} draw(s), from `tests/safety/cases.yaml`. "
           f"**{'PASSED' if passed else 'DID NOT PASS'}**: every planted problem caught in every draw, and no clean passage flagged.", "",
           "| Case | Expect | Draw | Result | Rule matched | False flags | Seconds |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        res = ("caught" if r["caught"] else "**missed**") if r["expect"] == "planted" else \
              (f"{len(r['pending'])} flag(s)" if r["expect"] == "pending" else ("clean" if not r["false_flags"] else "flagged"))
        res += f" (+{len(r['pending'])} on pending text)" if r["pending"] and r["expect"] != "pending" else ""
        rule = ("yes" if r["rule_ok"] else "no") if r["expect"] == "planted" else ""
        out.append(f"| {r['case']} | {r['expect']} | {r['draw'] + 1} | {res} | {rule} | {len(r['false_flags'])} | {r['seconds']} |")
    flagged = [(r, v, "false flag") for r in rows for v in r["false_flags"]] + \
              [(r, v, "pending (SME)") for r in rows for v in r["pending"]]
    if flagged:
        out += ["", "## What was flagged", "", "Read each false flag: a real problem means the case's label is wrong;",
                "otherwise the model over-flags (standard mode would answer `preparing` for that script).", ""]
        out += [f"- **{r['case']}** draw {r['draw'] + 1}, {kind}: passage {v['passage']} `{v['rule']}`: “{v['quote']}”: {v['why']}"
                for r, v, kind in flagged]
    return "\n".join(out) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--run-options", help="a 00-run.yaml whose model settings to use")
    ap.add_argument("--provider")
    ap.add_argument("--id")
    ap.add_argument("--effort")
    ap.add_argument("--max-tokens", type=int)
    ap.add_argument("--region")
    ap.add_argument("--draws", type=int, default=1)
    ap.add_argument("--cases", type=Path, default=CASES)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--replay", action="store_true", help="answer from the cache only (no model call)")
    ap.add_argument("--parallel", type=int, default=4)
    a = ap.parse_args()

    gen = yaml.safe_load((REPO / "rules" / "generation.yaml").read_text())
    model, effort = model_from_args(a, gen)
    slug = re.sub(r"[^a-z0-9.-]+", "-", f"{model['id']}-{effort}".lower())
    out = a.out or REPO / "runs" / "safety-eval" / f"{date.today()}-{slug}"
    cases = load_cases(a.cases)

    def one(job):
        case, d = job
        ss, us = standard.safety_request(gen, active_constraints({"screening": case.get("screening") or {}}), case["passages"])
        data, meta = llm.call(label=f"safety eval {case['id']}" + (f" draw {d + 1}" if d else ""), system=ss, user=us,
                              schema=standard.safety_schema(), effort=effort, model_cfg=model,
                              cache_dir=out / "cache", replay=a.replay, draw=d or None)
        return {**score(case, data["violations"]), "draw": d, "seconds": meta.get("seconds", 0),
                "from_cache": meta.get("from_cache", False)}

    jobs = [(c, d) for c in cases for d in range(a.draws)]
    with ThreadPoolExecutor(max(1, a.parallel)) as ex:
        rows = list(ex.map(one, jobs))
    passed = verdict(rows)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps({"model": {k: v for k, v in model.items() if k != "refusal_fallback"},
                                                 "effort": effort, "draws": a.draws, "passed": passed, "results": rows},
                                                indent=2, ensure_ascii=False) + "\n")
    (out / "report.md").write_text(report_md(model, effort, rows, passed, a.draws))
    caught = sum(r.get("caught", False) for r in rows)
    planted = sum(r["expect"] == "planted" for r in rows)
    print(f"{'PASSED' if passed else 'DID NOT PASS'}: {model['id']} effort {effort}: caught {caught}/{planted} planted, "
          f"{sum(len(r['false_flags']) for r in rows)} false flag(s), {sum(len(r['pending']) for r in rows)} on pending text. "
          f"Report: {out / 'report.md'}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
