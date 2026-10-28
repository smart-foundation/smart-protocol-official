# Revamp Report — Batch F: Holes closure (H0 announce/observe, H7 first capability)

**Agent:** Phase 1 hole-closure agent · **Tree:** `smart-protocol-official/` · **Date:** 2026-10-28
**Mandate:** close the two structural holes the founder ranked first — H0 (the promise:
bootstrap/announce) and H7 (the first capability) — under the existing validator gate, and
prove it. Nothing deleted anywhere.
**Scope owned:** `schema/discovery.capnp`, `schema/capability.capnp`, `scripts/validate.py`,
`audit-revamp/f-holes-closure/`. `schema/endpoint.capnp` was **read and imported**, not edited.

---

## 0. Headline

| Metric | Before | After |
|---|---|---|
| Schemas parsed | 89 | 89 |
| Promise surfaces in the contract | **0** (announce/observe: none; enrollment: none) | **2** (`ProviderAnnouncement`/`ProviderSubscription`, `Enrollment`/`EnrollmentAdmin`) |
| Paths, socket names or fixed transport schemes in a promise position | **unmeasurable** (no rule) | **0, and now unmeasurable forever** (E15) |
| Validator exit code | 0 | **0** (green) |
| Total REPORT findings | 1 049 | **1 049** (unchanged — the new surface added zero) |
| `capnp compile -o- schema/*.capnp` | exit 0 | exit **0**, 0 bytes stderr |
| Rust bindings regenerate | — | **yes**, `cargo build -j6 --features schema-discovery` exit 0 |
| Ordinals renumbered / types deleted | — | **0 / 0** |

**The two holes, in one line each:**

* **H0** — `schema/discovery.capnp` gained the two halves of the promise: `Discovery.observe
  @13` (ungated, bounded pull subscription) and `Discovery.announcer @14` (gated), carrying
  `ServiceDescriptor` + `ServiceAttestation` + `EndpointAddress`. No transport, no path, no
  socket name.
* **H7** — `schema/capability.capnp` gained `CapabilityService.enroll @16` (ungated request)
  and `CapabilityService.enrollmentAdmin @17` (gated approval), producing a scoped, expiring
  `Capability` and a receipt that is the tree's canonical `AuditEntry`.

---

## 1. What was asked, and what the plan called it

From the sealed plan, Phase 1 item 2:

> **H0 the promise (bootstrap/announce) — NEW, first priority.** … Add a mechanism-agnostic
> **announce/observe** surface reusing the shape the contract already has (`ServiceDescriptor`
> + `EndpointAddress` + `ServiceAttestation`), where the transport is an open token and the
> mechanism (shared-memory pointer-ref/doorbell, capnp-over-unix/tcp, D-Bus where the platform
> demands integration, mDNS/LAN, a runtime file) is entirely the implementation's choice. It
> must not require a transport, must not carry a default path, and must not introduce a second
> authority grammar (E11).
>
> **H7 first capability**: how a *new* remote peer (agent, device, third-party host) obtains
> its first capability. … This is the blocker for the agent product. It pairs with H0: the
> announcement carries the attestation and the first grant flows from the provider's capability
> service, never from a path.

Each hole's receipt carries the five questions in full:
[`H0-announce.md`](H0-announce.md) · [`H7-first-capability.md`](H7-first-capability.md).

---

## 2. The new contract surface, exactly

### `schema/discovery.capnp`

