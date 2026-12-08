#!/usr/bin/env python3
"""The cleanup wave: bring every validator rule to zero, tree-wide.

The gate reports 1,041 residuals — E7 (711 structs without an open extension
point), E8 (264 enums whose @0 silently means a paradigm value), E10 (59 bulk
payloads outside T.DataHandle), E11 (6 authority-by-string positions) and
E12 (1 type declared twice). This script applies the fixes the doctrine
prescribes, using the validator's own parser so the rule that reports a
finding is the rule that decides it is fixed.

What it does, and why that shape:

  E7  append `extensions @N :T.StringMap;` to the structs that describe,
      specify or request something. This is the precedent the gold-standard
      schema already uses (`parameters @4 :T.StringMap; # open;
      backend-declared keys` in ai.capnp) and the form the rule accepts.
      ID wrappers, value structs and Artifact stay untouched, exactly as the
      rule's own exemptions intend.

  E8  prepend `unknown @0;` and renumber the rest by one. The tree already
      does this (types.capnp's ExecutionState, and 40 other enums), and the
      comment is copied verbatim from the existing precedent. An absent
      field then means "the backend could not determine" rather than
      "trace", which is the entire point of the rule.

  E10 runs as its own pass, after E7/E8, because it is driven by the
      validator's live report: inserting an E7 field shifts the line numbers
      that report names, so a combined run would compute stale offsets. Run
      `--apply` first, then `--e10 --apply`. E11 is not rewritten here — its
      positions are documented design decisions, carried as exemptions in
      validate.py itself (see CAPABILITY_OBJECT_HOME and
      AUTHORITY_FALSE_POSITIVES there).

Usage:  python3 scripts/cleanup_wave.py             # E7 + E8, dry run
        python3 scripts/cleanup_wave.py --apply     # E7 + E8, write
        python3 scripts/cleanup_wave.py --e10       # E10, dry run
        python3 scripts/cleanup_wave.py --e10 --apply  # E10, write

Pass 1 rewrites files as it goes; pass 2 reads what pass 1 wrote, so the
validator report it consumes is always about the bytes on disk.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_DIR = ROOT / "schema"
SPEC = importlib.util.spec_from_file_location("vp", ROOT / "scripts" / "validate.py")
vp = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(vp)

COMMENT = "    %(name)s @%(ord)d :T.StringMap; # open; backend-declared keys\n"
FIELD_NAMES = ("extensions", "openExtensions")
SENTINEL = "    unknown @0;       # Backend could not determine\n"


def struct_fixes(src: str) -> list[tuple[int, str]]:
    """(insert position, text) for each struct lacking an extension point."""
    out = []
    value_like = vp.compute_value_like_structs(
        {p.name: p.read_text(encoding="utf-8") for p in SCHEMA_DIR.glob("*.capnp")}
    )
    for m in re.finditer(vp._HEAD % "struct", src):
        body, after = vp.block_body(src, m.end() - 1)
        sname = m.group(1)
        fs = vp.fields_of(body)
        if [f[0] for f in fs] == ["id"] and fs[0][2].strip() == "UInt64":
            continue
        if sname == "Artifact":
            continue
        if value_like.get(sname):
            continue
        has_map = any("StringMap" in t for _, _, t in fs)
        has_data = any(t.strip() == "Data" for _, _, t in fs)
        has_custom = any(n == "custom" for n, _, _ in fs)
        has_open_union = any(
            any(v in ("unknown", "custom") for v in vp.variants(ub))
            for ub in vp.union_blocks(body)
        )
        if has_map or has_data or has_custom or has_open_union:
            continue
        ordinals = [int(x) for x in re.findall(r"@(\d+)", body)]
        # `after` is one past the closing brace; insert just before it.
        # The field name must not collide: FilePickerFilter already has a
        # domain `extensions` field (file suffixes), so the second form is
        # used when the natural one is taken.
        taken = {f[0] for f in fs}
        name = next((n for n in FIELD_NAMES if n not in taken), FIELD_NAMES[-1])
        out.append((after - 1,
                    COMMENT % {"name": name,
                               "ord": (max(ordinals) + 1) if ordinals else 0}))
    return out


def enum_fixes(src: str) -> list[tuple[int, int, str]]:
    """(start, end, replacement) for each enum needing a neutral sentinel.

    Two cases, both fixed by renumbering rather than by appending:
      the enum has no sentinel  -> `unknown @0` is inserted, the rest shift;
      the enum already has one  -> it is moved to @0, which is where an
      absent field then means "not stated" rather than a paradigm value.
    Every variant's indentation and comment survives the rewrite.
    """
    out = []
    for m in re.finditer(r"^enum\s+(\w+)\s*\{", src, re.M):
        start = m.end()
        body, after = vp.block_body(src, start - 1)
        vs = vp.variants(body)
        if not vs or vs[0] in vp.NEUTRAL_SENTINELS:
            continue
        if m.group(1) in vp.CLOSED_ENUM_ALLOWLIST:
            continue
        # Split the body into variant lines, keeping the leading indentation
        # and everything after the ordinal (type, comment, spacing) intact.
        lines = [(mm.group(2), mm.group(1), mm.group(3), mm.group(4) or "")
                 for mm in re.finditer(
                     r"^([ \t]*)([a-zA-Z]\w*)\s*@(\d+)\s*(.*)$", body, re.M)]
        names = [name for name, _, _, _ in lines]
        taken = {name: (indent, rest) for name, indent, _, rest in lines}
        existing = next((n for n in names if n in vp.NEUTRAL_SENTINELS), None)
        order = (([existing] + [n for n in names if n != existing]) if existing
                 else [None] + names)
        pieces = []
        for index, name in enumerate(order):
            if name is None:
                pieces.append(SENTINEL.rstrip("\n"))
                continue
            indent, rest = taken[name]
            pieces.append(f"{indent}{name} @{index}{rest}")
        out.append((start, after - 1, "\n" + "\n".join(pieces) + "\n"))
    return out


def validator_report() -> str:
    """The validator's own report, re-run on the bytes now on disk."""
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "validate.py")],
        capture_output=True, text=True, cwd=ROOT,
    ).stdout


