#!/usr/bin/env python3
"""Stage 1 — Template Selection.

Reads a 00-context.yaml, matches it against every mother template's
`applies_to`, and writes 01-template-selection.json (canonical) plus a
generated .md twin. Uses clinical context ONLY — never patient psychology.

Matching rules (all deterministic; every check is recorded with both values):
  M1 clinical_setting   context value  in  template.applies_to.clinical_settings
  M2 delivery_context   context value  in  template.applies_to.delivery_contexts
  M3 procedure          context value  in  template.applies_to.procedures
  M4 duration_bucket    context value  in  template.applies_to.duration_buckets
  M5 tools              template.applies_to.requires_tools  subset of  context.tools_available
  M6 top_requirements   every context requirement  in  template.guarantees
  objective is recorded in the rationale but is NOT a filter.

Outcomes:
  selected   exactly one template passes every check
  no_match   none pass   -> HALT, new_template_needed = true
  ambiguous  more than one passes -> HALT, SME chooses (no automatic tie-break)

Halting is the point: Stage 1 never stretches the nearest template to fit.
The closest non-matching template is reported for information only.

Exit codes: 0 selected · 2 halted (no_match / ambiguous) · 1 invalid input.

Usage:
    python3 -I tools/select_template.py <path/to/00-context.yaml> [--out DIR]
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import sys
from datetime import date
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
RULES = REPO / "rules"
SELECTOR_VERSION = "v1"

CHECKS = [  # (id, context key, applies_to key, kind)
    ("M1", "clinical_setting", "clinical_settings", "member"),
    ("M2", "delivery_context", "delivery_contexts", "member"),
    ("M3", "procedure", "procedures", "member"),
    ("M4", "duration_bucket", "duration_buckets", "member"),
    ("M5", "tools_available", "requires_tools", "superset"),
]


def load_yaml(p: Path):
    return yaml.safe_load(p.read_text())


def unknown(field: str, value, legal) -> str:
    legal = list(legal)
    hint = difflib.get_close_matches(str(value), legal, n=1, cutoff=0.6)
    return (f"{field}: \"{value}\" is not a known value"
            + (f" — did you mean \"{hint[0]}\"?" if hint else "")
            + f" (known: {', '.join(legal)})")


def validate_context(ctx: dict) -> tuple[list[str], list[str]]:
    """Input validation at the system boundary. Returns (errors, warnings)."""
    vocab = load_yaml(RULES / "context-vocabulary.yaml")
    buckets = load_yaml(RULES / "duration-buckets.yaml")["buckets"]
    hard_ids = {c["id"] for c in load_yaml(RULES / "hard-constraints.yaml")["constraints"]}
    errors, warns = [], []

    def need(key):
        if key not in ctx:
            errors.append(f"missing required field `{key}`")
            return False
        return True

    for key, legal in (("clinical_setting", vocab["clinical_settings"]),
                       ("delivery_context", vocab["delivery_contexts"])):
        if need(key) and ctx[key] not in legal:
            errors.append(unknown(key.replace("_", " "), ctx[key], legal))
    if need("duration_bucket") and ctx["duration_bucket"] not in buckets:
        errors.append(unknown("duration bucket", ctx["duration_bucket"], buckets))
    if need("tools_available"):
        for t in ctx["tools_available"] or []:
            if t not in vocab["tools"]:
                errors.append(unknown("tool", t, vocab["tools"]))
    for r in ctx.get("top_requirements", []) or []:
        if r not in vocab["requirements"]:
            errors.append(unknown("requirement", r, vocab["requirements"]))
    need("objective")

    proc = ctx.get("procedure")
    if "procedure" not in ctx:
        errors.append("missing required field `procedure` (use null for none)")
    elif proc is not None:
        pfile = RULES / "procedures" / f"{proc}.yaml"
        if not pfile.exists():
            errors.append(f"`procedure`: no rules/procedures/{proc}.yaml")
        elif not errors:
            pdef = load_yaml(pfile)
            for k in ("procedure_duration_min", "audio_target_min"):      # optional clinic overrides
                if ctx.get(k) is not None and not (isinstance(ctx[k], (int, float)) and ctx[k] > 0):
                    errors.append(f"`{k}`: must be a positive number of minutes (got {ctx[k]!r})")
            mins = ctx.get("procedure_duration_min") or pdef.get("duration_min")
            audio = ctx.get("audio_target_min") or pdef.get("audio_target_min")
            if not errors and mins and audio and audio > mins:
                errors.append(f"`audio_target_min` ({audio}) is longer than the procedure ({mins} min)")
            lo, hi = buckets[ctx["duration_bucket"]]["range_min"]
            if not errors and mins is not None and not lo <= mins <= hi:
                warns.append(f"procedure {proc} runs {mins} min, outside bucket "
                             f"`{ctx['duration_bucket']}` ({lo}-{hi} min) — check the bucket")

    for rid, r in vocab["requirements"].items():
        for cid in r["enforced_by"]:
            if cid not in hard_ids:
                errors.append(f"vocabulary: requirement {rid} cites unknown hard constraint {cid}")
    return errors, warns


def evaluate(ctx: dict, tpl: dict) -> list[dict]:
    a = tpl.get("applies_to", {})
    results = []
    for cid, ckey, akey, kind in CHECKS:
        cval, tval = ctx.get(ckey), a.get(akey, [])
        if kind == "member":
            ok = cval in tval
            missing = None
        else:  # template's required tools must all be available
            missing = sorted(set(tval) - set(cval or []))
            ok = not missing
        results.append({"check_id": cid, "condition": ckey, "context_value": cval,
                        "template_value": tval, "pass": ok,
                        **({"missing": missing} if missing else {})})
    reqs = ctx.get("top_requirements", []) or []
    unmet = [r for r in reqs if r not in tpl.get("guarantees", [])]
    results.append({"check_id": "M6", "condition": "top_requirements",
                    "context_value": reqs, "template_value": tpl.get("guarantees", []),
                    "pass": not unmet, **({"missing": unmet} if unmet else {})})
    return results


def plain(v) -> str:
    """Human wording for a value — no Python reprs in reviewer-facing text."""
    if v is None:
        return "none"
    if isinstance(v, list):
        return ", ".join(map(str, v)) if v else "none"
    return str(v)


def describe_fail(c: dict) -> str:
    cond = c["condition"].replace("_", " ")
    if c["check_id"] in ("M5", "M6"):
        return f"{cond}: missing {plain(c['missing'])}"
    return f"{cond} is {plain(c['context_value'])} (template serves {plain(c['template_value'])})"


def select(ctx_path: Path, templates_dir: Path | None = None) -> tuple[dict, int]:
    ctx = load_yaml(ctx_path)
    errors, warns = validate_context(ctx)
    base = {
        "artifact": "01-template-selection",
        "stage": 1,
        "selector_version": SELECTOR_VERSION,
        "generated": date.today().isoformat(),
        "input": {"path": str(ctx_path.relative_to(REPO)) if ctx_path.is_relative_to(REPO) else str(ctx_path),
                  "sha256": hashlib.sha256(ctx_path.read_bytes()).hexdigest()[:16]},
        "context": ctx,
        "warnings": warns,
    }
    if errors:
        return {**base, "outcome": "invalid_input", "halt": True, "errors": errors,
                "selected_template": None, "new_template_needed": False,
                "rationale": "Input failed validation; no matching was attempted. "
                             "An invalid value is an input error, not evidence that a template is missing."}, 1

    candidates = []
    for tpath in sorted((templates_dir or RULES / "templates").glob("*.yaml")):
        tpl = load_yaml(tpath)
        checks = evaluate(ctx, tpl)
        passed = sum(c["pass"] for c in checks)
        candidates.append({
            "template_id": tpl["template_id"],
            "template_version": tpl.get("template_version"),
            "path": str(tpath.relative_to(REPO)) if tpath.is_relative_to(REPO) else str(tpath),
            "eligible": passed == len(checks),
            "checks_passed": f"{passed}/{len(checks)}",
            "checks": checks,
            "objectives": tpl.get("applies_to", {}).get("objectives", []),
            "untested": tpl.get("untested", []),
        })

    eligible = [c for c in candidates if c["eligible"]]
    for c in candidates:
        c["verdict"] = ("selected" if len(eligible) == 1 and c["eligible"] else
                        "eligible — needs SME choice" if c["eligible"] else "rejected")
        if not c["eligible"]:
            c["reason"] = " · ".join(describe_fail(x) for x in c["checks"] if not x["pass"])

    objective_note = (f"Stated objective: \"{ctx['objective']}\". Recorded for the reviewer; "
                      f"objective is not a selection filter.")

    if len(eligible) == 1:
        e = eligible[0]
        out = {**base, "outcome": "selected", "halt": False,
               "selected_template": e["template_id"], "new_template_needed": False,
               "new_template_rationale": None,
               "rationale": (f"{e['template_id']} is the only template whose declared conditions all "
                             f"hold — {len(e['checks'])} of {len(e['checks'])} checks (setting, delivery "
                             f"context, procedure, duration bucket, tools, requirements). It is designed "
                             f"for: " + "; ".join(f'"{o}"' for o in e['objectives']) + f". {objective_note}")}
        code = 0
    elif not eligible:
        nearest = max(candidates, key=lambda c: int(c["checks_passed"].split("/")[0]), default=None)
        out = {**base, "outcome": "no_match", "halt": True,
               "selected_template": None, "new_template_needed": True,
               "nearest_template": ({"template_id": nearest["template_id"],
                                     "checks_passed": nearest["checks_passed"],
                                     "failed": nearest["reason"],
                                     "note": "For information only. Not selected — Stage 1 never "
                                             "stretches a template past its declared applies_to."}
                                    if nearest else None),
               "new_template_rationale": ("No template covers this context. "
                                          + (f"Closest is {nearest['template_id']} "
                                             f"({nearest['checks_passed']} checks), failing on: "
                                             f"{nearest['reason']}." if nearest else
                                             "The template bank is empty.")),
               "rationale": f"Halted: no template matches. {objective_note}"}
        code = 2
    else:
        out = {**base, "outcome": "ambiguous", "halt": True,
               "selected_template": None, "new_template_needed": False,
               "rationale": (f"Halted: {len(eligible)} templates match "
                             f"({', '.join(e['template_id'] for e in eligible)}). Stage 1 has no "
                             f"automatic tie-break; the SME chooses. {objective_note}")}
        code = 2
    out["candidates_considered"] = candidates
    out["unmet_requirements"] = sorted({r for c in candidates for x in c["checks"]
                                        if x["check_id"] == "M6" for r in x.get("missing", [])})
    return out, code


def render_md(sel: dict) -> str:
    banner = {"selected": "✅ Template selected",
              "no_match": "⛔ HALTED — no template matches; a new template is needed",
              "ambiguous": "⛔ HALTED — more than one template matches; SME must choose",
              "invalid_input": "⛔ HALTED — invalid input"}[sel["outcome"]]
    ctx = sel["context"]
    L = ["<!-- GENERATED from 01-template-selection.json by tools/select_template.py — do not edit -->",
         "", "# Stage 1 — Template Selection", "", f"**{banner}**", ""]
    if sel.get("selected_template"):
        L += [f"**Selected:** `{sel['selected_template']}`", ""]
    L += [f"**Rationale:** {sel['rationale']}", ""]
    if sel.get("new_template_needed"):
        L += [f"**New template needed:** {sel['new_template_rationale']}", ""]
    for w in sel.get("warnings", []):
        L += [f"> ⚠ {w}", ""]
    for e in sel.get("errors", []):
        L += [f"- ✗ {e}"]
    L += ["", "## Context (input)", "", "| Field | Value |", "|---|---|"]
    for k, v in ctx.items():
        L.append(f"| {k.replace('_', ' ').capitalize()} | {plain(v) if v not in (None, []) else '—'} |")
    for c in sel.get("candidates_considered", []):
        L += ["", f"## Candidate: `{c['template_id']}` — {c['verdict']} ({c['checks_passed']} checks)", ""]
        if c.get("reason"):
            L += [f"*Failed on:* {c['reason']}", ""]
        L += ["| Check | Condition | Context | Template | Result |", "|---|---|---|---|---|"]
        for x in c["checks"]:
            def f(v):
                return "—" if v in (None, []) else plain(v)
            L.append(f"| {x['check_id']} | {x['condition'].replace('_', ' ')} | {f(x['context_value'])} | "
                     f"{f(x['template_value'])} | {'pass' if x['pass'] else '**FAIL**'} |")
        if c.get("untested"):
            L += ["", "*Untested for this template:* " + "; ".join(c["untested"])]
    L += ["", f"*Input `{sel['input']['path']}` · sha256 {sel['input']['sha256']} · "
              f"selector {sel['selector_version']} · {sel['generated']}*"]
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("context", type=Path)
    ap.add_argument("--out", type=Path, help="output directory (default: beside the context)")
    ap.add_argument("--templates-dir", type=Path,
                    help="template bank to select from (default: rules/templates/); for tests")
    args = ap.parse_args()
    ctx_path = args.context.resolve()
    out_dir = (args.out or ctx_path.parent).resolve()

    sel, code = select(ctx_path, args.templates_dir.resolve() if args.templates_dir else None)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "01-template-selection.json").write_text(json.dumps(sel, indent=2, ensure_ascii=False) + "\n")
    (out_dir / "01-template-selection.md").write_text(render_md(sel))
    print(f"{sel['outcome']}: {sel.get('selected_template') or '—'}"
          f"{'  (new_template_needed)' if sel.get('new_template_needed') else ''}"
          f"  -> {out_dir.relative_to(REPO) if out_dir.is_relative_to(REPO) else out_dir}")
    for e in sel.get("errors", []):
        print(f"  x {e}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
