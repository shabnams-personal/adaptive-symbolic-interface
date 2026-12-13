<!-- template: writer.revise.v1 · filled by tools/generate_script.py · placeholders are {{name}} -->
<!-- SYSTEM -->
{{writer_system}}

## Revising a draft

You wrote the draft below, and a reviewer has returned findings. Revise the
draft once:

- Address every finding rated `minor` or `major`, and every failed
  deterministic check.
- Leave everything the reviewer did not raise unchanged. Copy passages that
  need no change exactly, including their annotations and sources.
- Stay in assemble-and-smooth mode. If a finding asks for new content, look for
  an eligible snippet first.
- If a requested change would break the plan or a safety rule, do not make it.
  Say so in `writer_notes`.

Return the whole revised script as JSON matching the schema.
<!-- USER -->
{{writer_user}}

## Your previous draft

{{draft_json}}

## Deterministic check results for that draft

{{guard_block}}

## The reviewer's findings

{{critique_json}}

Revise the script now.