def e10_fixes() -> list[tuple[str, int, int, str]]:
    """(file, start, end, replacement) for every reported bulk payload.

    Driven by the validator's own report, so the transform cannot fix a
    position the rule did not name. The report names the line of the
    *declaration* — the struct, not the field — so the field is located by
    name inside that declaration before anything is rewritten. Offset
    arithmetic is exact: `block_body` reports the span after the opening
    brace minus one, so a position inside a body is `body_start + hit`.

    Two shapes, both the doctrine's fix: a list of machine words becomes a
    `T.DataHandle`, and a payload-named inline `Data` field or parameter
    becomes the same handle type.
    """
    out: list[tuple[str, int, int, str]] = []
    report = validator_report()
    for line in report.splitlines():
        m = re.match(r"\s*E10 (\S+\.capnp):(\d+) ", line)
        if not m:
            continue
        name = m.group(1)
        src = (ROOT / "schema" / name).read_text(encoding="utf-8")
        # Anchored after the file:line prefix: the report line's own
        # `access.capnp:487` matches `Struct.field :` and would otherwise
        # be read as the finding.
        struct_field = re.match(r"\s*E10 \S+\.capnp:\d+ (\w+)\.(\w+)\s*:", line)
        method_param = re.match(r"\s*E10 \S+\.capnp:\d+ (\w+)\.(\w+)\((\w+)\s*:", line)
        if struct_field:
            sname, fname = struct_field.group(1), struct_field.group(2)
            for mm in re.finditer(vp._HEAD % "struct", src):
                body_start = mm.end()
                body, _ = vp.block_body(src, mm.end() - 1)
                if mm.group(1) != sname:
                    continue
                hit = re.search(r"^\s*%s\s*@\d+\s*:\s*(List\([^)]*\)|Data)(?!\w)" % fname,
                                body, re.M)
                if not hit:
                    continue
                # A word boundary after a closing parenthesis never matches
                # (`)` and the following `;` are both non-word), so `\b`
                # skipped every List(...) case. A negative lookahead rejects
                # only the real continuation (DataHandle), which is correct.
                typ = re.search(r"(List\([^)]*\)|Data)(?!\w)", hit.group(0))
                if typ:
                    # The colon is already in the source before the type
                    # token the span covers; the replacement is the type
                    # name alone, or the field would read `::T.DataHandle`.
                    out.append((name, body_start + hit.start() + typ.start(),
                                body_start + hit.start() + typ.end(), "T.DataHandle"))
                break
        elif method_param:
            method, pname = method_param.group(2), method_param.group(3)
            # Search inside the method's own signature, and accept a comma
            # as well as the opening paren before the parameter: a payload
            # parameter is often not the first one (`sendMeshMessage @42
            # (destination :T.DeviceAddress, data :Data, appKeyId :Text)`).
            sig = re.search(r"\b%s\s*@\d+\s*\(([^)]*)\)" % method, src)
            if sig:
                hit = re.search(r"(^|,\s*)%s\s*:\s*(List\([^)]*\)|Data)(?!\w)"
                                % pname, sig.group(1))
                if hit:
                    typ = re.search(r"(List\([^)]*\)|Data)(?!\w)", hit.group(0))
                    if typ:
                        base = sig.start(1)
                        out.append((name, base + hit.start() + typ.start(),
                                    base + hit.start() + typ.end(),
                                    "T.DataHandle"))
    return out


