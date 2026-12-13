#!/usr/bin/env python3
"""The patient's first name in the spoken script, as a template placeholder (plan/NON-LLM-PATH.md, task B).

The app passes the name in 00-profile.yaml `client.first_name` (optional). Spoken text may carry the
placeholder `{patient_first_name}` anywhere; code fills it in as the very last step of every mode,
after every model call, the safety check, assembly or serving. So a model never sees the name, and
the library, the queue, caches and logs never hold it. It may appear only in script.json, script.md
and 00-profile.yaml.

  - With a name: the placeholder becomes the name. If the script carries no placeholder at all (every
    stored and generated script today), the name goes into two fixed places, as a placeholder
    first: "{patient_first_name}, " in front of the first spoken sentence of the first passage
    (next letter lower-cased) and ", {patient_first_name}" before the last sentence's final
    punctuation of the last passage. Wording for the SME to confirm.
  - Without a name: the placeholder is removed cleanly ("{patient_first_name}, " or
    ", {patient_first_name}" or the bare token), so the script reads as it always did.
  - script.json keeps both forms: a segment's `say` (what is spoken) and, where it differs,
    `say_template` (the same text with the placeholder). Provenance records the template form,
    which holds no name. `nameless()` turns a script back into its name-free form (library, queue).
  - The seconds the name adds are taken from the largest pause of the same passage, so every
    phase keeps its length.

Validation: trimmed, Unicode NFC; 1-40 characters; letters in words joined by single spaces,
apostrophes (' or ’) or hyphens; no digits, markup or brackets. An invalid name halts the run
(exit 3) with a message that does not repeat it.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

TOKEN = "{patient_first_name}"
MAX_LEN = 40
_WORD = r"[^\W\d_]+"                                   # letters only (any script)
_NAME = re.compile(rf"{_WORD}(?:[ '’-]{_WORD})*")
_END = re.compile(r"([.!?…]+[\"'”’)]*)\s*$")
_T = re.escape(TOKEN)


def read(profile: dict | None) -> tuple[str | None, str | None]:
    """(name, None) if valid, (None, None) if absent, (None, error) if invalid. The error never
    contains the name."""
    client = (profile or {}).get("client")
    if client is None:
        return None, None
    if not isinstance(client, dict) or set(client) - {"first_name"}:
        return None, "profile.client: only `first_name` is allowed"
    raw = client.get("first_name")
    if raw is None:
        return None, None
    if not isinstance(raw, str):
        return None, "profile.client.first_name: must be text"
    name = unicodedata.normalize("NFC", raw).strip()
    if not name:
        return None, None
    if len(name) > MAX_LEN:
        return None, f"profile.client.first_name: longer than {MAX_LEN} characters"
    if not _NAME.fullmatch(name):
        return None, ("profile.client.first_name: only letters, with single spaces, apostrophes or hyphens "
                      "between them (no digits, markup or other characters)")
    return name, None


def strip(profile: dict) -> dict:
    """The profile without the identifying part (for the queue, the library and any copy)."""
    return {k: v for k, v in (profile or {}).items() if k != "client"}


def mask(text: str, name: str | None) -> str:
    """The text with the name removed, for word scans (a name must not trip a banned word)."""
    if not name:
        return text
    return re.sub(rf"(?<![^\W_]){re.escape(name)}(?![^\W_])", " ", text)   # as inserted (case kept)


def remove_token(t: str) -> str:
    """The text without the placeholder: "{tok}, Take" -> "Take"; "rest, {tok}." -> "rest."; a bare token goes."""
    t = re.sub(rf"(^|[.!?…]\s+){_T},\s*(\S)", lambda m: m.group(1) + m.group(2).upper(), t)   # sentence-initial
    t = re.sub(rf",\s*{_T}\s*,", ",", t)                                   # between commas: one stays
    t = re.sub(rf"\s*,\s*{_T}", "", t)                                      # trailing
    t = re.sub(rf"\s*{_T}\s*", " ", t)
    return re.sub(r"\s+([.,;:!?…])", r"\1", re.sub(r"[ \t]{2,}", " ", t)).strip()


def _lead(text: str) -> str:
    t = text.lstrip()
    first = t.split(" ", 1)[0]
    keep = first == "I" or first.startswith("I'") or first.startswith("I’") or (len(first) > 1 and first.isupper())
    return f"{TOKEN}, " + (t if keep or not t else t[0].lower() + t[1:])


def _tail(text: str) -> str:
    t = text.rstrip()
    m = _END.search(t)
    if not m:
        return f"{t}, {TOKEN}."
    return f"{t[:m.start()].rstrip(' ,;:—–-')}, {TOKEN}{m.group(1)}"


def _fill(t: str, name: str | None) -> str:
    return t.replace(TOKEN, name) if name else remove_token(t)


def _has_token(S: dict) -> bool:
    return any(TOKEN in g.get("say_template", g.get("say", "")) for p in S["passages"] + (S.get("bridges") or [])
               for g in p["segments"])


def apply(S: dict, name: str | None, spw: float) -> tuple[dict, list[str]]:
    """S with the placeholder filled (or removed). With a name and no placeholder anywhere, the two
    fixed places get one. Pauses are adjusted so each passage keeps its seconds. Returns (S, notes);
    a note means a place could not be used."""
    from render_script import measure  # noqa: E402
    S = json.loads(json.dumps(S))
    notes = []
    for p in S["passages"] + (S.get("bridges") or []):                   # a template form is the source of truth
        for g in p["segments"]:
            if "say_template" in g:
                g["say"] = g["say_template"]
                del g["say_template"]
    if name and not _has_token(S):
        ps = sorted(S["passages"], key=lambda p: p["order"])
        for p, edit, pick in ((ps[0], _lead, 0), (ps[-1], _tail, -1)):
            says = [g for g in p["segments"] if "say" in g]
            if not says:
                notes.append(f"{p['passage_id']}: no spoken text")
                continue
            says[pick]["say"] = edit(says[pick]["say"])
    for p in S["passages"] + (S.get("bridges") or []):
        before = measure(p, spw)["total_s"] if "order" in p else None
        changed = False
        for g in p["segments"]:
            if "say" in g and TOKEN in g["say"]:
                g["say_template"], g["say"] = g["say"], _fill(g["say"], name)
                changed = True
        if not changed:
            continue
        if before is not None:
            extra = measure(p, spw)["total_s"] - before - 0          # seconds added (or removed) by the words
            pauses = sorted((g for g in p["segments"] if "pause_s" in g), key=lambda g: -g["pause_s"])
            if extra and pauses and pauses[0]["pause_s"] - extra >= 1:
                pauses[0]["pause_s"] -= extra
            elif extra:
                notes.append(f"{p['passage_id']}: no pause long enough to absorb {extra} s")
    return S, notes


def nameless(S: dict) -> dict:
    """The script with no name: each templated segment's placeholder removed (library, queue, copies)."""
    S = json.loads(json.dumps(S))
    for p in S["passages"] + (S.get("bridges") or []):
        for g in p["segments"]:
            if "say_template" in g:
                g["say"] = remove_token(g.pop("say_template"))
    return S


def apply_to_run(run: Path, spw: float) -> list[str]:
    """Fill the run's script.json for its profile's name (or remove placeholders), and keep the
    provenance in its name-free template form. A no-op for a script with neither a name nor a placeholder."""
    import yaml
    name, err = read(yaml.safe_load((run / "00-profile.yaml").read_text()))
    if err:
        raise SystemExit(err)
    S = json.loads((run / "script.json").read_text())
    if not name and not _has_token(S):
        return []
    S2, notes = apply(S, name, spw)
    (run / "script.json").write_text(json.dumps(S2, indent=2, ensure_ascii=False) + "\n")
    pp = run / "02-provenance.json"
    if pp.exists():
        prov = json.loads(pp.read_text())
        text = {p["passage_id"]: " ".join(g.get("say_template", g["say"]) for g in p["segments"] if "say" in g)
                for p in S2["passages"]}
        for r in prov["passages"]:
            if r["passage_id"] in text:
                r["text"] = text[r["passage_id"]]
        pp.write_text(json.dumps(prov, indent=2, ensure_ascii=False) + "\n")
    return notes
