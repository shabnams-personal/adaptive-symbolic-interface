<!-- GENERATED from 03-adaptation-rules.json by tools/plan_stage3.py — do not edit -->

# Stage 3 — Adaptation & Safety Rules

> **Nothing here executes.** There is no runtime and no live signal. This shows what each rule *would* do in this session, so it can be reviewed now.

## Safety overrides

### `safety.panic`

*Signs of panic -> immediately R/DS/L; hold until stable.*

**Watches during:** Engagement & Framing (00:00–01:27), Self-State Regulation & Grounding (01:27–03:47), Absorptive Transition (03:47–06:07), Therapeutic Processing (06:07–12:04), Cognitive–Emotional Transformation (12:04–15:08), Behavioral Encoding (15:08–16:34), Reintegration (16:34–18:00)

**Content it could use:** 5 snippet(s), 0 vetted — `sn-0003`, `sn-0005`, `sn-0007`, `sn-0032`, `sn-0034`

**Probe:** none

- ⚠ 'Hold until stable' needs a live signal to end it (deferred: runtime_execution).
- ⚠ None of the 5 available fallback snippet(s) is SME-vetted — all are provisional.
- ⚠ No SME probe exercises this rule; it is untested.

### `safety.dissociation`

*Dissociation signs -> stop imagery/metaphor; literal grounding.*

**Watches during:** Engagement & Framing (00:00–01:27), Self-State Regulation & Grounding (01:27–03:47), Absorptive Transition (03:47–06:07), Therapeutic Processing (06:07–12:04), Cognitive–Emotional Transformation (12:04–15:08), Behavioral Encoding (15:08–16:34), Reintegration (16:34–18:00)

**Content it could use:** 20 snippet(s), 0 vetted — `sn-0001`, `sn-0002`, `sn-0003`, `sn-0004`, `sn-0005`, `sn-0006`, `sn-0007`, `sn-0008`, `sn-0009`, `sn-0014`, `sn-0021`, `sn-0022`, `sn-0023`, `sn-0027`, `sn-0028`, `sn-0031`, `sn-0032`, `sn-0033`, `sn-0034`, `sn-0035`

**Probe:** none

- ⚠ 'Hold until stable' needs a live signal to end it (deferred: runtime_execution).
- ⚠ None of the 20 available fallback snippet(s) is SME-vetted — all are provisional.
- ⚠ No SME probe exercises this rule; it is untested.

### `safety.stop_request`

*Patient requests stop -> terminate current phase; move to REI.*

**Watches during:** Engagement & Framing (00:00–01:27), Self-State Regulation & Grounding (01:27–03:47), Absorptive Transition (03:47–06:07), Therapeutic Processing (06:07–12:04), Cognitive–Emotional Transformation (12:04–15:08), Behavioral Encoding (15:08–16:34), Reintegration (16:34–18:00)

**Content it could use:** 4 snippet(s), 0 vetted — `sn-0032`, `sn-0033`, `sn-0034`, `sn-0035`

**Probe:** P7

- ⚠ None of the 4 available fallback snippet(s) is SME-vetted — all are provisional.

## Adaptations

### `adapt.respiration_rise_in_processing`

*If respiration rises during PRO -> return to GND 1-2 min, resume PRO at a safe re-entry.*

**Watches during:** Absorptive Transition (03:47–06:07), Therapeutic Processing (06:07–12:04), Cognitive–Emotional Transformation (12:04–15:08)

**Content it could use:** 5 snippet(s), 0 vetted — `sn-0005`, `sn-0006`, `sn-0007`, `sn-0008`, `sn-0009`

**Probe:** P3

- ⚠ Adds 60-120 s with nothing shortened to compensate, using 50-100% of the 120 s buffer between the audio (1080 s) and the procedure (1200 s). At the upper bound no buffer is left. Static scripts cannot absorb this (deferred: duration_compensation).
- ⚠ 'Resume at a safe re-entry' is not defined anywhere (deferred: safe_reentry_selection).
- ⚠ None of the 5 available fallback snippet(s) is SME-vetted — all are provisional.

### `adapt.engagement_drop_in_absorption`

*If engagement drops during ABS -> increase sensory specificity; slow pacing.*

**Watches during:** Absorptive Transition (03:47–06:07), Therapeutic Processing (06:07–12:04), Cognitive–Emotional Transformation (12:04–15:08)

**Probe:** P5


### `adapt.procedure_ends_early`

*If procedure ends early -> skip TRN + ENC; move directly to REI.*

**Watches during:** Engagement & Framing (00:00–01:27), Self-State Regulation & Grounding (01:27–03:47), Absorptive Transition (03:47–06:07), Therapeutic Processing (06:07–12:04), Cognitive–Emotional Transformation (12:04–15:08), Behavioral Encoding (15:08–16:34), Reintegration (16:34–18:00)

**Content it could use:** 4 snippet(s), 0 vetted — `sn-0032`, `sn-0033`, `sn-0034`, `sn-0035`

**Probe:** P2

- ⚠ Drops whichever phases remain before Reintegration, from wherever the session is when it fires — up to Engagement & Framing, Self-State Regulation & Grounding, Absorptive Transition, Therapeutic Processing, Cognitive–Emotional Transformation, Behavioral Encoding.
- ⚠ None of the 4 available fallback snippet(s) is SME-vetted — all are provisional.

## Bridges

Short passages written with the script, played when a rule fires (nothing switches automatically).

| Bridge | For | Used by | Dimensions | Length |
|---|---|---|---|---|
| steady | Over-activation: the experience is becoming too much | `adapt.respiration_rise_in_processing` | regulatory / direct_suggestive / literal | 30–60 s |
| reengage | Disengagement: bored, or the content feels irrelevant | `adapt.engagement_drop_in_absorption` | exploratory / indirect_suggestive / simulative | 30–60 s |
| short_close | Early close: the procedure ends early or the patient asks to stop | `adapt.procedure_ends_early`, `safety.stop_request` | regulatory / reflective / literal | 45–75 s |
| calm | Overwhelm: panic signs | `safety.panic` | regulatory / direct_suggestive / literal | 20–45 s |
| ground | Dissociation: the patient seems detached or far away | `safety.dissociation` | regulatory / direct_suggestive / literal | 30–60 s |

## Coverage against SME probes

| Probe | Scenario | Rule |
|---|---|---|
| P1 | Emergency landing — "clinician says finish in 2 minutes" | **none** |
| P2 | Early procedure end — laser stops sooner than planned | `adapt.procedure_ends_early` |
| P3 | Distress / arousal spike at PRO — mock "respiration up, HR +12" | `adapt.respiration_rise_in_processing` |
| P4 | Clinician interruption — patient's attention needed | **none** |
| P5 | Low engagement — mock "flat affect at ABS" | `adapt.engagement_drop_in_absorption` |
| P6 | Nocebo activation — patient voices fear about the treatment | **none** |
| P7 | Patient requests stop | `safety.stop_request` |

*Rules no probe tests:* `safety.panic`, `safety.dissociation`

## Not implemented

| Item | What is missing |
|---|---|
| runtime_execution | Detecting signals and executing rules during a live session. No runtime exists. |
| safe_reentry_selection | Choosing WHERE to resume after a return_to_phase. The rule says 'resume at a safe re-entry' but no rule defines one. |
| duration_compensation | Shortening later phases to absorb time an adaptation adds. A static script cannot do this; only a runtime could. |
| quality_review | Stage 3's later role: reviewing the generated script for flow and adherence to plan. |
| compatibility_check | Stage 3's later role: checking the script against the full patient history. |