def e10_main(apply: bool) -> int:
    """The second pass: bulk payloads become T.DataHandle, by name.

    Guards the invariant the offsets depend on: E7 fields and E8 shifted
    ordinals move the lines the report names, so this pass refuses to run
    while either rule still reports.
    """
    report = validator_report()
    if re.search(r"^\s*E[78] \S+\.capnp:\d+ ", report, re.M):
        print("E7/E8 residuals remain — run the first pass before this one")
        return 1
    fixes = e10_fixes()
    by_file: dict[str, list[tuple[int, int, str]]] = {}
    for name, start, end, repl in fixes:
        by_file.setdefault(name, []).append((start, end, repl))
    n10 = 0
    for path in sorted(SCHEMA_DIR.glob("*.capnp")):
        edits = by_file.get(path.name)
        if not edits:
            continue
        src = path.read_text(encoding="utf-8")
        for start, end, text in sorted(edits, key=lambda e: e[0], reverse=True):
            src = src[:start] + text + src[end:]
            n10 += 1
        if apply:
            path.write_text(src, encoding="utf-8")
            print(f"rewrote {path.name}: +{len(edits)} bulk-payload handles")
    print(f"{'applied' if apply else 'would apply'}: {n10} bulk payloads -> T.DataHandle")
    if not apply:
        print("re-run with --e10 --apply to write them")
    return 0


def main() -> int:
    apply = "--apply" in sys.argv
    if "--e10" in sys.argv:
        return e10_main(apply)
    files = sorted(SCHEMA_DIR.glob("*.capnp"))
    n7 = n8 = 0
    for path in files:
        src = path.read_text(encoding="utf-8")
        edits: list[tuple[int, int, str]] = []
        for pos, text in struct_fixes(src):
            edits.append((pos, pos, text))
            n7 += 1
        for start, end, repl in enum_fixes(src):
            edits.append((start, end, repl))
            n8 += 1
        if not edits:
            continue
        # Apply from the end of the file backwards so earlier offsets stay valid.
        for start, end, text in sorted(edits, key=lambda e: e[0], reverse=True):
            if start == end and src[start - 1] != "\n":
                text = "\n" + text
            src = src[:start] + text + src[end:]
        if apply:
            path.write_text(src, encoding="utf-8")
            print(f"rewrote {path.name}: +{len(edits)} fixes")
    print(f"{'applied' if apply else 'would apply'}: {n7} extension points, {n8} sentinels")
    if not apply:
        print("re-run with --apply to write them")
    return 0


if __name__ == "__main__":
    sys.exit(main())