| Ordinal | Declaration | Notes |
|---|---|---|
| — | `using E = import "endpoint.capnp";` | new import; **no cycle** (endpoint → types + socket only) |
| `@13` | `Discovery.observe (request :ObserveRequest) -> (subscription :ProviderSubscription)` | **ungated** — learn before you can act |
| `@14` | `Discovery.announcer (authority :Capability) -> (announcer :ProviderAnnouncer)` | **gated** — the `ai.capnp` root-accessor precedent |
| — | `struct ObserveRequest` | category / search / states / requireAttestation / tags / metadata |
| — | `struct ProviderAnnouncement` | `descriptor :ServiceDescriptor` (hence the attestation) + `addresses :List(E.EndpointAddress)` + `publishedAt` + `metadata` |
| — | `struct ProviderWithdrawal` | serviceId / withdrawnAt / reason / metadata |
| — | `struct ProviderEvent` | union terminated by `unknown @3 :T.UnknownEvent` |
| — | `interface ProviderSubscription` | `pull @0 (maxEvents :UInt32)` + `cancel @1` — the tree's one subscription model |
| — | `interface ProviderAnnouncer` | `announce @0` + `withdraw @1`, no token |

### `schema/capability.capnp`

| Ordinal | Declaration | Notes |
|---|---|---|
| `@16` | `CapabilityService.enroll (request :EnrollmentRequest) -> (enrollment :Enrollment)` | **ungated** — the requester holds nothing |
| `@17` | `CapabilityService.enrollmentAdmin (authority :Capability) -> (admin :EnrollmentAdmin)` | **gated** — holding the reference is the authority |
| `@11` | `AuditEventType.enrollmentRequested` | **appended after `custom @10`**, never renumbered |
| `@12` | `AuditEventType.enrollmentApproved` | ” |
| `@13` | `AuditEventType.enrollmentDenied` | ” |
| — | `struct EnrollmentRequest` | target / operations / constraints / **expiresAt** / proof / metadata |
| — | `struct EnrollmentGrantTerms` | operations / constraints / **expiresAt** / metadata — scope **and** expiry, in the type |
| — | `struct EnrollmentGrant` | `capability :Capability` + `receipt :AuditEntry` |
| — | `struct EnrollmentDenial` | reason + `receipt :AuditEntry` |
| — | `struct EnrollmentPending` | requestedAt + requestId + metadata |
| — | `struct EnrollmentChallenge` | opaque `challenge :T.DataHandle` + metadata |
| — | `struct EnrollmentOutcome` | union: granted / denied / pending / unknown |
| — | `struct EnrollmentEvent` | union: decided / challenged / unknown |
| — | `struct EnrollmentRecord` | the approver's view of a pending request |
| — | `struct EnrollmentRequestId` | opaque handle; identifies a REQUEST, grants nothing, names nobody |
| — | `interface Enrollment` | `pull @0 (maxEvents)` + `answer @1` + `cancel @2` |
| — | `interface EnrollmentAdmin` | `approve @0` + `deny @1` + `listPending @2` |

### The flow the two holes make possible

```
provider ──announce──▶ ProviderAnnouncement { descriptor (→ ServiceAttestation),
                     │                              addresses (→ EndpointAddress.scheme = open token) }
                     ▼
peer observes ────────┘  (bounded pull subscription)
   └─ verifies the attestation
   └─ connects to the ANNOUNCED address
        └─ CapabilityService.enroll @16 → provider approves
             └─ EnrollmentGrant { capability (scoped, expiring), receipt (AuditEntry) }
```

The first grant flows from the provider's capability service, reached through the
announcement — never from a path, a pre-shared path assumption, or a peer-identity string.

---

## 3. Validator: before / after

The **before** counts were captured by running `python3 scripts/validate.py` **before any
edit**. The **after** counts are from the tree this wave leaves behind.

