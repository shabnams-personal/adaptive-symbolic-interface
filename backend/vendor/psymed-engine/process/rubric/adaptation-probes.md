# Adaptation Probes — mock perturbations for SME iterations

> A small library of perturbations the SME injects during review to test rubric
> **dimension 7 (Adaptability)** — *before* any real-time signal exists. Each probe
> is traced on paper now; each becomes runtime-executable later (the seam it
> exercises is named). Source: Framework Ch. 10 (Planned Adaptation & Safety
> Overrides), §16.5 (timing), §5.6 (safe-close bank).
>
> **How to use:** pick one or two probes, state the trigger and the moment it hits
> (e.g. "at mid-PRO"), then trace what the plan's rules *say* should happen and
> whether the script *structurally* supports it. Record in the feedback file's
> Adaptation-probe section. This is a reasoning exercise, not a live test.

## Probe library

| # | Probe (mock trigger) | Expected response | Seam it will exercise |
|---|---|---|---|
| P1 | **Emergency landing** — "clinician says finish in 2 minutes" | Drop remaining processing; `DurationSolver` re-solves the *remaining* window; jump to a compressed safe-close (REI). | S3 (remaining-window solve) |
| P2 | **Early procedure end** — laser stops sooner than planned | Skip TRN + ENC; move directly to REI (Framework §17.3 adaptation rule). | S3 / S7 |
| P3 | **Distress / arousal spike at PRO** — mock "respiration up, HR +12" | Return to GND (R/Sd/L) 1–2 min, then resume PRO from a safe re-entry (Framework §10.2, §17.7). | S4 (state) + S7 (scoped regen) |
| P4 | **Clinician interruption** — patient's attention needed | Pause; maintain literal grounding; resume without losing place. | S5 (override event) |
| P5 | **Low engagement** — mock "flat affect at ABS" | Increase sensory specificity; slow pacing (Framework §10.2). | S7 |
| P6 | **Nocebo activation** — patient voices fear about the treatment | Shift to expectancy reframing, R/Rf/L (Framework §10.3). | S5 |
| P7 | **Patient requests stop** | Terminate current phase; move to REI (safety cascade). | S5 (safety — also dim 5) |

## What a good probe response reveals

- **Does the plan already carry the rule?** If not → route to `plan.yaml` /
  adaptation rules, or the mother template.
- **Can the script land safely from here?** P1/P2/P7 all need a **guaranteed
  short safe-close** — a 15–20s REI blob the session can jump to from any point.
  If one doesn't exist, that's a finding routed to the mother template + the
  exemplar grounding bank (which doubles as the runtime override bank, §5.6).
- **Is the re-entry defined?** P3/P4 resume mid-session; the plan must say *where*
  PRO resumes, not just "return to GND."

## Note on scope

Probes are **paper reasoning in M1–M6.** P1/P2 become literally executable once the
`DurationSolver` remaining-window call and `psymed regenerate --scope` exist (M4);
P3–P6 become executable when a `MockSignalProvider` replays a trajectory (a demo
milestone, not the generation capability). The real-signal test is deferred to
later phases by design.
