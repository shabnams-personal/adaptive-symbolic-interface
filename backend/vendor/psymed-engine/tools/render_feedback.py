#!/usr/bin/env python3
"""Render a Stage 4 question set (04-feedback.json) to the markdown form.

The output is Part 2 of script.md — the whole-script feedback form the SME
fills in. Layout is chosen per section (`numbered`, `stacked`, `table`,
`verdict`) and per question type; no wording lives here, it all comes from
the JSON. Answers already present are shown (☒ for a chosen option), so a
partly answered set renders as a partly filled form.

Usage:
    python3 -I tools/render_feedback.py <04-feedback.json> [-o out.md]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

HEADER = "<!-- GENERATED from {src} by tools/render_feedback.py — do not edit -->"


def box(q, opt_id) -> str:
    return "☒" if q.get("answer") == opt_id else "☐"


def prompt_of(q) -> str:
    return q["prompt"] + (" " + q["context_text"] if q.get("context_text") else "")


def blank(v) -> str:
    return "" if v is None else str(v)


def render(F: dict) -> str:
    by_sec: dict[str, list] = {}
    for q in sorted(F["questions"], key=lambda q: q["order"]):
        by_sec.setdefault(q["section"], []).append(q)
    qs = {q["question_id"]: q for q in F["questions"]}
    r = F["respondent"]
    L = ["# Part 2 — Whole-Script Feedback", "",
         "| Field | Value |", "|---|---|",
         *[f"| {k} |" + (f" {v} |" if v else " |")
           for k, v in (("Case", F["case"]["heading"]), ("Reviewer", r["reviewer"]), ("Date", r["date"]))],
         ""]
    for sec in F["sections"]:
        items = [q for q in by_sec.get(sec["id"], []) if not q.get("parent")]
        L += ["---", "", f"## {sec['title']}", ""]
        lay = sec["layout"]
        if lay == "numbered":
            for i, q in enumerate(items, 1):
                L += [f"**{i}. {prompt_of(q)}**", blank(q["answer"]), ""]
        elif lay == "stacked":
            for q in items:
                L += [f"**{prompt_of(q)}**",
                      "  ".join(f"{box(q, o['id'])} {o['label']}" for o in q["options"]), ""]
                if q.get("allow_comment"):
                    hint = f" ({q['comment_hint']})" if q.get("comment_hint") else ""
                    L += [f"*Comment:{hint}*", blank(q.get("comment")), ""]
        elif lay == "table":
            cols = sec["columns"]
            L += [*sec["intro"].rstrip("\n").split("\n"), "",
                  "| " + " | ".join(cols.values()) + " |",
                  "|" + "---|" * len(cols)]
            for q in items:
                a = q.get("answer") or {}
                L.append("| " + q["prompt"] + " |"
                         + "".join(f" {a[k]} |" if a.get(k) else " |" for k in list(cols)[1:]))
            L.append("")
        elif lay == "verdict":
            for q in items:
                if q["type"] == "single_select":
                    for o in q["options"]:
                        line = f"{box(q, o['id'])} **{o['label']}**"
                        if o.get("detail"):
                            line += " — " + o["detail"]
                        if o.get("followup"):
                            f = qs[o["followup"]]
                            line += " " + " ".join(f"{box(f, x['id'])} {x['label']}" for x in f["options"])
                        L.append(line)
                    L.append("")
                    for child in [c for c in by_sec[sec["id"]]
                                  if (c.get("parent") or {}).get("question") in
                                  {o["followup"] for o in q["options"] if o.get("followup")}
                                  and c["type"] == "open_text"]:
                        L += [f"*{child['prompt']}*", blank(child["answer"]), ""]
                else:
                    L += [f"*{q['prompt']}*", blank(q["answer"])]
        else:
            raise ValueError(f"unknown section layout {lay!r} in section {sec['id']}")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("feedback", type=Path)
    ap.add_argument("-o", "--out", type=Path)
    args = ap.parse_args()
    md = HEADER.format(src=args.feedback.name) + "\n\n" + render(json.loads(args.feedback.read_text()))
    if args.out:
        args.out.write_text(md)
    else:
        print(md, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
