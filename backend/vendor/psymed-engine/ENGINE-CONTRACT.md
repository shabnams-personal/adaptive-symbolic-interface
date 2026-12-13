# Engine contract: what an app sends, runs and reads

> 2026-12-02. For the app developer and their coding agent. The engine is this
> repository's Python: it turns a clinic spec and a client spec into a session
> plan and a spoken script (with in-session bridges), calling LLMs where they add
> the most value. Everything else (login, pages, psychological surveys and their
> scoring, clinical questions, storage, approval, user management, audio) belongs
> to the app.

## 0. Integration in brief

**Use fast mode. It makes no model call: no credentials, no cost, about 1–3 seconds.** The package
ships a library of 16 stored first-session scripts (one per combination of the four psychology
bands). For a request, the engine serves the stored script for the plan, or rebuilds one by code
from stored passages (other session lengths, other limits), re-fits the pauses to the session length
and runs every deterministic check. In every run folder the app writes:

```yaml
# 00-run.yaml
case_id: <your session id>
mode: fast
on_miss: reconstruct    # no exact stored script: rebuild one from stored passages by code (default), else `preparing`
feedback: false         # no SME review content (the app handles user feedback itself)
```

Then, for each session:

1. Create a run folder; write `00-context.yaml` (clinic spec), `00-profile.yaml`
   (client spec, with the patient's first name if you want it spoken) and `00-run.yaml` (above).
2. Run `.venv/bin/python -I tools/run_case.py <folder>` as a background job.
3. Poll `run-status.json` until `status` is not `running` (section 3).
4. On `done`: read `script.json` (passages, spoken text, pause seconds, bridges) and show or play it
   after your expert gate. On `preparing`: no script could be built now; show "preparing" and tell us
   (the plan is queued in `library/queue.jsonl`). On `halted`: show the reason from
   `01-template-selection.md` or `run-status.json`. On `failed`: log and alert.

**What the library covers, and what it does not.**
- Covered: the LLLT pain-clinic context in the `standard` duration bucket (procedure 15–25 min;
  tested at 25, 20 and 15 min) for any psychology bands, with screening and feedback signals.
- Not covered: the `brief`, `short` and `extended` buckets (procedures under 15 min or over 25) have no
  template yet and **halt at Stage 1** (exit 3). Other clinical settings have no template.
- The stored scripts are **engine test content, not approved by a clinical expert** (section 6).

Never edit `rules/`, `prompts/`, `bank/`, `taxonomy/` or `library/`; credentials (only needed for
the optional modes) from the environment only. The patient's first name is the one identifier
the engine accepts, and only as described in section 2.

## 1. The boundary

| The app owns | The engine owns |
|---|---|
| Surveys and clinical questions, and scoring them into **bands** (low/high) | Choosing a mother template; personalizing the plan from the bands |
| Where run folders live; who may see them; approval before patient use | Assembling and writing the script; deterministic and safety checks |
| Which model to use, by cost and access (section 5) | Calling the model; caching every response |
| Collecting feedback after sessions and passing it in as `prior_sessions` | Applying that feedback to the next session's plan |
| Playing the script and offering the bridges during the session | Writing both as data |

The engine keeps its own configuration in the repo: `rules/`, `prompts/`,
`bank/`, `taxonomy/`. A change there is an engine release.

## 2. A run folder: three input files

One folder per session, **anywhere on disk**.

### `00-context.yaml`: the clinic spec (required)

| Field | Required | Values |
|---|---|---|
| `clinical_setting` | yes | `pain-clinic`, `oncology`, `surgery`, `rehabilitation`, `primary-care`, `home-practice` |
| `delivery_context` | yes | `clinic`, `home` |
| `procedure` | yes | a file in `rules/procedures/` (today `lllt`), or `null` |
| `objective` | yes | free text, informs the rationale |
| `duration_bucket` | yes | `brief` (5–10 min), `short` (10–15), `standard` (15–25), `extended` (25–40) |
| `tools_available` | yes | list of `audio`, `immersive-audio`, `vr` |
| `top_requirements` | no | list of `patient-stays-responsive`, `no-deep-dissociation`, `interruptible-by-clinician` |
| `procedure_duration_min` | no | minutes; default from the procedure file (LLLT 20) |
| `audio_target_min` | no | minutes of audio, at most the procedure's length; default from the procedure file (LLLT 18) |

Allowed values live in `rules/context-vocabulary.yaml` and
`rules/duration-buckets.yaml`. A wrong value halts Stage 1 with a message that
names it and suggests the closest valid value.

### `00-profile.yaml`: the client spec (required)

```yaml
psychology:            # the app's survey results, already scored into bands
  absorption: high     # low | high
  anxiety: high        # low | high
  autonomy: high       # low | high (need to feel in control)
  dissociation: low    # low | high; optional, default low
prior_sessions:        # optional: feedback after earlier sessions, oldest first
  - date: 2026-11-20
    feedback: [disengaged]   # one or more signal ids, below
client:                # optional: the patient's first name, for the script (below)
  first_name: Ana
screening:             # optional: from the app's clinical intake
  phobias: [spiders, heights]          # spiders, snakes, insects, heights, deep_water, enclosed_spaces, darkness
  avoidances: [crowds]                 # crowds, dirt
  ptsd_topics: [medical]               # medical, accident, violence, fire
```

**Feedback signals** (`rules/personalization.yaml` `feedback_signals`):
`imagery_did_not_hold`, `wanted_more_time_in_imagery`, `felt_directed`,
`wanted_clearer_guidance`, `needed_longer_settling`, `ending_too_abrupt`, and the
engagement spectrum: `disengaged` (bored, content irrelevant), `overwhelmed` (too
much), `detached` (spaced out, far away), `ended_early`.

**The patient's first name.** `client.first_name` (1–40 letters; spaces, apostrophes and hyphens
between letters; no digits or markup; anything else halts the run with exit 3) is put into the spoken
text by code, as the last step of every mode, after every model call and check. No model ever sees it
and it is never stored in the library, the queue, provenance, caches or logs: only in `script.json`,
`script.md` and your own `00-profile.yaml`. Placement: spoken text may carry the placeholder
`{patient_first_name}`; a script without one gets the name twice, at the start of the first passage
("Ana, as the treatment begins, …") and at the end of the last ("…, Ana."). Without a name, any
placeholder is removed cleanly. In `script.json` a segment that holds the name has `say` (what is
spoken) and `say_template` (the same text with the placeholder). Pauses are adjusted so the
session length does not change. Treat the name as personal data.

