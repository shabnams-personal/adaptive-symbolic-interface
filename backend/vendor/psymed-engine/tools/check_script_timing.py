#!/usr/bin/env python3
"""Validate the duration arithmetic in a generated script.md.

Recomputes every passage's spoken time from its actual word count using the
calibrated rate in rules/delivery-timing.yaml, adds its [PAUSE for N
seconds] markers, and compares against what the script claims. Catches the
failure mode that produced the first R011 draft: durations derived from an
assumed speech rate rather than a measured one.

Usage:
    python3 -I tools/check_script_timing.py <path/to/script.md> [--target-min 18]
                                            [--facts out.json]

--facts writes the measured totals (speech fraction, longest pause, ...) as
JSON, for Stage 4's pacing question. Transitional: once script.json exists
these come from it rather than from parsing markdown.

Exit 0 if every passage and the session total reconcile within tolerance.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TIMING_FILE = REPO / "rules" / "delivery-timing.yaml"

TOLERANCE_SEC = 2          # per passage, absorbs rounding
SESSION_TOLERANCE_SEC = 10  # whole session


def load_rate() -> tuple[float, int]:
    """Read seconds_per_word and max_single_pause from the timing config.

    Parsed with regex rather than PyYAML so the checker has no dependency and
    cannot fail for an unrelated reason mid-review.
    """
    text = TIMING_FILE.read_text()
    m = re.search(r"seconds_per_word:\s*([0-9.]+)", text)
    if not m:
        sys.exit(f"could not find seconds_per_word in {TIMING_FILE}")
    spw = float(m.group(1))
    m2 = re.search(r"max_single_pause_seconds:\s*(\d+)", text)
    max_pause = int(m2.group(1)) if m2 else 10**6
    return spw, max_pause


def count_spoken_words(heading: str) -> int:
    """Word count of a passage heading, excluding pause markers and markup."""
    text = re.sub(r"\*?\[PAUSE for \d+ seconds\]\*?", " ", heading)
    text = text.lstrip("#").replace("*", " ").replace("_", " ")
    # Count tokens containing at least one letter or digit; em-dashes and
    # standalone punctuation do not count as words.
    return len([t for t in text.split() if re.search(r"[0-9A-Za-z]", t)])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("script", type=Path)
    ap.add_argument("--target-min", type=float, default=None,
                    help="expected session length in minutes")
    ap.add_argument("--facts", type=Path, default=None,
                    help="write measured totals as JSON to this path")
    args = ap.parse_args()

    spw, max_pause = load_rate()
    raw = args.script.read_text()
    body = raw.split("# Part 2")[0]  # feedback form carries no script content
    body = body.split("## If the patient")[0]  # the in-session bridges are not part of the session's timeline

    # Split into passages on '### ' headings.
    chunks = re.split(r"\n(?=### )", body)
    passages = [c for c in chunks if c.lstrip().startswith("### ")]

    errors: list[str] = []
    warnings: list[str] = []
    tot_claimed = tot_spoken = tot_paused = tot_words = 0
    longest_pause = 0

    print(f"Rate: {spw} s/word ({round(60/spw)} wpm) from rules/delivery-timing.yaml")
    print(f"Passages found: {len(passages)}\n")
    print(f"{'#':<3} {'words':>5} {'spoken':>7} {'pause':>6} {'total':>6} {'claimed':>8}  ok")
    print("-" * 52)

    for i, chunk in enumerate(passages, 1):
        heading = chunk.split("\n")[0]
        words = count_spoken_words(heading)
        pauses = [int(x) for x in re.findall(r"PAUSE for (\d+) seconds", heading)]
        spoken = round(words * spw)
        total = spoken + sum(pauses)

        claim = re.search(
            r"Estimated Duration \| ~(\d+) seconds \((\d+) spoken \+ (\d+) paused\)",
            chunk)
        if not claim:
            errors.append(f"passage {i}: no parseable 'Estimated Duration' row")
            print(f"{i:<3} {words:>5} {spoken:>7} {sum(pauses):>6} {total:>6} {'MISSING':>8}  NO")
            continue

        c_tot, c_spoken, c_paused = (int(g) for g in claim.groups())
        ok = (abs(c_tot - total) <= TOLERANCE_SEC
              and abs(c_spoken - spoken) <= TOLERANCE_SEC
              and c_paused == sum(pauses))
        print(f"{i:<3} {words:>5} {spoken:>7} {sum(pauses):>6} {total:>6} {c_tot:>8}  "
              f"{'ok' if ok else 'NO'}")

        if c_paused != sum(pauses):
            errors.append(f"passage {i}: claims {c_paused}s paused, markers sum to {sum(pauses)}s")
        if abs(c_spoken - spoken) > TOLERANCE_SEC:
            errors.append(f"passage {i}: claims {c_spoken}s spoken, {words} words at "
                          f"{round(60/spw)} wpm = {spoken}s")
        if abs(c_tot - total) > TOLERANCE_SEC:
            errors.append(f"passage {i}: claims {c_tot}s total, computed {total}s")

        # Declared word count, if present, must match the actual text.
        wc = re.search(r"Spoken Words \| (\d+)", chunk)
        if wc and abs(int(wc.group(1)) - words) > 1:
            errors.append(f"passage {i}: 'Spoken Words' says {wc.group(1)}, counted {words}")

        longest_pause = max([longest_pause, *pauses])
        for p in pauses:
            if p > max_pause:
                warnings.append(f"passage {i}: {p}s pause exceeds the "
                                f"{max_pause}s single-pause limit")

        tot_claimed += c_tot
        tot_spoken += spoken
        tot_paused += sum(pauses)
        tot_words += words

    computed = tot_spoken + tot_paused
    print("-" * 52)
    print(f"{'ALL':<3} {tot_words:>5} {tot_spoken:>7} {tot_paused:>6} {computed:>6} {tot_claimed:>8}")
    print(f"\nSession: {computed} s = {computed/60:.1f} min "
          f"({tot_spoken/60:.1f} speech + {tot_paused/60:.1f} silence)")
    if computed:
        print(f"Speech fraction: {tot_spoken/computed:.0%}")

    if args.target_min is not None:
        target = args.target_min * 60
        delta = computed - target
        verdict = "ok" if abs(delta) <= SESSION_TOLERANCE_SEC else "OFF TARGET"
        print(f"Target: {args.target_min} min ({target:.0f} s) -> "
              f"delta {delta:+.0f} s  [{verdict}]")
        if abs(delta) > SESSION_TOLERANCE_SEC:
            short = -delta
            errors.append(
                f"session is {abs(delta):.0f}s "
                f"{'short of' if delta < 0 else 'over'} the {args.target_min}-min target; "
                f"to close it add {abs(round(short / spw))} words "
                f"or {abs(round(short))}s of pause"
                if delta < 0 else
                f"session is {delta:.0f}s over the {args.target_min}-min target; "
                f"cut {round(delta / spw)} words or {round(delta)}s of pause")

    if args.facts and computed:
        args.facts.write_text(json.dumps({
            "source": str(args.script), "passages": len(passages), "spoken_words": tot_words,
            "session_s": computed, "speech_s": tot_spoken, "pause_s": tot_paused,
            "speech_pct": round(100 * tot_spoken / computed),
            "silence_pct": 100 - round(100 * tot_spoken / computed),
            "longest_pause_s": longest_pause, "reconciles": not errors}, indent=2) + "\n")

    if warnings:
        print("\nWARNINGS:")
        for w in warnings:
            print(f"  ! {w}")

    if errors:
        print(f"\nFAIL - {len(errors)} problem(s):")
        for e in errors:
            print(f"  x {e}")
        return 1

    print("\nPASS - every passage and the session total reconcile.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
