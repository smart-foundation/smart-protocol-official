#!/usr/bin/env python3
"""
Smart Protocol schema validator.

Enforces the protocol's invariants with a real parser. The previous
scripts/validate.sh used `grep`/`cut`/`awk` line matching, which cannot see
inline enums, comments, or a `custom` variant that is not last, so it passed
almost everything. This version strips comments before parsing, which is why
a phrase like "List(Float32)" appearing in prose no longer counts as a
violation.

Rules
  E1  ai.capnp contains zero enums.
  E2  ai.capnp has no bulk lists: all payload goes through T.DataHandle.
  E3  Authority appears only as an accessor parameter on `interface AI`,
      never inside a service method.
  E4  Every interface is returned by at least one method.
  E5  Every stream's pull() returns a structural terminator.
  E6  Every union has an unknown/custom variant.
  E7  Every struct has an open extension point.
  E8  Every enum's @0 is a neutral sentinel, never a paradigm value.
  E9  No platform/vendor noun in a required position (R5).
  E10 No bulk payload outside T.DataHandle (R2).
  E11 Authority is the reference: no per-method Capability token, no
      authority-by-string (R3).
  E12 No type name declared in two schemas (R6).
  E13 Interface method ordinals are sequential and declared in order.
  E14 Every interface is reachable; no declared type is unreferenced (R8).
  E15 The promise surfaces carry no baked location: no path, socket
      name, bus name or fixed transport scheme in any announce, observe
      or enrollment position; promise interfaces are reachable through
      a method; promise streams are bounded pulls with a cancel.

Severity
  ERROR  — enforced for ai.capnp (the in-scope schema).
  REPORT — measured but not blocking, for every other schema in the tree.

E9–E14 are the tree-wide gate for the revamp wave. They are REPORT for the
non-ai schemas so that the tree stays green while other waves land; the
intent is that every schema reaches zero in each of them.

E15 is the same discipline, scoped to the promise surfaces of the H0/H7
wave (announce/observe in discovery.capnp, the first capability in
capability.capnp, and the transport-agnostic address contract in
endpoint.capnp). It is REPORT tree-wide: the rule runs over every schema
in the tree and reports on the declarations the promise is made of. The
general hardening of E15–E18 (every position in every schema) is a later
wave and is deliberately NOT implemented here.

Every count this script prints is computed from the tree it just parsed —
there is no hardcoded schema total anywhere in it, so the numbers in the
report and in the docs cannot drift from `ls schema/`.
"""

import os
import re
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCHEMA_DIR = os.path.join(ROOT, "schema")

ERROR, REPORT = "ERROR", "REPORT"

NEUTRAL_SENTINELS = {
    "any", "none", "absent", "unknown", "unspecified", "unset", "invalid",
    "notSet", "notApplicable", "na", "unrestricted", "default", "zero",
    "empty", "notFound", "nil", "uninitialized", "naValue",
}

# Enums legitimately closed: a completeness-check gate must never report
# a tri-state filter as a paradigm leak.
CLOSED_ENUM_ALLOWLIST = {"BoolFilter"}

# ── E9: platform, vendor and POSIX nouns banned from required positions ──
# Matched against enum variant names, struct field names, type names and
# method names. Exact match (case-insensitive) or prefix match for compound
# spellings (`hhdmOffset`, `uartConfig`, `acpiTables`, `grpcMetadata`).
PLATFORM_NOUNS = {
    "zombie", "defunct", "grub", "grub2", "limine", "syslinux", "systemd",
    "journald", "syslog", "stdout", "stderr", "kmsg", "dmesg", "inode",
    "cgroup", "cr3", "hhdm", "nvme", "ahci", "iscsi", "pxe", "ipxe", "tftp",
    "dhcp", "smbios", "dmi", "uart", "acpi", "posix", "win32", "linux",
    "x86", "x8664", "amd64", "i386", "i686", "arm64", "aarch64", "riscv",
    "s390x", "pulseaudio", "alsa", "pipewire", "jack", "consul", "etcd",
    "zookeeper", "kubernetes", "docker", "rabbitmq", "kafka", "grpc",
    "prometheus", "opentelemetry", "ebpf", "dtrace", "seccomp", "landlock",
    "rlimit", "cygwin", "machport",
}
# Compound spellings only match as a prefix, never as an arbitrary substring,
# so `dmiStatus` is caught while `admin` is not.
PLATFORM_PREFIX_NOUNS = {
    "hhdm", "cgroup", "uart", "acpi", "smbios", "stdout", "stderr", "syslog",
    "journald", "inode", "grpc", "nvme", "ahci", "iscsi", "pxe", "ipxe",
    "tftp", "dhcp", "posix", "x86", "grub", "limine", "systemd",
    "pulseaudio", "alsa", "consul", "etcd", "zookeeper", "kubernetes",
    "docker", "rabbitmq", "kafka", "prometheus", "opentelemetry", "ebpf",
    "dtrace", "seccomp", "landlock", "rlimit", "zombie", "defunct",
}

# ── E10: bulk payloads ────────────────────────────────────────────────
# A list of machine words in a FIELD is a copied payload, not a bounded
# vocabulary: it belongs behind T.DataHandle.
BULK_LIST_TYPES = {
    "Float32", "Float64", "UInt8", "UInt16", "UInt32", "UInt64",
    "Int8", "Int16", "Int32", "Int64", "Bool",
}
# A field with one of these names typed inline `Data` is a payload position
# (as opposed to an opaque id/proof/hash/digest/signature, which is correctly
# inline). Names carry bytes of bulk; ids and proofs carry identity.
PAYLOAD_FIELD_NAMES = {
    "data", "content", "payload", "frames", "manifestbytes", "blob",
    "image", "dump", "rawbytes", "sample", "samples",
}