**Template first.** A first session follows the mother template; only safety and
pacing rules apply. Each other rule waits for a feedback signal and then applies
in the direction the profile sets. **Screening** items exclude passages that
mention them, are hard limits for the model, and fail the final check if they
appear. Screening data is sensitive health information: protect it accordingly.
The engine never sees survey answers or scores, only bands.

### `00-run.yaml`: run options (write it: section 0)

```yaml
case_id: S-2026-0042     # shown in the script (default: the folder name's first part)
label: "High / High / High"
mode: fast               # fast (recommended: no model call) | standard | deep (the default when the file is absent)
on_miss: reconstruct     # fast mode, no exact stored script: reconstruct (rebuild by code, then `preparing`) |
                         #   standard (reconstruct, then write one with a model) | preparing (stored scripts only)
feedback: false          # SME review content; default true in deep mode, false otherwise
require_approved: false  # true: serve (and rebuild from) only library entries a clinical reviewer approved
```

Options for the modes that call a model (`model`, `agents.writer|critic|safety`, `banks`) are in section 5.

## 3. Modes, running and polling

| Mode | Time | Model calls | What it is |
|---|---|---|---|
| **`fast`** (use this) | **1–3 s** | **none** | Serves the stored script for the plan from `library/`; else rebuilds one from stored passages (`on_miss: reconstruct`); pauses re-fitted to the session length; every check run; screening applied. |
| `standard` | about 25–30 s | 5 smoothing calls + 1 safety check | Code assembles a draft from the bank, a model smooths it, code checks it, a model checks the meaning. For our use: filling the library. |
| `deep` | about 10 min | 5+ | Writer, critic, one revision, assessment, bridges. The highest quality; for our use. |

```
.venv/bin/python -I tools/run_case.py <run-folder>
```

`run-status.json` is rewritten at every step:

| `status` | Meaning | Exit code |
|---|---|---|
| `running` | `step` names what is running | — |
| `done` | outputs written, every check passed; `source` says where the script came from (`library: this plan`, `reconstruction (base …)`, `library: first session (…)`, `standard`) | 0 |
| `done` with `checks_passed: false` | deep mode only: a deterministic check failed; treat as not ready | 2 |
| `halted` | Stage 1 found no suitable template (for example a session under 15 or over 25 minutes), or the inputs are invalid (including a first name that is not valid): a result, not an error | 3 |
| `preparing` | no script could be served now (fast mode: no stored script and no reconstruction passed every check; standard mode: its checks or safety check refused it); the plan is queued for us to fill. Poll later | 4 |
| `failed` | a step crashed or a model call failed (for example, credentials); `message` names the step | 1 |

