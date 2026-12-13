#!/usr/bin/env python3
"""Smoke test for the engine package: no model calls, no credentials, about two minutes.

Run from the package root (or the repo root):
    python3 -I tools/package_smoke_test.py

  1. inputs:    each example in examples/ goes through Stages 1-3 in a folder outside the package
  2. contract:  clinic minutes override the session length; invalid inputs and audio longer than
                the procedure halt at Stage 1 with exit 3 and run-status.json "halted"
  3. providers: openai (ASI adapter needs OPENAI_API_KEY), gemini placeholder, and an unknown provider stop clearly
  4. offline:   every reference run in runs/ is copied outside the package and run end to end with
                `run_case.py --replay` (all model responses from its cache): same exit code and the
                same script, passage for passage
  5. library:   fast mode on the shipped library (library/): every one of the 16 first-session profiles at
                25, 20 and 15 minutes of procedure (the shorter two are rebuilt from stored passages by
                code): exit 0, status "done", under 5 s, no model call (no response cache is written);
                a patient's first name lands in the script and nowhere else (not the provenance, not
                the library); an invalid name halts with exit 3
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
sys.path.insert(0, str(TOOLS))
fails = 0


def report(name, probs):
    global fails
    print(f"{'PASS' if not probs else 'FAIL'}  {name}")
    for p in probs:
        print(f"        x {p}")
    fails += bool(probs)


def run(tool, *args):
    return subprocess.run([sys.executable, "-I", str(TOOLS / tool), *map(str, args)], capture_output=True, text=True)


def tail(r):
    return (r.stdout + r.stderr).strip()[-200:]


# 1 — inputs through Stages 1-3
examples = sorted(p for p in (ROOT / "examples").glob("*") if (p / "00-context.yaml").exists()) \
    if (ROOT / "examples").exists() else sorted(p for p in (ROOT / "tests" / "stage2").glob("*") if p.is_dir())
probs = []
with tempfile.TemporaryDirectory() as td:
    for ex in examples:
        d = Path(td) / ex.name
        d.mkdir()
        for f in ("00-context.yaml", "00-profile.yaml", "00-run.yaml"):
            if (ex / f).exists():
                shutil.copy(ex / f, d / f)
        for tool, *args in (("select_template.py", d / "00-context.yaml"), ("plan_stage2.py", d), ("plan_stage3.py", d)):
            r = run(tool, *args)
            if r.returncode != 0:
                probs.append(f"{ex.name}: {tool} exit {r.returncode}: {tail(r)}")
                break
        else:
            P = json.loads((d / "02-personalization.json").read_text())
            S = json.loads((d / "02-selection.json").read_text())
            if sum(x["final_s"] for x in P["durations"]) != P["session_s"]:
                probs.append(f"{ex.name}: phase seconds do not add up to the session")
            if not any(c["eligible"] for c in S["cells"]):
                probs.append(f"{ex.name}: no eligible snippet in any phase")
report(f"inputs: {len(examples)} example(s) through Stages 1-3, outside the package", probs)

# 2 — the contract: clinic minutes, halts as results
probs = []
ex = examples[0]
with tempfile.TemporaryDirectory() as td:
    d = Path(td) / "C001"
    d.mkdir()
    ctx = yaml.safe_load((ex / "00-context.yaml").read_text())
    shutil.copy(ex / "00-profile.yaml", d / "00-profile.yaml")
    (d / "00-context.yaml").write_text(yaml.safe_dump({**ctx, "procedure_duration_min": 20, "audio_target_min": 15}))
    r1, r2 = run("select_template.py", d / "00-context.yaml"), run("plan_stage2.py", d)
    P = json.loads((d / "02-personalization.json").read_text()) if r2.returncode == 0 else {}
    if P.get("session_s") != 900:
        probs.append(f"audio_target_min 15 should give a 900 s session, got {P.get('session_s')} ({tail(r2)})")
    for name, bad in (("a misspelt setting", {**ctx, "clinical_setting": "pain-clnic"}),
                      ("audio longer than the procedure", {**ctx, "audio_target_min": 25})):
        (d / "00-context.yaml").write_text(yaml.safe_dump(bad))
        r = run("run_case.py", d)
        st = json.loads((d / "run-status.json").read_text())
        if r.returncode != 3 or st["status"] != "halted":
            probs.append(f"{name}: expected exit 3 and 'halted', got exit {r.returncode} and {st['status']!r}")
report("contract: clinic minutes override; invalid inputs halt as a result", probs)

# 3 — providers
import llm  # noqa: E402
probs = []
with tempfile.TemporaryDirectory() as td:
    for prov, want in (("openai", "OPENAI_API_KEY"), ("gemini", "placeholder"), ("nope", "unknown model provider")):
        try:
            llm.call(label="t", system="s", user="u", schema={}, effort="high",
                     model_cfg={"provider": prov, "id": "m", "max_tokens": 1}, cache_dir=Path(td))
            probs.append(f"{prov}: did not stop")
        except SystemExit as x:
            if want not in str(x):
                probs.append(f"{prov}: unclear message: {x}")
report("providers: placeholders and unknown providers stop with a clear message", probs)

# 4 — offline end-to-end replay of the reference runs
refs = sorted(p.parent.parent for p in (ROOT / "runs").glob("*/*/gen/cache")) if (ROOT / "runs").exists() else []
import hashlib  # noqa: E402
os.environ["PSYMED_LIBRARY"] = tempfile.mkdtemp()      # replays queue deep runs: never into the package's library
for ref in refs:
    probs = []
    standard_ref = not (ref / "generation-log.json").exists()      # standard mode: no generation log, a stale cache misses
    pinned = {} if standard_ref else json.loads((ref / "generation-log.json").read_text())["input_hashes"]
    def now(n):
        f = ref / n if (ref / n).exists() else ROOT / n
        return hashlib.sha256(f.read_bytes()).hexdigest()[:16] if f.exists() else "missing"
    stale = [n for n, h in pinned.items() if now(n) != h]
    gv = None if standard_ref else json.loads((ref / "generation-log.json").read_text()).get("generation_version")
    if not standard_ref and gv != yaml.safe_load((ROOT / "rules" / "generation.yaml").read_text())["generation_version"]:
        stale.append(f"engine generation_version {gv}")
    if stale:
        print(f"SKIP  offline: {ref.relative_to(ROOT)} is stale (changed since the run: {', '.join(stale)})")
        continue
    status = json.loads((ref / "run-status.json").read_text()) if (ref / "run-status.json").exists() else {}
    with tempfile.TemporaryDirectory() as td:
        d = Path(td) / ref.name
        d.mkdir()
        for f in ("00-context.yaml", "00-profile.yaml", "00-run.yaml"):
            if (ref / f).exists():
                shutil.copy(ref / f, d / f)
        shutil.copytree(ref / "gen" / "cache", d / "gen" / "cache")
        if not standard_ref:
            shutil.copy(ref / "generation-log.json", d / "generation-log.json")     # its date, so the script matches
        r = run("run_case.py", d, "--replay")
        if standard_ref and "no cached response" in r.stdout + r.stderr:
            print(f"SKIP  offline: {ref.relative_to(ROOT)} is stale (its prompts changed since the run)")
            continue
        want = {"done": 0 if status.get("checks_passed", True) else 2}.get(status.get("status"), 0)
        if r.returncode != want:
            probs.append(f"run_case --replay exit {r.returncode}, expected {want}: {tail(r)}")
        else:
            a, b = (json.loads((x / "script.json").read_text())["passages"] for x in (ref, d))
            if [p["segments"] for p in a] != [p["segments"] for p in b]:
                probs.append("replayed script differs from the reference")
            if json.loads((d / "run-status.json").read_text())["status"] != "done":
                probs.append("run-status.json is not 'done'")
    report(f"offline: {ref.relative_to(ROOT)} ({'standard' if standard_ref else 'deep'} mode) runs end to end from its cache, same script", probs)
if not refs:
    print("SKIP  offline: no reference run with a cache in runs/")

# 5 — fast mode on the shipped library: no model call
import itertools  # noqa: E402
import time  # noqa: E402
os.environ.pop("PSYMED_LIBRARY", None)
if (ROOT / "library" / "index.json").exists():
    probs, n, slow = [], 0, 0.0
    ctx = yaml.safe_load(next(c for c in (ROOT / "examples" / "all-low" / "00-context.yaml",
                                          ROOT / "tests" / "stage2" / "all-low" / "00-context.yaml") if c.exists()).read_text())
    with tempfile.TemporaryDirectory() as td:
        for m in (25, 20, 15):
            for combo in itertools.product(("low", "high"), repeat=4):
                d = Path(td) / f"F{n:03d}-{m}"
                d.mkdir()
                n += 1
                (d / "00-context.yaml").write_text(yaml.safe_dump({**ctx, "procedure_duration_min": m, "audio_target_min": m - 2}))
                (d / "00-profile.yaml").write_text(yaml.safe_dump({"psychology": dict(zip(
                    ("absorption", "anxiety", "autonomy", "dissociation"), combo)), "prior_sessions": []}))
                (d / "00-run.yaml").write_text(f"case_id: {d.name}\nmode: fast\nfeedback: false\non_miss: reconstruct\n")
                t = time.time()
                r = run("run_case.py", d)
                sec = time.time() - t
                slow = max(slow, sec)
                st = json.loads((d / "run-status.json").read_text()) if (d / "run-status.json").exists() else {}
                if r.returncode or st.get("status") != "done" or not st.get("checks_passed"):
                    probs.append(f"{m} min {combo}: exit {r.returncode}, {st.get('status')}: {st.get('message', '')[:100]}")
                elif (d / "gen").exists():
                    probs.append(f"{m} min {combo}: a model-call cache was written")
                if sec > 5:
                    probs.append(f"{m} min {combo}: {sec:.1f} s")
        name = "Zoë-Ann"                                           # the first name
        d = Path(td) / "NAME"
        shutil.copytree(Path(td) / "F005-25", d)
        (d / "00-profile.yaml").write_text((d / "00-profile.yaml").read_text() + f"client:\n  first_name: {name}\n")
        for f in list(d.iterdir()):
            if f.name not in ("00-context.yaml", "00-profile.yaml", "00-run.yaml"):
                shutil.rmtree(f) if f.is_dir() else f.unlink()
        r = run("run_case.py", d)
        say = json.loads((d / "script.json").read_text())["passages"] if r.returncode == 0 else []
        text = [g["say"] for p in sorted(say, key=lambda p: p["order"]) for g in p["segments"] if "say" in g]
        if r.returncode or not text or not text[0].startswith(f"{name}, ") or not text[-1].rstrip(".!?…").endswith(f", {name}"):
            probs.append(f"first name: exit {r.returncode}, {tail(r)}")
        leaks = [str(f.relative_to(d)) for f in d.rglob("*") if f.is_file() and name in f.read_text(errors="ignore")
                 and f.name not in ("script.json", "script.md", "00-profile.yaml")]
        leaks += [str(f.relative_to(ROOT)) for f in (ROOT / "library").rglob("*") if f.is_file() and name in f.read_text(errors="ignore")]
        if leaks:
            probs.append(f"first name found in: {leaks}")
        (d / "00-profile.yaml").write_text((d / "00-profile.yaml").read_text().replace(name, "Ana1"))
        r = run("run_case.py", d)
        if r.returncode != 3 or json.loads((d / "run-status.json").read_text())["status"] != "halted":
            probs.append(f"an invalid first name: exit {r.returncode}, expected 3 and halted")
    report(f"library: {n} fast-mode requests (16 profiles x 3 lengths) served, slowest {slow:.1f} s, no model call; first name placed", probs)
else:
    print("SKIP  library: no library/ in this tree")

print(f"\n{'all pass' if not fails else f'{fails} failing'}")
raise SystemExit(1 if fails else 0)
