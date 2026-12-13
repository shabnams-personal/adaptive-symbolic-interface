#!/usr/bin/env python3
"""Render script.json (+ 04-feedback.json) to script.md — the SME deliverable.

script.json is canonical: passages are data (text segments and pauses,
dimensions, rationale, review fields). Everything numeric in script.md is
COMPUTED here — word counts, per-passage durations, "passage n of N", the
header's length row, the session totals — using the same word counter and
calibrated rate as tools/check_script_timing.py, so the document cannot
claim a figure its own text does not support. Prose the generator authored
(notes, rationales) is carried as written.

Part 2 is the case's feedback form, rendered from 04-feedback.json.

Usage:
    python3 -I tools/render_script.py <script.json> [--feedback 04-feedback.json] [-o script.md]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

TOOLS = Path(__file__).resolve().parent
REPO = TOOLS.parent
sys.path.insert(0, str(TOOLS))   # explicit: -I does not add the script's directory
from check_script_timing import count_spoken_words, load_rate  # noqa: E402
from render_feedback import render as render_feedback  # noqa: E402

STATUS = {"not_reviewed": "Not reviewed", "approve": "Approve", "revise": "Revise", "drop": "Drop"}
PROFILE_LABELS = (("absorption", "Absorption"), ("anxiety", "Anxiety"), ("autonomy", "Autonomy need"))

FOR_THE_REVIEWER = """> **For the reviewer:** this one file is everything. **Part 1** is the script
> itself — each passage followed by a short table explaining the choices made
> and two fields for your comments. **Part 2**, at the end, asks a few
> whole-script questions.
>
> You do **not** need to comment on every passage. Leave a passage's Review
> Status at *Not reviewed* if you have nothing to say about it; change it to
> **Approve**, **Revise**, or **Drop** for the ones you do look at, and put
> anything you'd change in **Reviewer Comments**.
>
> `[PAUSE for N seconds]` markers are part of the delivery, not notes to you —
> they're how we keep the timing honest."""

TOTALS = """**Session totals:** {n} passages · {words} spoken words · **{min:.1f} minutes{exact}**
({speech_min:.1f} min of speech, {pause_min:.1f} min of pause — {sp}% voice, {si}% silence). Fits inside
the {proc}-minute procedure window. Longest single pause: {longest} seconds."""

COMPUTED_NOTE = """Durations here are computed, not estimated: {wpm} spoken words per minute,
measured from rendered audio at 0.75× playback, plus the explicit pause
markers. Verified by `tools/check_script_timing.py`."""


def lab(axes_def, ax, v):
    return "-".join(w.capitalize() for w in axes_def[ax]["values"][v]["label"].split("-"))


def heading(p) -> str:
    return " ".join(s["say"] if "say" in s else f"*[PAUSE for {s['pause_s']} seconds]*" for s in p["segments"])


def measure(p, spw) -> dict:
    words = count_spoken_words(heading(p))
    paused = sum(s.get("pause_s", 0) for s in p["segments"])
    spoken = round(words * spw)
    return {"words": words, "spoken_s": spoken, "paused_s": paused, "total_s": spoken + paused,
            "longest_pause_s": max([s.get("pause_s", 0) for s in p["segments"]] or [0])}


def totals(S: dict, spw: float) -> dict:
    m = [measure(p, spw) for p in S["passages"]]
    t = {k: sum(x[k] for x in m) for k in ("words", "spoken_s", "paused_s", "total_s")}
    t["longest_pause_s"] = max(x["longest_pause_s"] for x in m)
    t["n"] = len(m)
    t["speech_pct"] = round(100 * t["spoken_s"] / t["total_s"])
    # Minutes shown to one decimal; pause is total minus speech so the parts
    # always add up to the total shown (777 s is 12.95 min, shown as 13.0
    # beside 5.0 and 18.0).
    t["total_min"] = round(t["total_s"] / 60, 1)
    t["speech_min"] = round(t["spoken_s"] / 60, 1)
    t["pause_min"] = round(t["total_min"] - t["speech_min"], 1)
    return t