**Fast mode never serves a script that failed a check.** The order is: the stored script for this
plan, then (`on_miss: reconstruct`) a script rebuilt from stored passages, then `preparing` (exit 4,
the plan queued in `library/queue.jsonl`). With a name, the name is added after all of this (section 2).

**Reconstruction.** For a plan with no stored script (another session length, a screening limit, a
feedback adjustment), code starts from the stored script of the nearest psychology profile
(absorption counts double), keeps its passages that fit this plan's allowed values and this patient's
limits and screening, swaps in passages from other stored scripts where they do not, adds or removes
whole passages (and, for very short sessions, trailing sentences of the last passage of a phase) to
reach the session length, then re-fits the pauses. No model is called. In the test (each of the 16
profiles rebuilt from the other 15, at 25, 20 and 15 minutes) all 48 results passed every check; about
80% of the words came from the nearest profile's script. The text between passages from different
stored scripts has not been smoothed: have the expert read examples before patients hear it.
`fast-log.json` records the base script, the steps taken and the share of words kept.

**The script library** (`library/`, shipped): stored scripts by plan signature (`tools/library.py`),
each with a record of the safety check it passed when stored. Entries are name-free. To add more, we
make them offline with `tools/library_fill.py` (a model call, our side); an app can also fill its own
(`--grid --context <00-context.yaml> --run`, cost: contract section 5). `PSYMED_LIBRARY` or
`library.path` in `rules/generation.yaml` point the engine at another library folder.
**The shipped library quotes a published book** (Payne, *Relaxation Techniques*, 3rd ed.), because the
stored scripts were written with it as a source: see `MANIFEST.json` and the README.

## 4. What the app reads (when `done`)

| File | What it is |
|---|---|
| **`script.json`** | the script as data: `passages` in order, each with `phase`, `segments` (`say` text and `pause_s` seconds), `dimensions`; `bridges` (below); `case`, `target_s` |
| `script.md` | the same script, readable: with `feedback: false` a clean delivery layout (phase headings, text, pause markers, bridges) |
| `02-personalization.json` | the plan: which rules fired, phase seconds, pacing, screening applied |
| `guard-report.json` | the deterministic checks: pass, warn, fail |
| `fast-log.json` / `standard-log.json` | what was served or tried: entry, reconstruction steps, timings (and model calls, in standard mode) |
| `run-status.json` | status, source, timings |

**In-session bridges.** `script.json` → `bridges`: short passages to play
**instead of the next passage** when the session calls for it. Nothing switches
automatically: offer the clinician a control per bridge, play it, then continue
as below. In fast and standard mode bridges come from a stored script for the same
template and absorption band, so the list is empty until the library has one.

| `bridge_id` | When | Then |
|---|---|---|
| `reengage` | disengaged: bored, content feels irrelevant | resume the script |
| `steady` | over-activation: it is becoming too much | go to the grounding phase, then resume |
| `calm` | overwhelm: panic signs | stay calm and literal until settled |
| `ground` | dissociation: detached, far away | stay literal and outward until it eases |
| `short_close` | the procedure ends early, or the patient asks to stop | end the session |

## 5. Models and providers (only if you run `standard` or `deep`, or fill the library)

Fast mode, the mode to use, calls no model and needs none of this. The rest of this section is for the
modes that do, and for the people who fill the library. Settings are in `rules/generation.yaml`;
a run overrides them in `00-run.yaml` (`model` for every call, `agents.writer|critic|safety` for one).

| Setting | Used for | Default | What testing showed (2026-11-30 to 2026-12-02) |
|---|---|---|---|
| `model` | deep mode's writer and critic, the coder | Sonnet 5.5 (project default); writer effort medium, critic high | Opus 5.5 at **high** writer effort was refused (`reasoning_extraction`, during its thinking) in about 2 of 3 draws; at medium 0 of 4. A refused call is retried (`refusal_retries`); a script written by the fallback model is never stored |
| `standard.model` | standard mode's smoothing | project default, low effort; the library was made with Opus 5.5 low | Sonnet 5.5 missed word budgets in 12 of 15 profiles; Opus 5.5 low kept them |
| `standard.safety_model`, `agents.safety` | standard mode's safety check | Haiku 5.5, low | Haiku and Sonnet over-flag; Opus 5.5 at high effort caught every planted line with no false flag (`tools/eval_safety.py`) |
| `library.safety_check` | one check on a deep script before it is stored | Opus 5.5, high | |

