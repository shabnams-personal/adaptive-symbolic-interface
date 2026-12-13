<!-- GENERATED from 01-template-selection.json by tools/select_template.py — do not edit -->

# Stage 1 — Template Selection

**✅ Template selected**

**Selected:** `pain-clinic-lllt`

**Rationale:** pain-clinic-lllt is the only template whose declared conditions all hold — 6 of 6 checks (setting, delivery context, procedure, duration bucket, tools, requirements). It is designed for: "Reduce procedural anxiety and pain during treatment". Stated objective: "Reduce procedural anxiety and pain during treatment". Recorded for the reviewer; objective is not a selection filter.


## Context (input)

| Field | Value |
|---|---|
| Clinical setting | pain-clinic |
| Delivery context | clinic |
| Procedure | lllt |
| Objective | Reduce procedural anxiety and pain during treatment |
| Duration bucket | standard |
| Tools available | audio |
| Top requirements | patient-stays-responsive, no-deep-dissociation |

## Candidate: `pain-clinic-lllt` — selected (6/6 checks)

| Check | Condition | Context | Template | Result |
|---|---|---|---|---|
| M1 | clinical setting | pain-clinic | pain-clinic | pass |
| M2 | delivery context | clinic | clinic | pass |
| M3 | procedure | lllt | lllt | pass |
| M4 | duration bucket | standard | standard | pass |
| M5 | tools available | audio | audio | pass |
| M6 | top requirements | patient-stays-responsive, no-deep-dissociation | patient-stays-responsive, no-deep-dissociation, interruptible-by-clinician | pass |

*Untested for this template:* duration bucket `short` — flex minimums sum to 56% of a 15-min session (~8.4 min), so it may fit, but no case has run there

*Input `runs/2026-12-01/S001-seed-hiAbs-hiAnx-hiAuto/00-context.yaml` · sha256 54bf3a97add8e3c3 · selector v1 · 2026-12-02*