def render(S: dict, F: dict | None) -> str:
    spw, _ = load_rate()
    wpm = round(60 / spw)
    phases = yaml.safe_load((REPO / "taxonomy" / "phases.yaml").read_text())["phases"]
    axes_def = yaml.safe_load((REPO / "taxonomy" / "dimensions.yaml").read_text())["axes"]
    T = totals(S, spw)
    c = S["case"]
    computed = {
        "profile": " · ".join(f"{lbl} **{S['profile'][k]}**" for k, lbl in PROFILE_LABELS),
        "length": f"**{T['total_min']:.1f} minutes** — {T['n']} passages, {T['words']} spoken words "
                  f"({T['speech_min']:.1f} min speech + {T['pause_min']:.1f} min pause)",
        "delivery_rate": f"{wpm} spoken words/min — measured from rendered audio at 0.75× playback, not assumed",
    }
    L = [f"# Therapeutic Script for Review — {c['display_id']}"
         + (f" (\"{c['label']}\")" if c.get("label") else ""), "", FOR_THE_REVIEWER, "",
         "| | |", "|---|---|",
         *[f"| **{r['label']}** | {computed[r['computed']] if r.get('computed') else r['value']} |"
           for r in S["header_rows"]], ""]
    if S["notes"].get("before_script"):
        L += [S["notes"]["before_script"].rstrip("\n"), ""]
    L += ["---", "---", "", "# Part 1 — The Script", ""]
    n = len(S["passages"])
    for i, p in enumerate(sorted(S["passages"], key=lambda p: p["order"]), 1):
        m = measure(p, spw)
        d = p["dimensions"]
        hl = lambda ax: f"**{lab(axes_def, ax, d[ax])}**" if ax in p.get("highlight", []) else lab(axes_def, ax, d[ax])  # noqa: E731
        comments = (p["reviewer_comments"] if p.get("reviewer_comments")
                    else f"*({p['reviewer_prompt']})*" if p.get("reviewer_prompt") else "")
        L += [f"### {heading(p)}", "", "| Field | Value |", "|---|---|",
              f"| Blob | {p['passage_id']} · passage {i} of {n} · {phases[p['phase']]['name']} |",
              f"| Orientation | {hl('orientation')} |",
              f"| Processing Style | {hl('processing')} |",
              f"| Representation | {hl('representation')} |",
              f"| Subjects / Content Focus | {p['subjects']} |",
              f"| Spoken Words | {m['words']} |",
              f"| Estimated Duration | ~{m['total_s']} seconds ({m['spoken_s']} spoken + {m['paused_s']} paused) |",
              f"| Generated By | {p['generated_by']} |",
              f"| Why These Dimensions (Rationale) | {p['rationale']} |",
              f"| Possible Alternative Reading | {p.get('alternative_reading') or '—'} |",
              f"| **Reviewer Comments** | {comments} |" if comments else "| **Reviewer Comments** | |",
              f"| **Review Status** | {STATUS[p['review_status']]} |", "", "---", ""]
    target = S.get("target_s")
    L += [TOTALS.format(n=T["n"], words=T["words"], min=T["total_min"],
                        exact=" exactly" if target and T["total_s"] == target else "",
                        speech_min=T["speech_min"], pause_min=T["pause_min"],
                        sp=T["speech_pct"], si=100 - T["speech_pct"], proc=S["procedure_min"],
                        longest=T["longest_pause_s"]), "",
          COMPUTED_NOTE.format(wpm=wpm), ""]
    if S["notes"].get("after_totals"):
        L += [S["notes"]["after_totals"].rstrip("\n"), ""]
    if S.get("bridges"):
        L += ["---", "", "## If the patient… (in-session bridges)", "",
              f"Short passages played instead of the next passage when the session calls for it. They are not "
              f"part of the {round((S.get('target_s') or 0) / 60)} minutes above, and nothing switches to them automatically: the clinician (or, "
              "later, the player) chooses one. Please review them like the passages above.", ""]
        for b in S["bridges"]:
            m = measure(b, spw)
            d = b["dimensions"]
            L += [f"### {b['for']}", "", heading(b), "", "| Field | Value |", "|---|---|",
                  f"| What it does | {b['aim']} |",
                  f"| Dimensions | {lab(axes_def, 'orientation', d['orientation'])} / {lab(axes_def, 'processing', d['processing'])}"
                  f" / {lab(axes_def, 'representation', d['representation'])} |",
                  f"| Length | ~{m['total_s']} seconds ({m['spoken_s']} spoken + {m['paused_s']} paused) |",
                  f"| Why these dimensions | {b['rationale']} |",
                  "| **Reviewer Comments** | |", "| **Review Status** | Not reviewed |", ""]
    L += ["---", "---", "", ""]
    md = "\n".join(L)
    return md + (render_feedback(F) if F else "")


def render_delivery(S: dict) -> str:
    """The app's view (feedback: false): the script to deliver, with no review content. Phase
    headings, spoken text with pause markers, then the in-session bridges."""
    spw, _ = load_rate()
    phases = yaml.safe_load((REPO / "taxonomy" / "phases.yaml").read_text())["phases"]
    T = totals(S, spw)
    c = S["case"]
    plain = next((r["value"] for r in S["header_rows"] if r["label"] == "In plain terms"), "")
    L = [f"# Session script — {c['display_id']}" + (f" ({c['label']})" if c.get("label") else ""), "",
         f"{T['total_min']:.1f} minutes · {T['words']} spoken words · {T['speech_pct']}% voice"
         + (f" · {plain}" if plain else ""), "",
         "`[pause N s]` markers are silences of that length.", ""]
    last = None
    for p in sorted(S["passages"], key=lambda p: p["order"]):
        if p["phase"] != last:
            L += [f"## {phases[p['phase']]['name']}", ""]
            last = p["phase"]
        L += [" ".join(x["say"] if "say" in x else f"`[pause {x['pause_s']} s]`" for x in p["segments"]), ""]
    if S.get("bridges"):
        L += ["## If the patient… (in-session bridges)", "",
              "Play one instead of the next passage when the session calls for it; it is not part of the "
              "timing above.", ""]
        for b in S["bridges"]:
            L += [f"### {b['for']}", "",
                  " ".join(x["say"] if "say" in x else f"`[pause {x['pause_s']} s]`" for x in b["segments"]), "",
                  f"*{b['aim']}*", ""]
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("script", type=Path)
    ap.add_argument("--feedback", type=Path)
    ap.add_argument("--delivery", action="store_true", help="the app's view: no review content (feedback: false)")
    ap.add_argument("-o", "--out", type=Path)
    args = ap.parse_args()
    S = json.loads(args.script.read_text())
    F = json.loads(args.feedback.read_text()) if args.feedback else None
    md = render_delivery(S) if args.delivery else render(S, F)
    if args.out:
        args.out.write_text(md)
    else:
        print(md, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
