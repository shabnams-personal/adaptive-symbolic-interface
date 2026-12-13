#!/usr/bin/env python3
"""Fill the script library with deep runs: prefill the first-session grid, or work through the
queue of plans fast mode could not serve. Each deep run is a full writer-critic loop (minutes,
about $1.50); a run that passes its checks is stored automatically (rules/generation.yaml
library.auto_add).

Before a script is stored, the safety check runs on it once (rules/generation.yaml
library.safety_check); a flagged script is stored but never served, and listed at the end.

Usage:
    .venv/bin/python -I tools/library_fill.py --grid [--context <00-context.yaml>]   # queue the 16 first-session profiles
        [--procedure-min 25]          # at this procedure length (audio 2 min shorter); default: the context's
        [--bank bank/snippets.yaml]   # draw on these banks only (repeatable; default: every bank present)
    .venv/bin/python -I tools/library_fill.py --run [--max N] [--parallel N]         # run what is queued
    .venv/bin/python -I tools/library_fill.py --run --dry-run                         # list what would run

The library is $PSYMED_LIBRARY, else rules/generation.yaml library.path. The engine package's
seed-only library was made with PSYMED_LIBRARY=package/library, --procedure-min 25 and
--bank bank/snippets.yaml (plan/NON-LLM-PATH.md, task A).
"""
from __future__ import annotations

import argparse
import itertools
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
sys.path.insert(0, str(TOOLS))
import library  # noqa: E402

AXES = ("absorption", "anxiety", "autonomy", "dissociation")
SHRINK = 0.78          # a stored script re-fits to about 22% shorter (plan/FAST-MODE.md, measurements)


def covered(sig: str, session_s: int) -> bool:
    """A stored script with this signature that can be re-fitted to this length."""
    return any(sig == e["signature"] and SHRINK * e["session_s"] <= session_s <= e["session_s"] and library.servable(e)
               for e in library.load_index(library.root()))


def default_context() -> Path:
    """The LLLT pain-clinic context: the development repo's fixture, else the package's example."""
    for p in (REPO / "tests" / "stage2" / "all-low" / "00-context.yaml", REPO / "examples" / "all-low" / "00-context.yaml"):
        if p.exists():
            return p
    raise SystemExit("no default context found: pass --context <00-context.yaml>")


