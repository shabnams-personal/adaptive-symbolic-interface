#!/usr/bin/env python3
"""Generic JSON artifact -> markdown twin.

Any pipeline JSON renders without a bespoke renderer:
  - an artifact that declares `sections` and a `view` ({array, group_by,
    columns}) renders as one table per section, in declared order, showing
    only the declared columns — the shape 04-decisions.json uses
  - anything else renders structurally: top-level scalars as a Field/Value
    table, then one section per list or object, lists of uniform objects as
    tables

The twin always starts with a do-not-edit header naming its source, so a
reader knows the JSON is the thing to change.

Usage:
    python3 -I tools/render_artifact.py <artifact.json> [-o out.md]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def cell(v) -> str:
    if v is None or v == [] or v == {}:
        s = "—"
    elif isinstance(v, bool):
        s = "yes" if v else ""
    elif isinstance(v, list) and all(isinstance(x, dict) for x in v):
        s = "; ".join(" — ".join(cell(y) for y in x.values()) for x in v)
    elif isinstance(v, list):
        s = ", ".join(cell(x) for x in v)
    elif isinstance(v, dict):
        s = "; ".join(f"{k}: {cell(x)}" for k, x in v.items())
    else:
        s = str(v)
    return s.replace("|", "\\|").replace("\n", " ")


def table(rows: list[dict], cols: list[tuple[str, str]]) -> list[str]:
    return ["| " + " | ".join(lbl for _, lbl in cols) + " |", "|" + "---|" * len(cols),
            *["| " + " | ".join(cell(r.get(k)) for k, _ in cols) + " |" for r in rows]]


def structural(doc: dict, level: int) -> list[str]:
    L = []
    scalars = {k: v for k, v in doc.items() if not isinstance(v, (dict, list))}
    if scalars:
        L += table([{"f": k, "v": v} for k, v in scalars.items()], [("f", "Field"), ("v", "Value")]) + [""]
    for k, v in doc.items():
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            keys = list(dict.fromkeys(key for x in v for key in x))
            L += [f"{'#' * level} {k}", "", *table(v, [(c, c) for c in keys]), ""]
        elif isinstance(v, list):
            L += [f"{'#' * level} {k}", "", cell(v), ""]
        elif isinstance(v, dict):
            L += [f"{'#' * level} {k}", "", *structural(v, min(level + 1, 6))]
    return L


def render(doc: dict, source_name: str) -> str:
    L = [f"<!-- GENERATED from {source_name} by tools/render_artifact.py — do not edit -->", "",
         f"# {doc.get('title') or doc.get('artifact') or source_name}", ""]
    view = doc.get("view")
    if view and doc.get("sections"):
        items = doc[view["array"]]
        cols = [(c["key"], c["label"]) for c in view["columns"]]
        for s in doc["sections"]:
            rows = [x for x in items if x.get(view["group_by"]) == s["id"]]
            if rows:
                L += [f"{'#' * s.get('level', 2)} {s['title']}", "", *table(rows, cols), ""]
        orphans = [x for x in items if x.get(view["group_by"]) not in {s["id"] for s in doc["sections"]}]
        if orphans:
            raise ValueError(f"{len(orphans)} item(s) in {view['array']} belong to no declared section")
    else:
        L += structural(doc, 2)
    return "\n".join(L).rstrip("\n") + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("artifact", type=Path)
    ap.add_argument("-o", "--out", type=Path)
    args = ap.parse_args()
    md = render(json.loads(args.artifact.read_text()), args.artifact.name)
    if args.out:
        args.out.write_text(md)
    else:
        print(md, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