**Any model used as a safety checker must pass `tools/eval_safety.py` first** (9 labelled scripts in
`tests/safety/`: planted problems it must catch, clean scripts it must not flag; about $0.5).
`--provider openai --id gpt-5.4 --effort low` runs it on another model.

Every model call goes through one function, `tools/llm.py` `call()`: system text, user text and a JSON
schema in, a parsed object out; responses are cached in the run's `gen/cache/`; `--replay` rebuilds a
run from the cache with no call. A refusal is retried on the same model (`refusal_retries: 2`) before
the fallback model, and a call answered by the fallback is recorded as such.

| `provider` | Status | Credentials (environment only) |
|---|---|---|
| `anthropic_bedrock` | **working** (default) | AWS `default` profile, us-west-2 |
| `anthropic` | implemented, not yet run here | `ANTHROPIC_API_KEY` |
| `openai`, `gemini` | **placeholders**: stop with a clear message | the vendor's standard key variable |

To implement a placeholder (`_openai`, `_gemini` in `tools/llm.py`): take `system`, `user`, `schema`,
`effort`, `cfg`; one request with a JSON-schema-constrained response; map `effort` to the model's
reasoning setting; return `(data, raw_text, meta)` with `model`, `stop_reason`, `request_id`, `usage`;
stop with a plain message on bad credentials, a refusal, truncation or invalid JSON; raise
`llm.Refused` on a refusal so the retry works; never fall back to another key or provider. Then run
`tools/eval_safety.py` and have the expert read two scripts: the prompts were tuned on Claude.

## 6. Not in the engine yet

- **Clinical review.** No expert has approved a stored script, a reconstruction or the lines the safety
  audit flagged (`plan/SEED-SAFETY-AUDIT.md` in the repository): engine test content, **not for patients**.
  `require_approved: true` makes the engine serve only entries a reviewer approved (`tools/library.py approve`).
- Templates for sessions under 15 or over 25 minutes, and for other clinical settings.
- Collecting feedback after sessions (the app's job: the engine reads `prior_sessions`); switching to
  bridges automatically; audio.
- A critic review in standard mode, and any review of a reconstructed script's joins.

## 7. How this package was tested (2026-12-02)

**Build.** `tools/build_package.py` packages the entry points and everything they import or call, the
rules, prompts, taxonomy, seed bank, the library, examples and a reference run. It refuses the book
itself, its bank and the history, and checks every file outside `library/` against the book (no run of
10 words). `MANIFEST.json` lists every file's hash and how many 10-word runs of the book the library holds.

**Fresh install.** Unpacked into a new folder outside the development repo, a new Python 3.12 virtual
environment from `requirements.txt` alone.

**Offline smoke test** (`tools/package_smoke_test.py`, no credentials, about two minutes):

| Group | Checks |
|---|---|
| Inputs | Both examples go through Stages 1–3 outside the package; phase seconds add up |
| Contract | `audio_target_min: 15` gives a 900-second session; a misspelt setting and audio longer than the procedure halt with exit 3 |
| Providers | `openai`, `gemini` and an unknown provider stop with a clear message |
| Offline run | The standard-mode reference run, copied to a new folder, runs end to end with `--replay`: same script |
| **Library** | **16 psychology profiles x 25, 20 and 15 minutes of procedure in fast mode: exit 0, `done`, every check passed, under 5 s, no model call (no response cache written); a first name lands at the start and end and nowhere else; an invalid name halts with exit 3** |

**In the development repository** (not shipped): the planning stages, feedback and screening rules, fast
mode (served, re-fitted, first-session fallback, screening refusal, queue, `require_approved`, safety-flagged
entries never served), standard mode's code parts, refusal retries, reconstruction, first-name handling,
and the safety-check set (`tools/test_safety.py`). Leave-one-out reconstruction: 48 of 48 served.

**Live runs** (Claude on Bedrock): the 16 stored scripts were made by us (1 deep, 15 standard); every one
passed every deterministic check and the safety check (Opus 5.5, high effort).

**Found and fixed while testing:** the engine failed from another working directory; a banned-word stem
(`numb`) matched "number"; Opus 5.5 refused most high-effort writer calls and the engine had silently
used a weaker fallback model (now retried on the same model, and fallback scripts are never stored);
whole-second pause rounding fell short with fractional limits.

**Not tested:** the Anthropic API adapter; OpenAI and Gemini; several runs at once; hosting and
security; deep mode with a first name (same code path as the others); scripts for the `brief`, `short` and
`extended` buckets (no templates). No clinical expert has reviewed any script.