def plan_signature(work: Path) -> str | None:
    for tool, *a in (("select_template.py", work / "00-context.yaml"), ("plan_stage2.py", work), ("plan_stage3.py", work)):
        if subprocess.run([sys.executable, "-I", str(TOOLS / tool), *map(str, a)], capture_output=True).returncode:
            return None
    return library.signature(json.loads((work / "02-personalization.json").read_text()))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--grid", action="store_true")
    ap.add_argument("--context", type=Path)
    ap.add_argument("--procedure-min", type=int, help="procedure minutes for the grid (audio 2 minutes shorter)")
    ap.add_argument("--bank", action="append", help="banks the grid's deep runs draw on (repeatable)")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--max", type=int)
    ap.add_argument("--parallel", type=int, default=1)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--mode", choices=("deep", "standard"), default="deep",
                    help="standard: quick and cheap (about 30 s each), stored as made_by: standard")
    a = ap.parse_args()
    lib = library.root()
    if a.grid:
        cpath = a.context or default_context()
        ctx = yaml.safe_load(cpath.read_text())
        if a.procedure_min:
            ctx = {**ctx, "procedure_duration_min": a.procedure_min, "audio_target_min": a.procedure_min - 2}
        for combo in itertools.product(("low", "high"), repeat=len(AXES)):
            library.queue({"reason": "first-session grid", "context": ctx, **({"banks": a.bank} if a.bank else {}),
                           "profile": {"psychology": dict(zip(AXES, combo)), "prior_sessions": []}})
        print(f"ok: queued {2 ** len(AXES)} first-session profiles for {ctx.get('procedure')} ({cpath}"
              + (f", procedure {a.procedure_min} min" if a.procedure_min else "") + (f", banks {a.bank}" if a.bank else "") + ")")
    if not a.run:
        return 0
    qp = lib / "queue.jsonl"
    items = [json.loads(x) for x in qp.read_text().splitlines()] if qp.exists() else []
    todo, seen = [], set()
    for i, it in enumerate(items):
        if it.get("done"):
            continue
        work = lib / "_work" / f"Q{i:04d}"
        work.mkdir(parents=True, exist_ok=True)
        (work / "00-context.yaml").write_text(yaml.safe_dump(it["context"], sort_keys=False))
        (work / "00-profile.yaml").write_text(yaml.safe_dump(it["profile"], sort_keys=False))
        safety = library.config().get("safety_check") or {}
        (work / "00-run.yaml").write_text(f"case_id: Q{i:04d}\nlabel: library fill\nmode: {a.mode}\nfeedback: false\n"   # delivery layout
                                          "model: {refusal_fallback: null}\n"   # stored scripts: the configured model only
                                          # standard: its own safety check runs on the library's checker (Opus high)
                                          + (yaml.safe_dump({"agents": {"safety": safety, "writer": {"id": "global.anthropic.claude-opus-5-5", "effort": "low"}}})
                                             if a.mode == "standard" else "")   # Opus smooths: Sonnet missed word budgets
                                          + (yaml.safe_dump({"banks": it["banks"]}) if it.get("banks") else ""))
        sig = plan_signature(work)
        P = json.loads((work / "02-personalization.json").read_text()) if sig else None
        key = (sig, P["session_s"] if P else None)
        if sig is None or key in seen or covered(sig, P["session_s"]):
            items[i]["done"] = "skipped: " + ("planning failed" if sig is None else "already covered")
            continue
        seen.add(key)
        todo.append((i, work))
    todo = todo[:a.max] if a.max else todo
    each = (0.15, 0.6) if a.mode == "standard" else (1.5, 10)
    print(f"{len(todo)} {a.mode} run(s) to make (about ${each[0] * len(todo):.0f}, "
          f"about {each[1] * len(todo) / max(a.parallel, 1):.0f} min)")
    if a.dry_run:
        for i, w in todo:
            print(f"  Q{i:04d}  {w}")
        return 0

    if todo and subprocess.run([sys.executable, "-c", "import anthropic"], capture_output=True).returncode:
        raise SystemExit(f"{sys.executable} cannot import the model SDK (anthropic): run this with the engine's "
                         ".venv/bin/python, which every deep run inherits")

    def one(job):
        i, work = job
        r = subprocess.run([sys.executable, "-I", str(TOOLS / "run_case.py"), str(work)], capture_output=True, text=True)
        (lib / "_logs").mkdir(exist_ok=True)               # outside the run folder: the manifest allows no stray files
        (lib / "_logs" / f"Q{i:04d}.log").write_text(r.stdout + r.stderr)
        st = json.loads((work / "run-status.json").read_text()) if (work / "run-status.json").exists() else {}
        last = (r.stderr.strip().splitlines() or [""])[-1][:200] if r.returncode else ""
        if a.mode == "standard" and r.returncode == 0 and st.get("source") == "standard":
            gen = yaml.safe_load((REPO / "rules" / "generation.yaml").read_text())
            sm = {**(gen["standard"].get("safety_model") or {}), **(library.config().get("safety_check") or {})}
            e = library.add(work, safety={"model": sm.get("id"), "effort": sm.get("effort"), "passed": True, "violations": [],
                                          "note": "standard mode's own safety check on this script"})
            last = f"stored as {e['entry_id']}"
        elif a.mode == "standard" and st.get("status") != "done":
            last = st.get("message", "")[:200]
        return i, r.returncode, st.get("status"), last

    with ThreadPoolExecutor(max_workers=a.parallel) as ex:
        for i, code, state, last in ex.map(one, todo):
            if code:                                      # a failed run stays queued for the next --run
                print(f"  Q{i:04d}: {state} (exit {code}): {last}  (log: {lib / '_logs' / f'Q{i:04d}.log'})")
                continue
            items[i]["done"] = f"{state} (exit {code})"
            print(f"  Q{i:04d}: {state} (exit {code}) {last}")
    qp.write_text("".join(json.dumps(x, default=str) + "\n" for x in items))
    flagged = [e for e in library.load_index(lib) if not library.servable(e)]
    for e in flagged:
        print(f"  flagged by the safety check, not served: {e['entry_id']}: "
              + "; ".join(f"{v.get('rule')}: {v.get('quote')}" for v in e["safety_check"]["violations"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