# ── E11: authority ────────────────────────────────────────────────────
# Fields named like an authority declaration but typed as free text or a
# flag are the parallel-permission-model anti-pattern (DESIGN_PRINCIPLES §399).
AUTHORITY_FIELD_NAMES = {
    "capabilities", "requiredcaps", "requiredcapabilities", "permission",
    "permissions", "roles", "role", "acl", "authority", "accesspolicy",
    "allowedroles", "readrole", "writterole", "writerole", "droppedcapabilities",
    "keptcapabilities", "permissioncapability",
}
AUTHORITY_VALUE_TYPES = {"Text", "Bool", "UInt8", "UInt32", "UInt64"}

# Files where a `Capability` parameter is the OBJECT UNDER MANIPULATION,
# not an authority token: capability.capnp's attenuate/transfer/revoke/
# revokeControlled/evaluateCondition act on the capability named by the
# parameter. Everywhere else a Capability parameter is legal ONLY on a
# root accessor that returns a service (the ai.capnp precedent).
CAPABILITY_OBJECT_HOME = {"capability.capnp"}

# (struct, field) pairs where a name collides with the authority vocabulary
# but the field is something else entirely: `Uri.authority` is the authority
# COMPONENT of a URI (user@host:port), not an authority declaration.
AUTHORITY_FALSE_POSITIVES = {("Uri", "authority")}

# Unions whose non-success arm is the extension point.
TERMINAL_UNIONS = {"VoidResult", "BoolResult", "DataHandle"}

# ── The declared R2 exception: ONE inline payload in the protocol ──────
#
# `T.UnknownEvent.payload` is inline `Data` and the validator must never
# report it, because it is not a defect — it is the protocol's single
# sanctioned escape hatch (see the reasoning written into the struct's own
# header in types.capnp). The exemption is deliberately narrow: it applies
# ONLY to the canonical `UnknownEvent` declared in types.capnp, so a second
# schema cannot inherit the exemption by re-declaring a struct of the same
# name (which is exactly the drift R6 exists to stop).
R2_ESCAPE_HATCH = ("types.capnp", "UnknownEvent")

# Unions whose non-success arm is `T.Error` are the RESPECTED error model
# (DESIGN_PRINCIPLES "How to Handle Errors": `union { buffer; error :T.Error }`).
# `T.Error` already carries a code, a message, a context and a retryable flag,
# so it is the extension point a further `unknown` arm would pretend to add.
# Exempting by SHAPE rather than by a hand-maintained name list is what keeps
# the exemption honest: a result union that gains a third arm still reports.
ERROR_ARM_TYPES = {"T.Error", "Error"}


# ── E15: the promise surfaces carry no baked location ─────────────────
#
# H0 (announce/observe) and H7 (first capability) are the two places in
# the tree where a client that knows ONLY the schema must find a
# provider and obtain its first authority. If either surface ever names
# a path, a socket, a bus name or a transport, the promise is broken:
# the client would have to know something the contract promised it did
# not have to know. That is the failure this rule exists to make
# impossible to reintroduce.
#
# The scope is keyed by (file, type) — the same discipline as
# R2_ESCAPE_HATCH — so a second schema cannot inherit the rule (or its
# silence) by declaring a same-named type.

# The files the promise is made of.
PROMISE_SURFACE_FILES = ("discovery.capnp", "capability.capnp",
                         "endpoint.capnp")

# The declarations a client that knows only the schema must be able to
# use: the announcement's parts, the observation's parts, the address
# contract they carry, and the whole enrollment surface.
PROMISE_SURFACE_TYPES = {
    ("discovery.capnp", "ServiceDescriptor"),
    ("discovery.capnp", "ServiceEndpoint"),
    ("discovery.capnp", "ServiceAttestation"),
    ("discovery.capnp", "ObserveRequest"),
    ("discovery.capnp", "ProviderAnnouncement"),
    ("discovery.capnp", "ProviderWithdrawal"),
    ("discovery.capnp", "ProviderEvent"),
    ("discovery.capnp", "ProviderSubscription"),
    ("discovery.capnp", "ProviderAnnouncer"),
    ("endpoint.capnp", "EndpointAddress"),
    ("capability.capnp", "EnrollmentRequest"),
    ("capability.capnp", "EnrollmentGrantTerms"),
    ("capability.capnp", "EnrollmentGrant"),
    ("capability.capnp", "EnrollmentDenial"),
    ("capability.capnp", "EnrollmentPending"),
    ("capability.capnp", "EnrollmentChallenge"),
    ("capability.capnp", "EnrollmentOutcome"),
    ("capability.capnp", "EnrollmentEvent"),
    ("capability.capnp", "EnrollmentRecord"),
    ("capability.capnp", "EnrollmentRequestId"),
    ("capability.capnp", "Enrollment"),
    ("capability.capnp", "EnrollmentAdmin"),
}

# The promise-surface interfaces that must be REACHABLE THROUGH A METHOD.
# This is strictly stronger than E14, whose root heuristic would exempt
# a file's first-declared interface: a promise surface is never
# host-injected, it is always reached through the contract.
PROMISE_SURFACE_INTERFACES = {
    ("discovery.capnp", "ProviderSubscription"),
    ("discovery.capnp", "ProviderAnnouncer"),
    ("capability.capnp", "Enrollment"),
    ("capability.capnp", "EnrollmentAdmin"),
}