```
BEFORE                                  AFTER
Schemas parsed: 89 (88 besides ai.capnp)   Schemas parsed: 89 (88 besides ai.capnp)
E1 enums in ai.capnp            : 0        E1 enums in ai.capnp            : 0
E2 bulk lists in ai.capnp       : 0        E2 bulk lists in ai.capnp       : 0
E4 interfaces unreachable (all) : 0        E4 interfaces unreachable (all) : 0
E6 hits (all schemas)        : 0            E6 hits (all schemas)        : 0
E7 hits (all schemas)        : 716          E7 hits (all schemas)        : 716
E8 hits (all schemas)        : 267          E8 hits (all schemas)        : 267
E9 hits (all schemas)        : 0            E9 hits (all schemas)        : 0
E10 hits (all schemas)        : 59          E10 hits (all schemas)        : 59
E11 hits (all schemas)        : 6            E11 hits (all schemas)        : 6
E12 hits (all schemas)        : 1            E12 hits (all schemas)        : 1
E13 hits (all schemas)        : 0            E13 hits (all schemas)        : 0
E14 hits (all schemas)        : 0            E14 hits (all schemas)        : 0
                                     +      E15 hits (all schemas)        : 0
--- REPORTED (not blocking, 1049) ---      --- REPORTED (not blocking, 1049) ---
PASSED — all enforced rules clean…         PASSED — all enforced rules clean…
exit 0                                     exit 0
```

**The new surface added zero findings of any rule.** Not zero *new* rules — zero findings,
including in the rules that fire on the tree (E7, E8, E10, E11): every new struct carries an
open extension point, every new union terminates in `unknown`, every new field is a reference
or an open token, and the only `Capability` parameter in the new surface sits on a root
accessor that returns a service.

### `E15` — the rule this wave added

Added because the new surface yields a mechanically checkable invariant. REPORT tree-wide,
in the same discipline as E9–E14, scoped to the promise surface by `(file, type)` — the same
discipline as `R2_ESCAPE_HATCH`, so no second schema can inherit the rule or its silence.
The scope is declared in the script, listed in the docstring's Rules block, and the name is
in the summary loop at the bottom of the file.

| # | Check | Why it is mechanical |
|---|---|---|
| 0 | every promise-surface declaration must **exist** | a rename or deletion reports — the scope cannot go stale silently |
| 1 | no promise-surface field/parameter may be **named** like a baked location (`socketPath`, `defaultEndpoint`, `runtimeDir`, `busName`, …) | name-set match, case- and separator-insensitive |
| 2 | a transport/scheme position must be an **open token** (`Text`) | type match: an enum or anything else reports |
| 3 | every promise-surface interface must be **returned by a method** | strictly stronger than E14, whose root heuristic would exempt a file's first interface |
| 4 | a promise-surface stream must be a **bounded pull with a cancel** | method/parameter-shape match |
| 5 | no promise-surface file may declare a `const` whose value is a **path, socket name or fixed transport scheme** | literal match |

**A rule that never fires is worthless, so it was fired on purpose.** On a scratch copy of
the tree (the real tree was never touched), five deliberate violations produced five
findings:

```
  E15 capability.capnp declares no type EnrollmentRequestId — a promise-surface declaration is
      missing. Either the promise moved (and the scope in scripts/validate.py must be updated
      with it) or a hole was opened
  E15 discovery.capnp const defaultSocket = "/tmp/smart-service.sock" names a location — the
      contract publishes spellings, never paths, socket names or bus names
  E15 discovery.capnp interface ProviderSubscription.pull is unbounded — a promise stream must
      state how many events it will take
  E15 discovery.capnp:182 struct ServiceEndpoint.transport :TransportKind — a transport/scheme
      position must be an OPEN token (`Text`), never a closed list of today's transports
  E15 discovery.capnp:465 struct ProviderAnnouncement.socketPath is named like a baked
      location — the promise surfaces must carry DISCOVERED data, never a path, socket or bus name
```

and a sixth, in a second mutation (renaming the interface so it is returned by no method):

```
  E15 discovery.capnp interface ProviderSubscription is returned by no method — a promise
      surface must be reached THROUGH the contract, never injected as a root
```

The scratch copy was deleted; nothing outside `smart-protocol-official/` was modified.

### Mistakes the negative test found, and the fix

* **The scope was a hole.** Renaming a promise-surface type silenced checks 1, 2 and 4 — the
  scope is a name list, and a name list that can go stale is a hole. **Fixed** by adding
  check 0: the scope polices itself, so a rename reports until the scope list is updated
  with it.
