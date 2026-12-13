# Psymedics engine: package for the app developer

This package is the script engine of Psymedics. Given a **clinic spec** and a
**client spec** (the patient's psychological survey, scored by your app into
low/high bands), it produces a personalized guided-relaxation script for a
patient during low-level laser therapy: spoken text with exact pause timings,
plus short in-session "bridges". It is plain Python driven by files: no
server, no database.

> **Use `mode: fast`. It makes no model call**: no credentials, no cost,
> about 1–3 seconds per script. The package ships 16 stored first-session
> scripts (`library/`); the engine serves the one for the plan or rebuilds
> one from stored passages by code, re-fits the pauses to the session length,
> and runs every deterministic check. Put `mode: fast`, `on_miss: reconstruct`
> and `feedback: false` in each run's `00-run.yaml` (`ENGINE-CONTRACT.md` §0).

**`ENGINE-CONTRACT.md` is the specification to wire against**: inputs, modes,
statuses, outputs, the first name, models, and how this package was tested.
Give it to your coding agent as its base document.

## What you get, and what you do not

| | |
|---|---|
| **Covered** | the LLLT pain-clinic context, procedures of **15 to 25 minutes** (tested at 25, 20 and 15), any combination of the four psychology bands, screening (phobias, avoidances, PTSD topics), feedback signals from earlier sessions, the patient's first name |
| **Not covered** | procedures under 15 or over 25 minutes (`brief`, `short`, `extended`) and other clinical settings: no template yet, the run **halts** at Stage 1 (exit 3). Templates for them come from the clinical expert |
| **Not for patients yet** | no clinical expert has approved any stored script, reconstruction or wording. Before real patients: an expert gate (the engine can enforce it: `require_approved: true`), a privacy review of survey, screening and name data, and a security review of hosting |

## How the engine works, in short

```
clinic spec + client spec (+ the patient's first name)
   │
   ├─ 1 Template      code    choose the mother template for the clinic context (or halt)
   ├─ 2 Plan          code    phase lengths, what each phase aims for and may contain, pacing,
   │                          screening, feedback from past sessions
   ├─ 3 Rules         code    in-session adaptation and safety rules, bound to this session
   ├─ 4 Serve         code    the stored script for this plan, else rebuilt from stored passages
   │                          (nearest profile; swaps what the patient's limits exclude; adds or
   │                          removes passages to fit the length)
   ├─ 5 Finish        code    exact pause seconds, every deterministic check, bridges
   ├─ 6 Name          code    the first name into the text (last step; no model ever sees it)
   │
   └─ script.json  (passages, spoken text, pause seconds, bridges)  +  run-status.json
```

Everything in fast mode is code. If a check fails the engine never serves the
script: it answers `preparing` (and queues the plan for us to fill the library).
The two other modes, `standard` (a model smooths a code-assembled draft, about
30 s) and `deep` (a writer and critic loop, about 10 min), call a model; we use
them to make the stored scripts. They are in the package so the library can be
extended (contract §5), not for your request path.

## What is in the package

```
README.md                  this file
ENGINE-CONTRACT.md         the contract: inputs, modes, statuses, outputs, name, models, testing
CHANGES.md                 what changed since the last package, for the team that asked
MANIFEST.json              every file with its hash, the engine version, and what the library holds
requirements.txt           pinned Python libraries
library/                   16 stored first-session scripts (fast mode serves from here)
tools/run_case.py          the one entry point: runs a case on a run folder
tools/                     the pipeline (planning, serving, reconstruction, checks, rendering, library, models)
tools/package_smoke_test.py   offline test of this package (no credentials, about two minutes)
tools/library_fill.py      makes more stored scripts (a model call, our side)
tools/eval_safety.py       validates a model as the safety checker (tests/safety/)
rules/ prompts/ taxonomy/ bank/   engine configuration: do not edit
examples/all-low/          inputs for one reference patient (low absorption, anxiety, autonomy)
examples/all-high/         the opposite corner, with a first name
runs/2026-12-01/S001-…     a standard-mode reference run with its model responses cached
```

## Quick start

