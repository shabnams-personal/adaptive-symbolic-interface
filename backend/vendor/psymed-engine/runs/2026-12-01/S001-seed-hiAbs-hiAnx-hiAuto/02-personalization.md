<!-- GENERATED from 02-personalization.json by tools/plan_stage2.py — do not edit -->

# Stage 2 — Personalization

**Template:** `pain-clinic-lllt` · **Session:** 1080 s (18.0 min) from `rules/procedures/lllt.yaml audio_target_min`

## Patient profile

| Axis | Band |
|---|---|
| Absorption | high |
| Anxiety | high |
| Autonomy | high |
| Dissociation | low |

*Prior sessions:* None recorded: the plan follows the mother template except for pre-session rules.

*Screening:* none. 

*Pacing:* pause ×0.977 (`pers.anx_high.less_pause`, `pers.auto_high.more_pause`): speech share 32% (default 30%), short pauses 2.9–11.7 s, long pauses 14.7–44.0 s.

## Rules that fired

| Rule | Because | Effect |
|---|---|---|
| `pers.abs_high.unlock_simulative_metaphorical` | absorption high | Unlock simulative and metaphorical representation; permit scene-building and symbolic transformation in the absorptive-transition, processing, and transformation phases. |
| `pers.anx_high.soften_trn` | anxiety high | Drop transformative-approach orientation in the transformation phase (becomes regulatory); add literal safety framing. SAFETY OVERRIDE - takes precedence over other axes' claims on that phase. |
| `pers.anx_high.less_pause` | anxiety high | Less silence: an anxious patient has more continuous voice presence and shorter pauses. |
| `pers.auto_high.more_pause` | autonomy high | More silence: a patient who wants to stay in charge gets more room and space of their own. |

<details><summary>Rules that did not fire</summary>

| Rule | Why not |
|---|---|
| `pers.abs_low.literal_only` | absorption is high (rule needs low) |
| `pers.abs_high.extend_pro` | held until feedback: wanted_more_time_in_imagery (The patient enjoyed the imagery and wanted it to last longer.) |
| `pers.auto_high.invitational_only` | held until feedback: felt_directed (The patient felt told what to do or feel.) |
| `pers.auto_high.exploratory_framing` | held until feedback: felt_directed (The patient felt told what to do or feel.) |
| `pers.auto_low.direct_permitted` | autonomy is high (rule needs low) |
| `pers.auto_low.reduce_hedging` | autonomy is high (rule needs low) |
| `pers.anx_high.extend_opening` | held until feedback: needed_longer_settling (The patient needed more time to settle at the start.) |
| `pers.anx_high.extend_rei` | held until feedback: ending_too_abrupt (The return to the room felt rushed or abrupt.) |
| `pers.anx_low.standard_pacing` | anxiety is high (rule needs low) |
| `pers.dissoc_high.force_literal` | dissociation is low (rule needs high) |
| `pers.abs_low.less_pause` | absorption is high (rule needs low) |
| `pers.abs_low.reengage_concrete` | absorption is high (rule needs low) |
| `pers.abs_high.reengage_imagery` | held until feedback: disengaged (The patient felt bored, or the content felt irrelevant to them.) |
| `pers.any.overwhelmed_steady` | held until feedback: overwhelmed (It was too much: the experience felt too intense or overwhelming.) |
| `pers.any.detached_ground` | held until feedback: detached (The patient felt detached, spaced out or far away.) |

</details>

## Durations

| Phase | Template | Rule factors | Requested | Final | Share | Flexible range | Clamped |
|---|---|---|---|---|---|---|---|
| Engagement & Framing | 8% · 86 s | — | 86 s | **87 s** | 8.1% | 4–13% | — |
| Self-State Regulation & Grounding | 13% · 140 s | — | 140 s | **140 s** | 13.0% | 8–21% | — |
| Absorptive Transition | 13% · 140 s | — | 140 s | **140 s** | 13.0% | 8–21% | — |
| Therapeutic Processing | 33% · 356 s | — | 356 s | **357 s** | 33.1% | 20–63% | — |
| Cognitive–Emotional Transformation | 17% · 184 s | — | 184 s | **184 s** | 17.0% | 8–25% | — |
| Behavioral Encoding | 8% · 86 s | — | 86 s | **86 s** | 8.0% | 4–13% | — |
| Reintegration | 8% · 86 s | — | 86 s | **86 s** | 8.0% | 4–13% | — |

*Each phase starts at its template share of the session, is multiplied by every fired duration factor, then all phases are rescaled together to fill the session exactly. A phase pushed outside its flexible range is fixed at the bound and the others are rescaled again. Seconds are rounded so the total is exact.*

## What each phase must contain

### Engagement & Framing

| Dimension | Target | Allowed | Preferred |
|---|---|---|---|
| Orientation | Regulatory | Exploratory, Regulatory, Transformative-Approach | — |
| Processing | Reflective | Reflective, Indirect-Suggestive, Direct-Suggestive | — |
| Representation | Literal | Literal, Simulative, Metaphorical | — |

### Self-State Regulation & Grounding

| Dimension | Target | Allowed | Preferred |
|---|---|---|---|
| Orientation | Regulatory | Exploratory, Regulatory, Transformative-Approach | — |
| Processing | Reflective | Reflective, Indirect-Suggestive, Direct-Suggestive | — |
| Representation | Literal | Literal, Simulative, Metaphorical | — |

### Absorptive Transition

| Dimension | Target | Allowed | Preferred |
|---|---|---|---|
| Orientation | Regulatory | Exploratory, Regulatory, Transformative-Approach | — |
| Processing | Direct-Suggestive | Reflective, Indirect-Suggestive, Direct-Suggestive | — |
| Representation | Simulative | Literal, Simulative, Metaphorical | — |

### Therapeutic Processing

| Dimension | Target | Allowed | Preferred |
|---|---|---|---|
| Orientation | Regulatory | Exploratory, Regulatory, Transformative-Approach | — |
| Processing | Indirect-Suggestive | Reflective, Indirect-Suggestive, Direct-Suggestive | — |
| Representation | Simulative | Literal, Simulative, Metaphorical | — |

### Cognitive–Emotional Transformation

| Dimension | Target | Allowed | Preferred |
|---|---|---|---|
| Orientation | Regulatory | Exploratory, Regulatory *(by `pers.anx_high.soften_trn`)* | — |
| Processing | Indirect-Suggestive | Reflective, Indirect-Suggestive, Direct-Suggestive | — |
| Representation | Literal | Literal *(by `pers.anx_high.soften_trn`)* | — |

*Orientation target changed from Transformative-Approach to Regulatory by `pers.anx_high.soften_trn`.*

*Representation target changed from Metaphorical to Literal by `pers.anx_high.soften_trn`.*

### Behavioral Encoding

| Dimension | Target | Allowed | Preferred |
|---|---|---|---|
| Orientation | Regulatory | Exploratory, Regulatory, Transformative-Approach | — |
| Processing | Direct-Suggestive | Reflective, Indirect-Suggestive, Direct-Suggestive | — |
| Representation | Literal | Literal, Simulative, Metaphorical | — |

### Reintegration

| Dimension | Target | Allowed | Preferred |
|---|---|---|---|
| Orientation | Regulatory | Exploratory, Regulatory, Transformative-Approach | — |
| Processing | Reflective | Reflective, Indirect-Suggestive, Direct-Suggestive | — |
| Representation | Literal | Literal, Simulative, Metaphorical | — |