# Field/parameter names that denote a BAKED location: a path, a socket
# file, a runtime directory, a bus name, or a "default" that pretends
# to be a location. Compared case-insensitively with separators removed.
BAKED_LOCATION_NAMES = {
    "socketpath", "socketname", "socketfile", "socketaddr",
    "socketaddress", "sockpath", "socksocket",
    "defaultpath", "defaultsocket", "defaultendpoint", "defaultaddress",
    "defaultscheme", "defaulttransport",
    "runtimepath", "runtimedir", "runtimesocket", "runtimefile",
    "unixpath", "unixsocket", "dbusname", "dbusaddress", "busname",
    "busaddress", "hostpath", "fixedpath", "fixedsocket", "fixedendpoint",
    "fixedaddress", "bakedpath", "servicepath", "endpointpath",
}

# The literal values that would name a fixed transport scheme. A
# protocol that names one transport names all of them eventually, and
# then a 2046 transport has no spelling.
FIXED_TRANSPORT_SCHEMES = {
    "unix", "tcp", "udp", "ipc", "inproc", "mmap", "shm", "quic",
    "ws", "wss", "grpc", "http", "https", "dbus", "vsock", "npipe",
}

# The parameter names that make a pull BOUNDED.
BOUNDED_PULL_PARAMS = {
    "maxevents", "maxcount", "maxitems", "max", "limit", "count",
    "pagination", "bounds",
}


def strip_comments(src):
    """Remove # comments, respecting double-quoted strings."""
    out = []
    for line in src.splitlines():
        res, in_str, i = [], False, 0
        while i < len(line):
            ch = line[i]
            if ch == '"':
                in_str = not in_str
            elif ch == "#" and not in_str:
                break
            res.append(ch)
            i += 1
        out.append("".join(res))
    return "\n".join(out)


def block_body(src, start):
    """Given index of '{', return (body, index_after_closing_brace)."""
    depth, i = 0, start
    while i < len(src):
        if src[i] == "{":
            depth += 1
        elif src[i] == "}":
            depth -= 1
            if depth == 0:
                return src[start + 1:i], i + 1
        i += 1
    return src[start + 1:], len(src)


# A declaration head tolerates an `extends` clause:
#   interface X { ... }
#   interface X extends(Y) { ... }
#   interface X extends Y { ... }
# Without the optional clause the parser stops matching at `extends`, so an
# inherited interface is silently invisible to E11/E13/E14 and produces
# false reachability findings for the interface that returns it.
_HEAD = r"\b%s\s+(\w+)\s*(?:extends\s*\(?\s*[\w\.\s,]*\)?\s*)?\{"
_HEAD_LINE = r"^%s\s+(\w+)\s*(?:extends\s*\(?\s*[\w\.\s,]*\)?\s*)?\{"


def find_blocks(src, keyword):
    """All `keyword Name { ... }` blocks as (name, body, line_no)."""
    for m in re.finditer(_HEAD % keyword, src):
        body, _ = block_body(src, m.end() - 1)
        line = src[:m.start()].count("\n") + 1
        yield m.group(1), body, line


def top_level_enums(src):
    """Enums declared at column 0 (nested ones don't exist in this schema set)."""
    for m in re.finditer(r"^enum\s+(\w+)\s*\{", src, re.M):
        body, _ = block_body(src, m.end() - 1)
        yield m.group(1), body, src[:m.start()].count("\n") + 1


def variants(body):
    return re.findall(r"^\s*([a-zA-Z]\w*)\s*@\d+\s*[:;]", body, re.M)


def union_arms(body):
    """A union's arms as (name, type): `name @N :Type;` or `name @N;`.

    The type is matched permissively (`List(X)`, `T.Y`, `Void`) because an
    arm's type is what the E6 shape test reads; a strict pattern silently
    dropped `pages @1 :List(UInt16)` and under-reported the union's arms.
    """
    out = []
    for m in re.finditer(r"^\s*([a-zA-Z]\w*)\s*@(\d+)\s*(?::\s*(.+?)\s*)?;",
                         body, re.M):
        out.append((m.group(1), (m.group(3) or "").strip()))
    return out


def union_blocks(body):
    for m in re.finditer(r"\bunion\s*\{", body):
        ub, _ = block_body(body, m.end() - 1)
        yield ub


def fields_of(body):
    return re.findall(r"^\s*(\w+)\s*@(\d+)\s*:\s*([\w\.\(\)\s]+?)\s*;", body, re.M)


def methods_of(body):
    """Method signatures: `name @N (params) -> results` (possibly multiline)."""
    out = []
    for m in re.finditer(r"^\s{4}(\w+)\s*@(\d+)\s*\(", body, re.M):
        depth, i, start = 1, m.end(), m.end()
        while i < len(body) and depth:
            if body[i] == "(":
                depth += 1
            elif body[i] == ")":
                depth -= 1
            i += 1
        params = body[start:i - 1]
        rest = body[i:i + 400]
        rm = re.search(r"->\s*(.*?);", rest, re.S)
        out.append((m.group(1), int(m.group(2)), params, rm.group(1) if rm else ""))
    return out


def result_names(results):
    return re.findall(r"(\w+)\s*:\s*[\w\.]+", results)


def interface_types_of(results):
    """Interface-typed results (an accessor returning a service)."""
    return set(re.findall(r":\s*([A-Z]\w*)", results))


def is_platform_noun(name):
    low = name.lower()
    if low in PLATFORM_NOUNS:
        return True
    return any(low.startswith(p) for p in PLATFORM_PREFIX_NOUNS)