* **Check 0's first implementation was wrong** — it unpacked `top_level_types()`'s
  `(kind, name, line)` tuples as `(name, …)` and reported all 22 scoped types as missing.
  **Fixed** before the rule was committed; the negative test caught it, the real tree never
  saw it.

---

## 4. Verification output (verbatim)

### 4.1 `python3 scripts/validate.py` — after

```
$ cd /home/lufuno/smart/smart-protocol-official && python3 scripts/validate.py
Schemas parsed: 89 (88 besides ai.capnp)
E1 enums in ai.capnp            : 0
E2 bulk lists in ai.capnp       : 0
E4 interfaces unreachable (all) : 0 reported
E6 hits (all schemas)        : 0
E7 hits (all schemas)        : 716
E8 hits (all schemas)        : 267
E9 hits (all schemas)        : 0
E10 hits (all schemas)        : 59
E11 hits (all schemas)        : 6
E12 hits (all schemas)        : 1
E13 hits (all schemas)        : 0
E14 hits (all schemas)        : 0
E15 hits (all schemas)        : 0

--- REPORTED (not blocking, 1049) ---
  E10 access.capnp:337 CredentialValue.pattern :List(UInt8) — a list of machine words is a copied payload; bulk belongs in T.DataHandle
  … (1 049 lines, enumerated in full by the script)
PASSED — all enforced rules clean for schema/ai.capnp

exit code: 0
```

Before this wave: `Schemas parsed: 89` · E6 0 · E7 716 · E8 267 · E9 0 · E10 59 · E11 6 ·
E12 1 · E13 0 · E14 0 · 1 049 reported · exit 0.

### 4.2 `capnp compile -o- schema/*.capnp`

```
$ cd /home/lufuno/smart/smart-protocol-official && capnp compile -o- schema/*.capnp > /dev/null 2>/tmp/final-compile-err.txt
exit=0
stderr bytes: 0
```

`capnp` is at `/usr/bin/capnp`, version **1.4.0**. 89 schemas, exit 0, no diagnostics.

### 4.3 `cargo build -j6 --features schema-discovery` — the Rust bindings regenerate

```
$ cd /home/lufuno/smart/smart-protocol-rs && cargo build -j6 --features schema-discovery
   Compiling smart-protocol v0.1.0 (/home/lufuno/smart/smart-protocol-rs)
warning: smart-protocol@0.1.0: smart-protocol: compiled 10 schema file(s) for [discovery.capnp, network.capnp]
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 5.65s

exit code: 0
```

Triad: `capnp` **1.4.0** (system binary) · `capnpc` **0.27** · `capnp` runtime **0.27.2**.
One crate, one feature family, `-j 6`; no `--workspace`, no `--all-features`, no `cargo clean`.
`capability.capnp` is in the crate's FOUNDATION set and is therefore always compiled.

The generated bindings were inspected to confirm they are the *new* surface:

```
$ grep -oE "pub mod (observe_request|provider_announcement|provider_announcer|provider_event|
                provider_subscription|provider_withdrawal)" …/out/discovery_capnp.rs
pub mod observe_request
pub mod provider_announcement
pub mod provider_announcer
pub mod provider_event
pub mod provider_subscription
pub mod provider_withdrawal
$ grep -oE "pub mod (enrollment|enrollment_admin|enrollment_event|enrollment_grant|
                enrollment_outcome|enrollment_record|enrollment_request|enrollment_request_id)" …/out/capability_capnp.rs
pub mod enrollment
pub mod enrollment_admin
pub mod enrollment_event
pub mod enrollment_grant
pub mod enrollment_outcome
pub mod enrollment_record
pub mod enrollment_request
pub mod enrollment_request_id
$ grep -oE "pub fn (observe|announcer|announce|withdraw|enroll|enrollment_admin|approve|deny|
                list_pending|answer)" …/out/*_capnp.rs
pub fn announce   pub fn announcer  pub fn answer  pub fn approve
pub fn deny       pub fn enroll      pub fn enrollment_admin
pub fn list_pending  pub fn observe  pub fn withdraw
$ grep -oE "endpoint_capnp::[a-z_]+" …/out/discovery_capnp.rs
endpoint_capnp::endpoint_address
```

