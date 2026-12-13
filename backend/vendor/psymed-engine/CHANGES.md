# Change summary for the ASI app team: package psymed-engine-2026-12-02

Answers `2026-12-01-asi-request.md`. Direction from the project owner: **the app makes no model call**,
either from a stored script or from a deterministic rebuild.

## What to do
Use `mode: fast`, `on_miss: reconstruct`, `feedback: false` (README, contract section 0). No credentials needed.

## Task A: the library
- `library/` ships 16 first-session scripts (every combination of the four bands) for LLLT, pain clinic,
  `standard` bucket, made at 25 min of procedure. 1 made in deep mode, 15 in standard mode; each passed every
  deterministic check and the safety check (Opus 5.5, high effort).
- Only the `standard` bucket (15–25 min) has a template: other lengths halt at Stage 1 (exit 3). Length does not
  change the plan signature within the bucket.
- Other lengths and limits: **deterministic reconstruction** (new, `tools/reconstruct.py`). Leave-one-out test:
  48 of 48 requests (16 profiles x 25/20/15 min) served, every check passed, 1–3 s, no model call. About 80% of the
  words come from the nearest profile's script. Joins between passages from different scripts are unsmoothed.
- `require_approved` (run option or `library.require_approved`): serve and rebuild from approved entries only.
- `library_fill.py`: `--grid` works inside the package (default context from `examples/`), `--procedure-min`, `--bank`,
  `--mode standard` (fast and cheap). A model call is needed to make scripts (our side).
- Cost to make the 16: about $5 (15 standard runs about $0.2 each, one deep run about $2). The route there cost
  about $20 more in failed attempts and tests (see the writer refusals below).
- **The library quotes a published book** (Payne, 3rd ed.): included for the experimental stage by the project
  owner's decision; the package builder records it in `MANIFEST.json`. Not for redistribution.

## Task B: the first name
`00-profile.yaml` → `client: {first_name: Ana}`. The placeholder `{patient_first_name}`; code fills it as the last
step of every mode (two fixed places if the script has none). Never sent to a model; never in the library, queue,
provenance, caches or logs; tests search for it. Invalid names halt (exit 3). `script.json` segments carry `say` and
`say_template`. Not tested live in deep mode (same function).

## Task C: safety
- "Sharp or dull?" (sn-0014, sn-0021) and five other seed lines the safety check refuses are off the assembler's
  list until the clinical expert decides (`plan/SEED-SAFETY-AUDIT.md`).
- `00-run.yaml` `agents.safety: {provider, id, effort}` sets the safety model (no patch needed); `model` sets every call.
- `tools/eval_safety.py` + `tests/safety/` (9 labelled scripts): run it on any model before using it as the checker.
  Opus 5.5 high: 12/12 planted lines caught, 0 false flags. Haiku and Sonnet 5.5 catch them but flag clean lines.
- The safety prompt no longer flags permissive wording ("you may settle into a position") or coping cues.
- A banned-word stem (`numb`) matched "number": fixed (`=numb` whole-word lexemes).
- The OpenAI adapter is still a placeholder here (no access). Please send your tested `_openai` patch to upstream;
  `llm.Refused` is the new exception for refusals. The `gpt-5.4` ten-run acceptance needs you.

## Found on the way (engine, deep and standard modes)
Opus 5.5 at **high** writer effort was refused (`reasoning_extraction`) in about 2 of 3 draws and the engine had
silently used Opus 4.8, which wrote short scripts. Now: writer effort medium; a refused call is retried on the
same model; a fallback answer is detected and never stored. Project default model is Sonnet 5.5 (cost).

## Decisions for the clinical reviewer
Templates for under-15 and over-25-minute sessions; the seven flagged seed lines; wording and places for the name;
approval of the 16 scripts and a read of reconstructed examples (`runs/…/reconstruction-eval`, local) for tone and flow.