Python 3.12. From the package root:

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# 1. offline smoke test: no model calls, no credentials (about two minutes)
.venv/bin/python -I tools/package_smoke_test.py

# 2. a script, in about two seconds, no model call (the examples are 20-minute procedures)
mkdir -p /tmp/demo && cp examples/all-high/00-*.yaml /tmp/demo/
.venv/bin/python -I tools/run_case.py /tmp/demo
cat /tmp/demo/run-status.json        # status "done"; source "reconstruction (…)" or "library: this plan"
less /tmp/demo/script.md             # the script, readable: the example's first name is in it
python3 -c "import json;S=json.load(open('/tmp/demo/script.json'));print(len(S['passages']),'passages',S['target_s'],'s')"

# 3. a stored script exactly as stored: a 25-minute procedure
#    edit /tmp/demo/00-context.yaml: add  procedure_duration_min: 25  and  audio_target_min: 23, run again:
#    source "library: this plan"; fast-log.json shows what was served or rebuilt, and how
```

Both examples already carry `mode: fast`, `on_miss: reconstruct`, `feedback: false`.

## Wiring it in

1. **Engine service.** A thin service: write the three input files, run
   `tools/run_case.py` as a background job, poll `run-status.json`, read
   `script.json`. It adds no logic of its own. Exit codes: 0 done, 3 halted
   (no template or invalid input: show the reason), 4 preparing, 1 failed, 2 a
   check failed (deep mode only).
2. **Pages.** Clinic set-up (values from `rules/context-vocabulary.yaml`); the
   patient survey and its scoring into bands (instruments and cut-offs to be
   chosen with the psychologist); the screening questions; session status; the
   script view and player.
3. **The patient's first name.** Optional, in `00-profile.yaml`:
   `client: {first_name: Ana}`. Letters only (spaces, apostrophes and hyphens
   between them), 1–40 characters, otherwise the run halts with exit 3. The
   engine puts it at the start of the first passage and the end of the last,
   by code, after everything else; it is in `script.json` and `script.md` only
   (never in the library, the queue or logs). In `script.json` a segment that
   holds it has `say` (spoken) and `say_template` (the same with the placeholder
   `{patient_first_name}`). Treat it as personal data.
4. **Statuses.** `done`: play after your expert gate. `preparing`: show
   "preparing" and poll again later (tell us: the plan is in
   `library/queue.jsonl`). `halted`: show the reason. `failed`: log and alert.
5. **Feedback after a session.** Collect it in the app and pass it to the next
   session as `prior_sessions` signals (contract §2).
6. **Bridges.** Offer the clinician a control per bridge; play it instead of the
   next passage, then continue as the contract says.
7. **Approval.** When the expert approves stored scripts (`tools/library.py
   approve <entry-id>`), set `require_approved: true` so only approved
   scripts are served or rebuilt from.

## Ground rules

- **Do not edit `rules/`, `prompts/`, `bank/`, `taxonomy/` or `library/`.** They
  are the engine's configuration and content, reviewed by the clinical expert.
- **Credentials only from the environment, and only for the modes that call a
  model.** Fast mode needs none. Nothing in files.
- **The only identifier is the first name**, as above. Screening data is
  sensitive health information.
- **`preparing` is an answer, not an error.** Do not retry in a tight loop.

## The library, and a licensing note

`library/` holds 16 scripts, one for each combination of the four psychology
bands (first session, no feedback), for a 25-minute procedure. They were made
by us: 1 in deep mode and 15 in standard mode, each passing every deterministic
check and a safety check by Claude Opus 5.5 at high effort. **They were written
with a published book as one source** (Payne, *Relaxation Techniques*, 3rd ed.;
`MANIFEST.json` records how much of it the library holds), so they quote it. They
are included for the experimental stage at the project owner's decision;
treat the licensing as unsettled and do not redistribute or publish them. The
seed bank in `bank/snippets.yaml` is the clinical expert's own scripts.

## Not included

- The book bank itself, the bank-building and coding tools, the expert review
  tooling, the project history.
- Templates beyond the 15–25 minute LLLT context.
