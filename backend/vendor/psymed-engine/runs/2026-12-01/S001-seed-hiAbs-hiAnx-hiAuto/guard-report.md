<!-- GENERATED from guard-report.json by tools/render_artifact.py — do not edit -->

# Guard report — does the run reconcile?

| Field | Value |
|---|---|
| artifact | guard-report |
| stage | 3 |
| generated | 2026-12-02 |
| title | Guard report — does the run reconcile? |
| run | runs/2026-12-01/S001-seed-hiAbs-hiAnx-hiAuto |
| draft | — |
| note | Guards annotate, never fix. Operator artifact; not part of the SME packet. |

## summary

| Field | Value |
|---|---|
| pass | 12 |
| warn | 3 |
| fail | 0 |

## checks

| check_id | check | status | detail |
|---|---|---|---|
| G1 | phases present, in order | pass | all 7 phases, in template order |
| G2 | durations match the plan | pass | every phase within 5 s of plan; session 1080 s vs plan 1080 s |
| G3 | dimensions inside allowed values | pass | every passage inside its phase's allowed values |
| G4 | departures from target declared | pass | 12 departure(s), all declared: S001_B002 processing, S001_B003 processing, S001_B004 processing, S001_B005 processing, S001_B006 processing, S001_B007 processing, S001_B008 representation, S001_B012 representation, S001_B015 orientation, S001_B015 processing, S001_B017 processing, S001_B017 representation |
| G5 | provenance valid and complete | pass | PASS — 21 passages, 16 sources; every source was eligible for its phase (twin: 02-provenance.md) · sources by use mode (an original passage counts once): {'original': 5, 'adapted': 14, 'inspired': 2} |
| G6 | pauses | warn | none over 45 s (longest 39 s). outside the usual ranges: S001_B021 end 14 s |
| G7 | hard-constraint lexemes | pass | none of 19 lexemes in the spoken text |
| G8 | wording a generation note asks to minimize | pass | no generation note names phrases |
| G9 | passage bands | warn | passages per phase outside [1, 3]: {'PRO': 5}. words outside [20, 60]: {'S001_B003': 13, 'S001_B005': 17, 'S001_B012': 11, 'S001_B014': 150, 'S001_B016': 92, 'S001_B020': 17} |
| G10 | speech fraction | pass | 32% (default 30%, acceptable 25%–45%); 736 words against a budget of 717 |
| G11 | rationale on every passage | pass | all 21 passages |
| G12 | no codes in the SME file | pass | no phase or dimension codes in script.md |
| G13 | script.md is freshly rendered | pass | matches script.json in the delivery layout exactly |
| G14 | timing checker on script.md | pass | PASS - every passage and the session total reconcile. |
| G15 | assembly (assemble-and-smooth) | warn | 14 of 21 passages built from verbatim or adapted snippets (67%; minimum 70%) · verbatim 0, adapted 14, inspired 2, original 5 |