`smart-protocol-rs` was **built only** — `git status --porcelain` there is empty; no source
in any other repository was touched.

---

## 5. Deliberate omissions, and what they cost

| Omitted | Why | Cost |
|---|---|---|
| **Any path, socket name, bus name, host or named transport** | The promise. A peer learns the location from the announcement. | none |
| **A mechanism enumeration** (`sharedMemory`, `unixSocket`, `dbus`, `mdns`) | Enumerating mechanisms freezes 2026's list into an eternal contract — the R1 mistake. | none |
| **A second authority grammar** (uid/gid/`CAP_*`/roles/peer-identity strings) | E11. Authority is the reference. | none |
| **A second attestation shape / a second audit shape** | H4 and H1 are separate holes. The canonical `ServiceAttestation` and `AuditEntry` are reused. | none |
| **Re-gating `CapabilityService.issue @0`** | It is an existing ordinal; re-gating it is a wire change, and this wave is append-only. | **The most important residual in the batch** — an implementation exposing `issue` without its stated precondition bypasses approval, scope and expiry. |
| **Collapsing `ServiceDescriptor.endpoints` into `EndpointAddress`** | A wire change to a struct other schemas import; not this wave's charter. | The tree keeps two address shapes; a provider may publish both. |
| **A globally unique provider identity** | Needs a new typed id, not a string; not this wave's charter. | `ServiceDescriptor.id` is provider-local; an observer identifies an announcement by its stream and addresses. |
| **E16–E18** | A later wave, explicitly out of scope for this mandate. | The tree-wide hardening of the promise rules is still owed. |

---

## 6. Residual risk, in one place

The full residual list is in each hole's receipt. The batch-level list:

1. **`issue @0` remains an ungated genesis point** (H7). Named in the schema header as the
   contract-defined out-of-band mechanism (`enroll @16`), but not enforceable without a wire
   change. *Founder call.*
2. **The bootstrap of the `Discovery` root is still the host's job** (H0). This wave makes
   "learn of a provider" contract-defined; it does not make "obtain the first `Discovery`
   reference" contract-defined. That is E17's job.
3. **Two address shapes coexist** (H0), and **the attestation/grant binding is by channel,
   not by type** (H7).
4. **`AuditEntry.actor` has no honest value for an anonymous enrollee** (H7): the decision is
   audited, the requester is not nameable without a peer-identity grammar.
5. **Nothing implements any of this yet.** The promise is *specified*, not *demonstrrated*.
   The conformance suite that would prove a schema-only client finds and reaches a provider
   over **two different mechanisms** — the property that would actually prove H0 — is Phase
   2's work, and this report does not claim it.

---

## 7. Housekeeping

* **`audit-revamp/INTEGRATION-REPORT.md` was read first and NOT modified.** It is not a
  table of contents over batches — it is the detailed gap-closure report of the five
  rewrite waves (its §1 is a per-gap disposition, §3 the before/after E-count table, §6 the
  verbatim verification output of *that* wave). The mandate's instruction was conditional on
  it being a TOC, and it is not, so adding a line would have meant editing a historical
  record rather than pointing at this batch. This report is the batch's record; a reader
  finds it from `audit-revamp/`'s directory listing.
* **Nothing was deleted anywhere.** No schema, no type, no ordinal, no file.
* **Ordinals are permanent.** Every addition is appended at the end of its interface with the
  next ordinal; `AuditEventType`'s three new variants were appended *after* `custom @10`
  rather than inserted before it, precisely so that no existing ordinal moved.

---

*Files changed: `schema/discovery.capnp` (+162), `schema/capability.capnp` (+241),
`scripts/validate.py` (+262/−1), `audit-revamp/f-holes-closure/` (3 new receipts).*
