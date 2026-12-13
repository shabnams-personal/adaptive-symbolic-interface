#!/usr/bin/env python3
"""Run one case end to end: Stages 1-4, the writer and critic agents, render, guards, manifest.

The run folder (anywhere on disk) holds the app's inputs, see process/80-engine-contract.md:
  00-context.yaml   clinic spec (required)
  00-profile.yaml   client spec (required)
  00-run.yaml       run options (optional): case_id, label, feedback, model / agents overrides

Progress and outcome go to run-status.json in the run folder, rewritten at every step:
  {"status": "running" | "done" | "halted" | "failed", "step": ..., "message": ..., "outputs": {...}}
`halted` is a result, not an error: Stage 1 found no suitable template (or the inputs are
invalid); 01-template-selection.md says why. Exit code: 0 done, 3 halted, 1 failed, 2 done
with a failed guard (the script exists but did not pass every deterministic check).

Usage:
    .venv/bin/python -I tools/run_case.py <run-dir> [--display-id R013] [--label TEXT]
        [--bank bank/snippets.yaml --bank bank/sources/relaxation-techniques.yaml] [--replay]
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
from common import REPO, review_wanted, run_options  # noqa: E402
import first_name  # noqa: E402
import library  # noqa: E402
import yaml  # noqa: E402

DEFAULT_BANKS = ["bank/snippets.yaml", "bank/sources/relaxation-techniques.yaml"]
OUTPUTS = {"script": "script.md", "script_data": "script.json", "plan": "script-plan.md",
           "personalization": "02-personalization.json", "decisions": "04-decisions.json",
           "feedback_form": "04-feedback.json", "checks": "guard-report.json", "log": "generation-log.json",
           "fast_log": "fast-log.json", "standard_log": "standard-log.json"}


def status(run: Path, state: str, step: str, message: str = "", **extra):
    (run / "run-status.json").write_text(json.dumps(
        {"status": state, "step": step, "message": message,
         "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"), **extra}, indent=2) + "\n")


def step(run: Path, name: str, *args) -> int:
    print(f"--- {name}")
    status(run, "running", name)
    return subprocess.run([sys.executable, "-I", str(TOOLS / name), *map(str, args)], text=True).returncode


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("--display-id")
    ap.add_argument("--label")
    ap.add_argument("--bank", action="append")
    ap.add_argument("--replay", action="store_true")
    a = ap.parse_args()
    run = a.run.resolve()
    opts = run_options(run)
    display = a.display_id or opts.get("case_id") or run.name.split("-")[0]
    label = a.label or opts.get("label")
    review = review_wanted(opts)    # SME review content; off for the app
    banks = a.bank or opts.get("banks") or [b for b in DEFAULT_BANKS if (REPO / b).exists()]   # book bank is local-only

    def fail(name, code):
        status(run, "failed", name, f"{name} exited {code}; see the console output")
        return 1

    if step(run, "select_template.py", run / "00-context.yaml") != 0:
        sel = json.loads((run / "01-template-selection.json").read_text()) \
            if (run / "01-template-selection.json").exists() else {}
        status(run, "halted", "select_template.py",
               f"Stage 1 outcome: {sel.get('outcome', 'unknown')}. See 01-template-selection.md.",
               outputs={"selection": "01-template-selection.md"})
        return 3
    _, name_err = first_name.read(yaml.safe_load((run / "00-profile.yaml").read_text()))
    if name_err:                                       # a result, like a Stage 1 halt; never echoes the name
        status(run, "halted", "00-profile.yaml", name_err)
        return 3
    if opts.get("mode") == "fast":
        return fast(run, opts, display, label, banks, review)
    if opts.get("mode") == "standard":
        if plan(run, banks):
            status(run, "failed", "plan", "planning failed; see the console output", mode="standard")
            return 1
        return standard_mode(run, display, label, review, a.replay)
    for name, *args in (("plan_stage2.py", run, *[x for b in banks for x in ("--bank", b)]),
                        ("plan_stage3.py", run),
                        ("generate_script.py", run, "--display-id", display, *(["--label", label] if label else []),
                         *(["--replay"] if a.replay else [])),
                        ("build_stage4.py", run, "--script", run / "script.json"),
                        ("render_script.py", run / "script.json",
                         *(["--feedback", run / "04-feedback.json"] if review else ["--delivery"]),
                         "-o", run / "script.md")):
        if name == "build_stage4.py" and not review:   # decisions and questionnaire are for the SME only
            continue
        if name == "render_script.py":
            name_step(run)
        code = step(run, name, *args)
        if code != 0:
            return fail(name, code)
    print("--- check_run.py")
    g = subprocess.run([sys.executable, "-I", str(TOOLS / "check_run.py"), str(run)], text=True).returncode
    if step(run, "write_manifest.py", run) != 0:
        return fail("write_manifest.py", 1)
    outs = {k: v for k, v in OUTPUTS.items() if (run / v).exists()}
    status(run, "done", "write_manifest.py",
           "all deterministic checks passed" if g == 0 else "script written, but a deterministic check failed: "
           "see guard-report.md", outputs=outs, checks_passed=g == 0, mode="deep")
    fell_back = [c["label"] for c in json.loads((run / "generation-log.json").read_text()).get("calls", [])
                 if c.get("served_by_fallback")] if (run / "generation-log.json").exists() else []
    if fell_back:                                      # a library entry is written by the configured model only
        print(f"--- library: NOT stored: answered by the fallback model ({', '.join(fell_back)})")
    if g == 0 and library.config().get("auto_add", True) and not a.replay and not fell_back:
        safety = library_safety(run, opts)             # fast mode serves it later with no model check
        e = library.add(run, safety=safety)            # deep scripts feed fast mode
        print(f"--- library: stored as {e['entry_id']} (signature {e['signature']})"
              + ("" if safety["passed"] else f"; NOT served: the safety check flagged {len(safety['violations'])} line(s)"))
    return 0 if g == 0 else 2


def plan(run: Path, banks: list) -> int:
    for name, *args in (("plan_stage2.py", run, *[x for b in banks for x in ("--bank", b)]), ("plan_stage3.py", run)):
        code = step(run, name, *args)
        if code:
            return code
    return 0


def name_step(run: Path) -> None:
    """The patient's first name (or the placeholder removed) into script.json, the last step before the
    script is rendered and checked: after every model call, so no model sees it (tools/first_name.py)."""
    P = json.loads((run / "02-personalization.json").read_text())
    for note in first_name.apply_to_run(run, P["speech_budget"]["seconds_per_word"]):
        print(f"--- first name: {note}")


def queue_profile(run: Path) -> dict:
    return first_name.strip(yaml.safe_load((run / "00-profile.yaml").read_text()))


def library_safety(run: Path, opts: dict) -> dict:
    """The safety check on a deep script before it enters the library, with the model in
    rules/generation.yaml `library.safety_check` (over the standard-mode safety model, then the run's
    `model` and `agents.safety`): once per stored script, which fast mode then serves unchecked."""
    import standard  # noqa: E402
    from common import active_constraints, model_for  # noqa: E402
    gen = yaml.safe_load((REPO / "rules" / "generation.yaml").read_text())
    base = {**gen["model"], **(gen["standard"].get("safety_model") or {}), **(library.config().get("safety_check") or {})}
    model, effort = model_for(base, opts, "safety")
    S = first_name.nameless(json.loads((run / "script.json").read_text()))
    violations, _ = standard.check_script(gen, active_constraints(yaml.safe_load((run / "00-profile.yaml").read_text())),
                                          S, model, effort or "high", run / "gen" / "cache", label="library safety check")
    return {"model": model["id"], "effort": effort, "passed": not violations, "violations": violations}


def serve(run: Path, P: dict, entries: list, display: str, label: str | None, review: bool) -> tuple[dict | None, list]:
    """Try each stored script in turn: re-fit its pauses to this plan, relabel, render, check. The first
    that passes every check is served; the reasons the others were refused are returned."""
    spw = P["speech_budget"]["seconds_per_word"]
    refused = []
    for e in entries:
        d = library.root() / e["signature"] / e["entry_id"]
        S, why = library.refit(json.loads((d / "script.json").read_text()), P, spw)
        if S is None:
            refused.append(f"{e['entry_id']}: {why}")
            continue
        S, prov = library.relabel(S, json.loads((d / "02-provenance.json").read_text()), display, label, run)
        adapt_sources(run, prov["passages"])
        (run / "script.json").write_text(json.dumps(S, indent=2, ensure_ascii=False) + "\n")
        (run / "02-provenance.json").write_text(json.dumps(prov, indent=2, ensure_ascii=False) + "\n")
        if review and step(run, "build_stage4.py", run, "--script", run / "script.json"):
            refused.append(f"{e['entry_id']}: Stage 4 failed")
            continue
        name_step(run)
        step(run, "render_script.py", run / "script.json",
             *(["--feedback", run / "04-feedback.json"] if review else ["--delivery"]), "-o", run / "script.md")
        g = subprocess.run([sys.executable, "-I", str(TOOLS / "check_run.py"), str(run)], capture_output=True, text=True)
        if g.returncode == 0:
            return e, refused
        fails = [ln.strip() for ln in g.stdout.splitlines() if ln.strip().startswith("FAIL")]
        refused.append(f"{e['entry_id']}: {'; '.join(fails)[:300] or 'a check failed'}")
    return None, refused


def adapt_sources(run: Path, recs: list) -> None:
    """A stored passage may cite a snippet this plan did not select, or one this engine's bank does not
    hold (the library was written with a larger bank): the provenance then lists only the snippets that are
    eligible here, and a passage left with none is recorded as original (G5)."""
    elig = {c["phase"]: {e["snippet_id"] for e in c["eligible"]}
            for c in json.loads((run / "02-selection.json").read_text())["cells"]}
    for r in recs:
        keep = [x for x in r.get("sources", []) if x["snippet_id"] in elig.get(r["phase"], set())]
        r["sources"] = keep
        if not keep:
            r["use_mode"] = "original"
            r["original_reason"] = r.get("original_reason") or ("a stored passage: the snippet it was written from is "
                                                                "not eligible for this plan or not in this bank")


def serve_reconstructed(run: Path, P: dict, display: str, label: str | None, review: bool, opts: dict) -> tuple[dict | None, dict]:
    """No stored script for this plan: rebuild one from stored passages by code (tools/reconstruct.py), no
    model call. Re-fit, relabel, render and check as for a stored script. Returns ({"entry_id": ...} or None, log)."""
    import reconstruct  # noqa: E402
    profile = yaml.safe_load((run / "00-profile.yaml").read_text())
    S, recs, log = reconstruct.build(P, profile, strict=library.require_approved(opts))
    if S is None:
        return None, log
    spw = P["speech_budget"]["seconds_per_word"]
    S, why = library.refit(S, P, spw)
    if S is None:
        return None, {**log, "why": why}
    adapt_sources(run, recs)
    base = log["base"]["entry"]
    entry = next(e for e in library.load_index(library.root()) if e["entry_id"] == base)
    prov = json.loads((library.root() / entry["signature"] / base / "02-provenance.json").read_text())
    prov = {**prov, "passages": recs, "reconstructed": False, "assembled_by": "reconstruction", "covers_whole_script": True,
            "scope": f"Every passage of this reconstruction (base {base})."}
    S, prov = library.relabel(S, prov, display, label, run)
    (run / "script.json").write_text(json.dumps(S, indent=2, ensure_ascii=False) + "\n")
    (run / "02-provenance.json").write_text(json.dumps(prov, indent=2, ensure_ascii=False) + "\n")
    if review and step(run, "build_stage4.py", run, "--script", run / "script.json"):
        return None, {**log, "why": "Stage 4 failed"}
    name_step(run)
    step(run, "render_script.py", run / "script.json",
         *(["--feedback", run / "04-feedback.json"] if review else ["--delivery"]), "-o", run / "script.md")
    g = subprocess.run([sys.executable, "-I", str(TOOLS / "check_run.py"), str(run)], capture_output=True, text=True)
    if g.returncode:
        fails = [ln.strip() for ln in g.stdout.splitlines() if ln.strip().startswith("FAIL")]
        return None, {**log, "why": "; ".join(fails)[:400] or (g.stdout.strip().splitlines() or ["a check failed"])[-1][:300]}
    return entry, log


def standard_mode(run: Path, display: str, label: str | None, review: bool, replay: bool, queued: bool = False) -> int:
    """Standard mode (plan/STANDARD-MODE.md): code assembles, one smoothing pass in three parallel
    calls, bridges alongside, a safety check on meaning. On any failure: a stored script for this plan,
    else `preparing` with the plan queued for a deep run. Never serves a script that failed a check."""
    import standard  # noqa: E402
    t0 = time.time()
    r = standard.generate(run, display, label, replay)
    log = {"artifact": "standard-log", "mode": "standard", "ok": r["ok"], "why": r.get("why", ""), "timings": r["timings"],
           "retries": r.get("retries", []),
           "calls": [{k: c.get(k) for k in ("label", "seconds", "usage", "from_cache")} for c in r["calls"]]}
    (run / "standard-log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False) + "\n")
    if r["ok"]:
        (run / "script.json").write_text(json.dumps(r["S"], indent=2, ensure_ascii=False) + "\n")
        prov = r["prov"]
        from common import rel  # noqa: E402
        prov["inputs"]["script"] = rel(run / "script.json")
        (run / "02-provenance.json").write_text(json.dumps(prov, indent=2, ensure_ascii=False) + "\n")
        if review and step(run, "build_stage4.py", run, "--script", run / "script.json"):
            return 1
        name_step(run)
        step(run, "render_script.py", run / "script.json",
             *(["--feedback", run / "04-feedback.json"] if review else ["--delivery"]), "-o", run / "script.md")
        g = subprocess.run([sys.executable, "-I", str(TOOLS / "check_run.py"), str(run)], capture_output=True, text=True)
        if g.returncode == 0:
            step(run, "write_manifest.py", run)
            if not queued:
                library.queue({"signature": library.signature(json.loads((run / "02-personalization.json").read_text())),
                               "run": str(run), "context": yaml.safe_load((run / "00-context.yaml").read_text()),
                               "profile": queue_profile(run),
                               "reason": "served a standard-mode script; a deep version for the library"})
            outs = {k: v for k, v in OUTPUTS.items() if (run / v).exists()}
            status(run, "done", "standard", "written in standard mode (code assembly, one smoothing pass, safety "
                   "check; not reviewed by the critic)", outputs=outs, checks_passed=True, mode="standard",
                   source="standard", seconds=round(time.time() - t0, 1), timings=r["timings"])
            return 0
        r["why"] = "final checks failed"
    P = json.loads((run / "02-personalization.json").read_text())
    e, refused = serve(run, P, library.candidates(library.signature(P), strict=library.require_approved(run_options(run))),
                       display, label, review)
    if e:
        step(run, "write_manifest.py", run)
        status(run, "done", "library", f"standard mode failed ({r['why'][:200]}); served the stored script for this plan",
               outputs={k: v for k, v in OUTPUTS.items() if (run / v).exists()}, checks_passed=True, mode="standard",
               source="library: this plan", entry=e["entry_id"], seconds=round(time.time() - t0, 1))
        return 0
    for f in ("script.json", "script.md", "02-provenance.json", "guard-report.json", "guard-report.md"):
        (run / f).unlink(missing_ok=True)
    if not queued:
        library.queue({"signature": library.signature(P), "run": str(run), "session_s": P["session_s"],
                       "context": yaml.safe_load((run / "00-context.yaml").read_text()),
                       "profile": queue_profile(run),
                       "reason": f"standard mode failed: {r['why'][:200]}"})
    status(run, "preparing", "standard", f"standard mode could not produce a script that passes every check "
           f"({r['why'][:200]}); a deep run is queued.", mode="standard", seconds=round(time.time() - t0, 1))
    return 4


def fast(run: Path, opts: dict, display: str, label: str | None, banks: list, review: bool) -> int:
    """Fast mode: no model call. 1 plan; 2 a stored script with this plan's signature; 3 the profile's
    first-session script; 4 otherwise `preparing`, with the plan queued for a deep run."""
    t0 = time.time()
    if plan(run, banks):
        status(run, "failed", "plan", "planning failed; see the console output", mode="fast")
        return 1
    P = json.loads((run / "02-personalization.json").read_text())
    sig = library.signature(P)
    e, refused = serve(run, P, library.candidates(sig, strict=library.require_approved(opts)), display, label, review)
    source = "library: this plan" if e else None
    queued = False
    rec_log = None
    if not e and opts.get("on_miss", library.config().get("on_miss", "reconstruct")) in ("reconstruct", "standard"):
        e, rec_log = serve_reconstructed(run, P, display, label, review, opts)   # by code, no model call
        if e:
            source = f"reconstruction (base {rec_log['base']['entry']})"
        else:
            refused.append(f"reconstruction: {rec_log.get('why', 'failed')}")
    if not e and any(r.get("triggered_by_feedback") for r in P["rules_fired"]):
        prior = run / "_first_session"                 # the same patient without the feedback adjustments
        prior.mkdir(exist_ok=True)
        prof = yaml.safe_load((run / "00-profile.yaml").read_text())
        prof.pop("prior_sessions", None)
        (prior / "00-profile.yaml").write_text(yaml.safe_dump(prof, sort_keys=False))
        for f in ("00-context.yaml", "01-template-selection.json"):
            shutil.copy(run / f, prior / f)
        if plan(prior, banks) == 0:
            P0 = json.loads((prior / "02-personalization.json").read_text())
            for f in ("02-personalization", "02-selection", "03-adaptation-rules", "script-plan"):   # keep what was asked for
                for ext in (".json", ".md"):
                    if (run / f"{f}{ext}").exists():
                        shutil.copy(run / f"{f}{ext}", run / f"{f}.requested{ext}")
            for f in ("02-personalization.json", "02-personalization.md", "02-selection.json", "02-selection.md",
                      "03-adaptation-rules.json", "03-adaptation-rules.md", "script-plan.md"):
                shutil.copy(prior / f, run / f)
            e, more = serve(run, P0, library.candidates(library.signature(P0), strict=library.require_approved(opts)), display, label, review)
            refused += more
            if e:
                source = "library: first session (the feedback adjustments are not applied yet)"
            else:                                      # put the requested plan back
                for f in ("02-personalization", "02-selection", "03-adaptation-rules", "script-plan"):
                    for ext in (".json", ".md"):
                        if (run / f"{f}.requested{ext}").exists():
                            shutil.move(run / f"{f}.requested{ext}", run / f"{f}{ext}")
    if source != "library: this plan":
        library.queue({"signature": sig, "run": str(run), "session_s": P["session_s"],
                       "context": yaml.safe_load((run / "00-context.yaml").read_text()),
                       "profile": queue_profile(run),
                       "reason": "served the first-session script" if e else "no stored script fits"})
        queued = True
    secs = round(time.time() - t0, 1)
    log = {"artifact": "fast-log", "mode": "fast", "signature": sig, "source": source,
           "entry": e["entry_id"] if e else None, "queued_for_deep_run": queued, "refused": refused, "seconds": secs,
           **({"reconstruction": rec_log} if rec_log else {})}
    (run / "fast-log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False) + "\n")
    if not e and opts.get("on_miss", library.config().get("on_miss", "preparing")) == "standard":
        (run / "fast-log.json").write_text(json.dumps({**log, "fell_through_to": "standard"}, indent=2) + "\n")
        return standard_mode(run, display, label, review, False, queued=queued)
    if not e:
        for f in ("script.json", "script.md", "02-provenance.json", "guard-report.json", "guard-report.md"):
            (run / f).unlink(missing_ok=True)          # never leave a refused script behind
        status(run, "preparing", "library", "No stored script fits this plan yet; a deep run is queued. "
               "Poll again in a few minutes.", mode="fast", seconds=secs, refused=refused)
        return 4
    step(run, "write_manifest.py", run)
    outs = {k: v for k, v in OUTPUTS.items() if (run / v).exists()}
    status(run, "done", "library", f"served from the library ({source})", outputs=outs, checks_passed=True,
           mode="fast", source=source, entry=e["entry_id"], seconds=secs, queued_for_deep_run=queued)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
