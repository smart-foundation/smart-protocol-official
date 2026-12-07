#!/usr/bin/env python3
"""Documentation counts gate.

`scripts/docstats.py` is the counter: it prints the structural inventory of
`schema/`, and the rule in this repository is that no number in prose is
remembered. This script is the missing half — the *enforcement*. It runs the
counter and refuses any documentation claim that disagrees with the tree.

Checked, wherever a documentation file states them:

  schema count, interface count, tree line count      (shape summaries)
  per-file line counts                                (docs/SCHEMAS.md bullets)
  `unknown @N` event arms and capability-gated
    accessors, when a table lists them

The counter is called, never re-implemented: one source of truth for numbers,
one gate for their use.

Prose that narrates history ("went from 92 schemas to 89", "153 arms across 47
schemas", "from 881 lines to 248") quotes a past tree. It is not a claim about
the current one and is deliberately not checked.

Usage:  python3 scripts/check_docs.py
Exit:   0 = every documented claim matches the tree, 1 = at least one drift
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_DIR = ROOT / "schema"
COUNTER = ROOT / "scripts" / "docstats.py"
DOCS = sorted(ROOT.glob("*.md")) + sorted((ROOT / "docs").glob("*.md"))

# A line states the tree's size when it names the tree and its shape. A bare
# number in narration is not a claim about the current tree.
SCHEMA_RE = re.compile(r"(?<![A-Za-z0-9])(\d+)\s+schemas")
INTERFACE_RE = re.compile(r"(?<![A-Za-z0-9])(\d+)\s+interfaces")
LINES_RE = re.compile(r"~?([\d,]+)\s+lines")
FILE_LINE_RE = re.compile(r"\*\*`([a-z0-9_]+\.capnp)`\*\*\s*\(([\d,]+)")
TABLE_RE = re.compile(r"\|\s*([^|]*(?:unknown|gated|capability-gated)[^|]*)\|\s*([\d,]+)[^|]*\|", re.I)


def counters() -> dict[str, int]:
    result = subprocess.run(
        [sys.executable, str(COUNTER)], capture_output=True, text=True, check=True
    )
    parsed: dict[str, int] = {}
    for line in result.stdout.splitlines():
        if ":" in line:
            key, _, value = line.partition(":")
            try:
                parsed[key.strip()] = int(value.strip())
            except ValueError:
                pass
    return parsed


def per_file_lines() -> dict[str, int]:
    counts: dict[str, int] = {}
    for path in sorted(SCHEMA_DIR.glob("*.capnp")):
        text = path.read_text(encoding="utf-8")
        counts[path.name] = len(text.splitlines())
    return counts


def main() -> int:
    actual = counters()
    files = per_file_lines()
    problems: list[str] = []

    missing = [key for key in ("schemas", "interfaces", "lines") if key not in actual]
    if missing:
        print(f"the counter did not report {missing} — docstats.py changed shape")
        return 1

    print(
        f"tree: {actual['schemas']} schemas, {actual['interfaces']} interfaces, "
        f"{actual['lines']} lines, {actual.get('unknown_event_arms', 0)} unknown arms, "
        f"{actual.get('gated_accessors', 0)} gated accessors"
    )

    for doc in DOCS:
        if not doc.exists():
            continue
        rel = doc.relative_to(ROOT)
        text = doc.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), 1):
            # Per-file figures, checked on every bullet line.
            for match in FILE_LINE_RE.finditer(line):
                name, claimed = match.group(1), int(match.group(2).replace(",", ""))
                real = files.get(name)
                if real is None:
                    problems.append(f"{rel}:{lineno}: names {name}, which is not in schema/")
                elif real != claimed:
                    problems.append(f"{rel}:{lineno}: says {name} is {claimed} lines, it is {real}")

            # Shape summaries: a line that states the tree's shape.
            claims = {
                "schemas": [m.group(1) for m in SCHEMA_RE.finditer(line)],
                "interfaces": [m.group(1) for m in INTERFACE_RE.finditer(line)],
                "lines": [m.group(1) for m in LINES_RE.finditer(line)],
            }
            present = [key for key, values in claims.items() if values]
            is_summary = ("schemas" in present and len(present) > 1) or (
                "interfaces" in present and "lines" in present
            )
            if not is_summary:
                continue
            for key in present:
                for raw in claims[key]:
                    claimed = int(raw.replace(",", ""))
                    if key == "lines":
                        ok = actual["lines"] * 0.98 <= claimed <= actual["lines"] * 1.02
                    else:
                        ok = claimed == actual[key]
                    if not ok:
                        problems.append(f"{rel}:{lineno}: says {raw} {key}, the tree has {actual[key]}")

            # The counter's tallies where a table quotes them.
            for match in TABLE_RE.finditer(line):
                label, raw = match.group(1), int(match.group(2).replace(",", ""))
                low = label.lower()
                if "unknown" in low and raw != actual.get("unknown_event_arms"):
                    problems.append(
                        f"{rel}:{lineno}: says {raw} unknown arms, the tree has {actual['unknown_event_arms']}"
                    )
                if ("gated" in low or "capability-gated" in low) and raw != actual.get("gated_accessors"):
                    problems.append(
                        f"{rel}:{lineno}: says {raw} gated accessors, the tree has {actual['gated_accessors']}"
                    )

    if problems:
        print(f"DRIFT — {len(problems)} claim(s) disagree with the tree. Run scripts/docstats.py and update:")
        for problem in problems:
            print(f"  {problem}")
        return 1

    print("DOCS OK — every documented count matches the tree")
    return 0


if __name__ == "__main__":
    sys.exit(main())