def params_of(signature):
    """`(a :Text, b :List(Text))` -> [(name, type), ...] honoring nesting."""
    out, depth, cur, i = [], 0, "", 0
    while i < len(signature):
        ch = signature[i]
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
        i += 1
    if cur.strip():
        out.append(cur)
    parsed = []
    for part in out:
        m = re.match(r"\s*(\w+)\s*:\s*(.+?)\s*$", part, re.S)
        if m:
            parsed.append((m.group(1), m.group(2).strip()))
    return parsed


def consts_of(src):
    """`const NAME :Type = <value>;` declarations as (name, type, value)."""
    out = []
    for m in re.finditer(r"^\s*const\s+(\w+)\s*:\s*(\w+)\s*=\s*([^;]+);",
                         src, re.M):
        out.append((m.group(1), m.group(2), m.group(3).strip()))
    return out


def looks_like_baked_location(literal):
    """True when a literal names a LOCATION: a path, a socket file, a
    runtime directory. The protocol publishes today's spellings as
    conformance constants; it never publishes a location."""
    if not literal:
        return False
    if literal.startswith(("/", "~/", "./", "../")):
        return True
    if re.match(r"^[A-Za-z]:[\\/]", literal):
        return True
    if literal.endswith((".sock", ".socket")):
        return True
    if re.search(r"/(tmp|run|var/run)/", literal):
        return True
    return False


def declared_interfaces(src):
    """[(name, body, line)] in declaration order."""
    return list(find_blocks(src, "interface"))


# Structs that are values rather than specifications: even though they are
# structs, a backend has nothing to extend in them.
VALUE_STRUCTS = {"Timestamp", "Duration", "MonotonicTimestamp", "Version"}

SCALAR_TYPES = re.compile(
    r"(UInt|Int)(8|16|32|64)|Float(32|64)|Bool")


def compute_value_like_structs(schemas):
    """Types whose every field is a scalar, enum, id wrapper or another
    value struct — i.e. complete by construction. Transitive, memoised."""
    bodies = {}
    enums = set()
    for src in schemas.values():
        for kind, name, line in top_level_types(src):
            if kind == "enum":
                enums.add(name)
                continue
            if kind != "struct" or name in bodies:
                continue
            for m in re.finditer(r"^struct\s+%s\s*\{" % re.escape(name), src,
                                 re.M):
                bodies[name] = block_body(src, m.end() - 1)[0]
                break
    memo = {}

    def scalar(t, seen):
        t = t.strip()
        if SCALAR_TYPES.fullmatch(t):
            return True
        inner = re.fullmatch(r"List\((.+)\)", t)
        if inner:
            return scalar(inner.group(1), seen)
        name = t.split(".")[-1]
        if name in enums or name in VALUE_STRUCTS:
            return True
        if name in memo:
            return memo[name]
        if name not in bodies or name in seen:
            return False
        seen.add(name)
        fs = fields_of(bodies[name])
        ok = bool(fs) and all(scalar(ft, seen) for _, _, ft in fs)
        memo[name] = ok
        return ok

    for name in bodies:
        scalar(name, set())
    return memo


def top_level_types(src):
    """Every `struct|enum|interface Name {` at top level, in order."""
    out = []
    for kw in ("struct", "enum", "interface"):
        for m in re.finditer(_HEAD_LINE % kw, src, re.M):
            out.append((kw, m.group(1), src[:m.start()].count("\n") + 1))
    out.sort(key=lambda t: t[2])
    return out


def load_all():
    schemas = {}
    for fn in sorted(os.listdir(SCHEMA_DIR)):
        if fn.endswith(".capnp"):
            with open(os.path.join(SCHEMA_DIR, fn)) as fh:
                schemas[fn] = strip_comments(fh.read())
    return schemas


def main():
    schemas = load_all()
    errors, reports = [], []
    ai = schemas.get("ai.capnp")

    if ai is None:
        print("FATAL: schema/ai.capnp not found")
        return 1

    # ---- E1: ai.capnp has zero enums -----------------------------------
    ai_enums = [n for n, _, _ in top_level_enums(ai)]
    if ai_enums:
        errors.append(f"E1 ai.capnp declares {len(ai_enums)} enum(s) "
                      f"{sorted(ai_enums)} — the eternal core must have none")

    # ---- E2: no bulk lists in ai.capnp ---------------------------------
    bulk = re.findall(r"List\((?:Float32|Text|UInt8)\)", ai)
    if bulk:
        errors.append(f"E2 ai.capnp has {len(bulk)} bulk list(s) {sorted(set(bulk))} "
                      f"— payload must travel as T.DataHandle to stay zero-copy")

    # ---- E3: Capability only on interface AI accessors ------------------
    for iname, body, line in find_blocks(ai, "interface"):
        for mname, _, params, _ in methods_of(body):
            if ":Capability" in params or ":Capability)" in params:
                if iname != "AI":
                    errors.append(f"E3 ai.capnp:{line} {iname}.{mname} takes a "
                                  f"Capability parameter — authority is the "
                                  f"interface reference, gated at acquisition only")
    if "interface AI" not in ai:
        errors.append("E3 ai.capnp has no `interface AI` root")

    # ---- E4: every ai.capnp interface reachable from the root (E4) -------
    # Enforced for ai.capnp only. This rule cannot be applied protocol-wide:
    # the repo's convention is that a schema's primary service is injected by
    # the host, so "returned by no method" is equally true of a legitimate
    # root (System, Audio, Files) and of a forgotten helper. There is no
    # mechanical way to tell them apart, so the rule would report nothing
    # useful. For ai.capnp the root is explicit: `interface AI` returns all
    # eight sub-services, and `AI` itself is the host-provided entry point.
    ai_ifaces = {n for n, _, _ in find_blocks(ai, "interface")}
    ai_returned = set()
    for iname, body, _ in find_blocks(ai, "interface"):
        for _, _, _, results in methods_of(body):
            ai_returned.update(re.findall(r":\s*(\w+)", results))
    for iname in sorted(ai_ifaces):
        if iname == "AI" or iname in ai_returned:
            continue
        errors.append(f"E4 ai.capnp interface {iname} is returned by no method "
                      f"on interface AI — unreachable")

    # ---- E5: bounded streams have a structural terminator ---------------
    # Only applies to *STREAM interfaces. An event subscription returns an
    # unbounded batch and is terminated by cancel(), so requiring a terminator
    # there would contradict the protocol's own subscription convention
    # (appindex.capnp, media.capnp, access.capnp, storage.capnp).
    structs = {n: b for n, b, _ in find_blocks(ai, "struct")}
    for iname, body, line in find_blocks(ai, "interface"):
        if not iname.endswith("Stream"):
            continue
        for mname, _, _, results in methods_of(body):
            if mname not in ("pull", "next"):
                continue
            ok = False
            for nm in result_names(results):
                ty = re.search(r"%s\s*:\s*(\w+)" % re.escape(nm), results)
                if not ty:
                    continue
                sbody = structs.get(ty.group(1))
                if sbody is None:
                    continue
                for fname, _, fty in fields_of(sbody):
                    if fname in ("done", "status"):
                        if fname == "done" and fty.strip() == "Bool":
                            ok = True
                        cs = structs.get(fty.strip())
                        if cs and any(v in variants(cs)
                                      for v in ("complete", "ended", "more")):
                            ok = True
            if not ok:
                errors.append(f"E5 ai.capnp:{line} {iname}.{mname} has no structural "
                              f"terminator (no done:Bool and no status union)")

    # ---- E6: every union has unknown/custom ----------------------------
    # `TERMINAL_UNIONS` are the three whose non-success arm IS the extension
    # point, so a further `unknown` arm would be noise: `VoidResult` and
    # `BoolResult` carry `T.Error` (the open error model), and `DataHandle`
    # is closed by construction (inline bytes or a buffer reference — there
    # is no third possibility to extend towards). Everything else,
    # especially event unions, must terminate with `unknown @N :T.UnknownEvent`
    # or `custom`.
    #
    # Widened by SHAPE (batch B's finding): any union with a `T.Error` arm is
    # the error model DESIGN_PRINCIPLES blesses, so requiring an extra
    # `unknown` arm on `{ ok; error }` reports a correct contract as a
    # defect. The widening is a shape test, not a name list, so it cannot go
    # stale: a result union that gains an unrelated third arm still reports
    # if it has neither `T.Error` nor `unknown`.
    for fn, src in schemas.items():
        for sname, sbody, sline in find_blocks(src, "struct"):
            for ub in union_blocks(sbody):
                arms = union_arms(ub)
                vs = [a for a, _ in arms]
                if any(v in ("unknown", "custom") for v in vs):
                    continue
                if sname in TERMINAL_UNIONS:
                    continue
                if any(t in ERROR_ARM_TYPES for _, t in arms):
                    continue
                msg = (f"E6 {fn}:{sline} struct {sname} union has no "
                       f"unknown/custom variant (has {vs})")
                (errors if fn == "ai.capnp" else reports).append(msg)

    # ---- E7: every struct has an open extension point ------------------
    # Scoped, deliberately. A struct whose every field is a scalar, an id
    # wrapper, an enum or another value struct is COMPLETE BY CONSTRUCTION:
    # `AckHandle { messageId, queueId, sequence, expiresAt }` has nothing a
    # backend could add, and Cap'n Proto already ignores unknown fields in
    # old readers. Forcing a T.StringMap onto every value struct would
    # bloat the protocol for no gain — the same over-breadth the verifier
    # rejected for E8 (see audit-verification.md O4).
    #
    # So the rule bites where extension is real: structs that DESCRIBE,
    # SPECIFY or REQUEST something (any Text, List, Data, map or nested
    # spec field). Those must carry an extension point.
    #
    # Exemptions, both deliberate:
    #   - Opaque ID wrappers (`struct X { id :UInt64 }`). TIMELESSNESS.md:32
    #     requires pushing types as far left as possible; an extension point
    #     on an ID would bloat every message in the protocol. types.capnp
    #     keeps SessionId, BufferId, AppId this way.
    #   - Artifact. Its extension mechanism IS T.MimeType + T.DataHandle:
    #     a new payload kind is a new subtype, not a new field.
    # A `custom :Data` field counts as an extension point (InferenceResponse
    # uses that shape rather than a union).
    value_like = compute_value_like_structs(schemas)
    for fn, src in schemas.items():
        for sname, sbody, sline in find_blocks(src, "struct"):
            fs = fields_of(sbody)
            if [f[0] for f in fs] == ["id"] and fs[0][2].strip() == "UInt64":
                continue
            if sname == "Artifact":
                continue
            if value_like.get(sname):
                continue
            # A bare `Data` field is itself an opaque extension slot.
            has_data = any(t.strip() == "Data" for _, _, t in fs)
            has_map = any("StringMap" in t for _, _, t in fs)
            has_custom = any(n == "custom" for n, _, _ in fs)
            has_open_union = any(
                any(v in ("unknown", "custom") for v in variants(ub))
                for ub in union_blocks(sbody))
            if not (has_data or has_map or has_custom or has_open_union):
                msg = (f"E7 {fn}:{sline} struct {sname} has no open extension "
                       f"point (no T.StringMap field, no custom field, no "
                       f"custom/unknown union)")
                (errors if fn == "ai.capnp" else reports).append(msg)

    # ---- E8: enum @0 is a neutral sentinel (REPORT everywhere) ---------
    for fn, src in schemas.items():
        for ename, ebody, eline in top_level_enums(src):
            if ename in CLOSED_ENUM_ALLOWLIST:
                continue
            vs = variants(ebody)
            if vs and vs[0] not in NEUTRAL_SENTINELS:
                reports.append(
                    f"E8 {fn}:{eline} enum {ename}.@0 = {vs[0]} — an absent field "
                    f"silently means this value; @0 should be a neutral sentinel")

    # ---- E9: platform / vendor nouns in required positions -------------
    for fn, src in schemas.items():
        for kind, tname, tline in top_level_types(src):
            if is_platform_noun(tname):
                reports.append(
                    f"E9 {fn}:{tline} {kind} {tname} names a platform, vendor "
                    f"or POSIX concept in a required position")
        for ename, ebody, eline in top_level_enums(src):
            for v in variants(ebody):
                if is_platform_noun(v):
                    reports.append(
                        f"E9 {fn}:{eline} enum {ename}.{v} is a platform, vendor "
                        f"or POSIX noun frozen into an eternal contract")
        for sname, sbody, sline in find_blocks(src, "struct"):
            for fname, _, ftype in fields_of(sbody):
                if is_platform_noun(fname):
                    reports.append(
                        f"E9 {fn}:{sline} struct {sname}.{fname} is a platform, "
                        f"vendor or POSIX noun in a required position")
        for iname, ibody, iline in find_blocks(src, "interface"):
            for mname, _, _, _ in methods_of(ibody):
                if is_platform_noun(mname):
                    reports.append(
                        f"E9 {fn}:{iline} {iname}.{mname} names a platform, "
                        f"vendor or POSIX mechanism")

    # ---- E10: bulk payloads outside T.DataHandle -----------------------
    # Exempt: a list of ID WRAPPERS (`List(T.ServiceId)`, `List(SchemaId)`)
    # is a set of references, not a copied payload; and the one declared R2
    # escape hatch, whose opaque payload is the point (see R2_ESCAPE_HATCH).
    def is_id_list(ftype):
        inner = re.fullmatch(r"List\((.+)\)", ftype)
        if not inner:
            return False
        return inner.group(1).strip().split(".")[-1].endswith("Id")

    for fn, src in schemas.items():
        for sname, sbody, sline in find_blocks(src, "struct"):
            for fname, _, ftype in fields_of(sbody):
                ftype = ftype.strip()
                if re.fullmatch(r"List\((%s)\)" % "|".join(BULK_LIST_TYPES),
                                ftype) and not is_id_list(ftype):
                    reports.append(
                        f"E10 {fn}:{sline} {sname}.{fname} :{ftype} — a list of "
                        f"machine words is a copied payload; bulk belongs in "
                        f"T.DataHandle")
                if ftype == "Data" and fname.lower() in PAYLOAD_FIELD_NAMES \
                        and (fn, sname) != R2_ESCAPE_HATCH:
                    reports.append(
                        f"E10 {fn}:{sline} {sname}.{fname} :Data — a payload "
                        f"position must be T.DataHandle (zero-cost reference)")
        for iname, ibody, iline in find_blocks(src, "interface"):
            for mname, _, params, _ in methods_of(ibody):
                for pname, ptype in params_of(params):
                    if ptype == "Data" and pname.lower() in PAYLOAD_FIELD_NAMES:
                        reports.append(
                            f"E10 {fn}:{iline} {iname}.{mname}({pname} :Data) — "
                            f"a payload parameter must be T.DataHandle")

    # ---- E11: authority is the reference -------------------------------
    for fn, src in schemas.items():
        for sname, sbody, sline in find_blocks(src, "struct"):
            for fname, _, ftype in fields_of(sbody):
                if (sname, fname) in AUTHORITY_FALSE_POSITIVES:
                    continue
                if (fname.lower() in AUTHORITY_FIELD_NAMES
                        and ftype.strip() in AUTHORITY_VALUE_TYPES):
                    reports.append(
                        f"E11 {fn}:{sline} struct {sname}.{fname} :"
                        f"{ftype.strip()} — an authority declaration as free "
                        f"text/flag; use a Capability reference")
        for iname, ibody, iline in find_blocks(src, "interface"):
            ifaces = {n for n, _, _ in find_blocks(src, "interface")}
            for mname, _, params, results in methods_of(ibody):
                for pname, ptype in params_of(params):
                    if "Capability" not in ptype:
                        continue
                    if fn in CAPABILITY_OBJECT_HOME:
                        continue
                    # An accessor that returns a service is the ai.capnp
                    # precedent: the reference is the authority.
                    if interface_types_of(results) & ifaces:
                        continue
                    reports.append(
                        f"E11 {fn}:{iline} {iname}.{mname}({pname} :{ptype}) — "
                        f"authority must be the interface reference granted at "
                        f"acquisition, not a per-method token")

    # ---- E12: one canonical home per type name -------------------------
    where = defaultdict(list)
    for fn, src in schemas.items():
        for kind, tname, tline in top_level_types(src):
            where[tname].append((fn, tline))
    for tname, spots in sorted(where.items()):
        if len(spots) > 1:
            files = ", ".join(f"{f}:{l}" for f, l in spots)
            reports.append(
                f"E12 type {tname} is declared in {len(spots)} schemas "
                f"({files}) — one canonical home per type")

    # ---- E13: ordinal sequencing ---------------------------------------
    for fn, src in schemas.items():
        for iname, ibody, iline in find_blocks(src, "interface"):
            ms = methods_of(ibody)
            ords = [o for _, o, _, _ in ms]
            if ords != sorted(ords):
                reports.append(
                    f"E13 {fn}:{iline} {iname} methods are not declared in "
                    f"ascending ordinal order ({ords})")
            if ords and (ords[0] != 0 or ords != list(range(len(ords)))):
                reports.append(
                    f"E13 {fn}:{iline} {iname} method ordinals are not "
                    f"sequential from 0 ({ords})")
        for sname, sbody, sline in find_blocks(src, "struct"):
            fs = fields_of(sbody)
            for (n1, o1, _), (n2, o2, _) in zip(fs, fs[1:]):
                if int(o2) <= int(o1):
                    reports.append(
                        f"E13 {fn}:{sline} struct {sname} fields are not in "
                        f"ascending ordinal order ({n1}@{o1} then {n2}@{o2})")

    # ---- E14: reachability ---------------------------------------------
    # The first interface declared in a file is that schema's root: like
    # ai.capnp's `AI` (and System, Audio, Files), it is handed to the caller
    # by the host, so "returned by no method" is the correct shape for it.
    # The second signal is the FILE'S OWN NAME: `hal.capnp` -> HalService,
    # `boot.capnp` -> BootService, `compositor.capnp` -> CompositorSession.
    # Anything prefixed with the file's stem is that schema's entry point.
    #
    # Reachability also counts an interface taken as a PARAMETER: a
    # provider-registered callback (`registerAuthMethod(handler :AuthHandler)`)
    # is reachable because the caller supplies an implementation and the peer
    # calls it. Counting only return types missed that whole shape and
    # reported three live interfaces as unreachable.
    returned = set()
    taken = set()
    for fn, src in schemas.items():
        for iname, ibody, _ in find_blocks(src, "interface"):
            for _, _, params, results in methods_of(ibody):
                returned.update(re.findall(r":\s*(\w+)", results))
                for _, ptype in params_of(params):
                    taken.update(re.findall(r"[A-Z]\w*", ptype))
    referenced = set()
    for fn, src in schemas.items():
        for _, tname, _ in top_level_types(src):
            referenced.add(tname)
        for sname, sbody, _ in find_blocks(src, "struct"):
            for _, _, ftype in fields_of(sbody):
                referenced.update(re.findall(r"\w+", ftype))
        for iname, ibody, _ in find_blocks(src, "interface"):
            for _, _, params, results in methods_of(ibody):
                referenced.update(re.findall(r"\w+", params))
                referenced.update(re.findall(r"\w+", results))
    for fn, src in schemas.items():
        declared = declared_interfaces(src)
        stem = re.sub(r"[^a-z0-9]", "", fn[:-len(".capnp")].lower())
        roots = set()
        if declared:
            roots.add(declared[0][0])
            for iname, _, _ in declared:
                # `hal.capnp` -> HalService, `boot.capnp` -> BootService,
                # `queue.capnp` -> Queue, `compositor.capnp` ->
                # CompositorSession. The file's own name is the best
                # signal of which interface is the host-injected root.
                low = re.sub(r"[^a-z0-9]", "", iname.lower())
                if low == stem or low == stem + "service" \
                        or low.startswith(stem):
                    roots.add(iname)
        for iname, _, iline in declared:
            if iname in roots or iname in returned or iname in taken:
                continue
            reports.append(
                f"E14 {fn}:{iline} interface {iname} is returned by no method "
                f"anywhere — unreachable")
        for kind, tname, tline in top_level_types(src):
            if kind == "interface":
                continue
            if tname not in referenced:
                reports.append(
                    f"E14 {fn}:{tline} {kind} {tname} is referenced by no "
                    f"field, parameter or result — unreachable")

    # ---- E15: the promise surfaces carry no baked location -------------
    # Five mechanical checks, all scoped to the promise surface of the
    # H0/H7 wave. See the constants above for the scope and the reason.
    #
    #   1. no field or parameter may be NAMED like a baked location;
    #   2. a transport/scheme position must be an OPEN token (`Text`),
    #      never a closed enum and never a literal;
    #   3. every promise-surface interface must be REACHABLE through a
    #      method — never a host-injected root;
    #   4. a promise-surface stream must be a BOUNDED pull with a
    #      cancel;
    #   5. no promise-surface file may declare a const whose value is a
    #      path, a socket name or a fixed transport scheme.

    # (0) the scope itself is policed: every promise-surface declaration
    # must EXIST. Without this, renaming a promise-surface type would
    # silence checks 1, 2 and 4 — the scope is a name list, and a name
    # list that can go stale is a hole. A rename therefore has to be a
    # conscious edit of this list too, which is the point.
    for fn, tname in sorted(PROMISE_SURFACE_TYPES | PROMISE_SURFACE_INTERFACES):
        src = schemas.get(fn)
        if src is None:
            continue
        declared = {name for _, name, _ in top_level_types(src)}
        if tname not in declared:
            reports.append(
                f"E15 {fn} declares no type {tname} — a promise-surface "
                f"declaration is missing. Either the promise moved (and the "
                f"scope in scripts/validate.py must be updated with it) or a "
                f"hole was opened")

    # (1) baked-location names.
    def normalized(name):
        return re.sub(r"[^a-z0-9]", "", name.lower())

    for fn, src in schemas.items():
        for sname, sbody, sline in find_blocks(src, "struct"):
            if (fn, sname) not in PROMISE_SURFACE_TYPES:
                continue
            for fname, _, _ in fields_of(sbody):
                if normalized(fname) in BAKED_LOCATION_NAMES:
                    reports.append(
                        f"E15 {fn}:{sline} struct {sname}.{fname} is named like "
                        f"a baked location — the promise surfaces must carry "
                        f"DISCOVERED data, never a path, socket or bus name")
        for iname, ibody, iline in find_blocks(src, "interface"):
            for mname, _, params, _ in methods_of(ibody):
                for pname, _ in params_of(params):
                    if normalized(pname) in BAKED_LOCATION_NAMES:
                        reports.append(
                            f"E15 {fn}:{iline} {iname}.{mname}({pname}) is named "
                            f"like a baked location — the promise surfaces must "
                            f"carry DISCOVERED data, never a path, socket or "
                            f"bus name")

    # (2) transport/scheme positions are open tokens.
    for fn, src in schemas.items():
        for sname, sbody, sline in find_blocks(src, "struct"):
            if (fn, sname) not in PROMISE_SURFACE_TYPES:
                continue
            for fname, _, ftype in fields_of(sbody):
                low = fname.lower()
                if "transport" not in low and "scheme" not in low:
                    continue
                if ftype.strip() != "Text":
                    reports.append(
                        f"E15 {fn}:{sline} struct {sname}.{fname} :{ftype.strip()}"
                        f" — a transport/scheme position must be an OPEN token "
                        f"(`Text`), never a closed list of today's transports")

    # (3) promise-surface interfaces are reachable through a method.
    promise_returned = set()
    for fn, src in schemas.items():
        for iname, ibody, _ in find_blocks(src, "interface"):
            for _, _, _, results in methods_of(ibody):
                promise_returned.update(re.findall(r":\s*(\w+)", results))
    for fn, iname in sorted(PROMISE_SURFACE_INTERFACES):
        if iname in promise_returned:
            continue
        reports.append(
            f"E15 {fn} interface {iname} is returned by no method — a promise "
            f"surface must be reached THROUGH the contract, never injected "
            f"as a root")

    # (4) promise-surface streams are bounded pulls with a cancel.
    for fn, iname in sorted(PROMISE_SURFACE_INTERFACES):
        src = schemas.get(fn)
        if src is None:
            continue
        body = None
        for candidate, cbody, _ in find_blocks(src, "interface"):
            if candidate == iname:
                body = cbody
                break
        if body is None:
            continue
        ms = methods_of(body)
        names = [m[0] for m in ms]
        pulls = [m for m in ms if m[0] == "pull"]
        if not pulls:
            continue
        if "cancel" not in names:
            reports.append(
                f"E15 {fn} interface {iname} has a pull but no cancel — the "
                f"tree's subscription model is a reference, a bounded pull "
                f"and a cancel")
        for _, _, params, _ in pulls:
            bounded = False
            for pname, ptype in params_of(params):
                if normalized(pname) in BOUNDED_PULL_PARAMS:
                    bounded = True
                if "Pagination" in ptype:
                    bounded = True
            if not bounded:
                reports.append(
                    f"E15 {fn} interface {iname}.pull is unbounded — a promise "
                    f"stream must state how many events it will take")

    # (5) no promise-surface file declares a baked location constant.
    for fn in PROMISE_SURFACE_FILES:
        src = schemas.get(fn)
        if src is None:
            continue
        for cname, _, cvalue in consts_of(src):
            literal = cvalue.strip().strip('"')
            if looks_like_baked_location(literal):
                reports.append(
                    f"E15 {fn} const {cname} = \"{literal}\" names a location "
                    f"— the contract publishes spellings, never paths, "
                    f"socket names or bus names")
            elif literal.lower() in FIXED_TRANSPORT_SCHEMES:
                reports.append(
                    f"E15 {fn} const {cname} = \"{literal}\" fixes a transport "
                    f"scheme — the scheme is an open token, never a constant")

    # ---- report --------------------------------------------------------
    other_schemas = len(schemas) - 1  # every schema except ai.capnp
    print(f"Schemas parsed: {len(schemas)} ({other_schemas} besides ai.capnp)")
    print(f"E1 enums in ai.capnp            : {len(ai_enums)}")
    print(f"E2 bulk lists in ai.capnp       : {len(bulk)}")
    print(f"E4 interfaces unreachable (all) : "
          f"{len([r for r in reports if r.startswith('E4')])} reported")
    for tag in ("E6", "E7", "E8", "E9", "E10", "E11", "E12", "E13", "E14",
                "E15"):
        print(f"{tag} hits (all schemas)        : "
              f"{len([r for r in reports if r.startswith(tag)])}")
    print()
    if reports:
        print(f"--- REPORTED (not blocking, {len(reports)}) ---")
        for r in sorted(set(reports)):
            print(f"  {r}")
        print()
    if errors:
        print(f"--- ERRORS ({len(errors)}) ---")
        for e in sorted(set(errors)):
            print(f"  {e}")
        print()
        print("FAILED")
        return 1
    print("PASSED — all enforced rules clean for schema/ai.capnp")
    return 0


if __name__ == "__main__":
    sys.exit(main())
