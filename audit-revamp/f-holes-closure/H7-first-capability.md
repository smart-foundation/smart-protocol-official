# H7 — the first capability: enrollment (`capability.capnp`)

**Batch:** F (holes closure) · **Date:** 2026-10-28 · **Tree:** `smart-protocol-official/`
**File touched:** `schema/capability.capnp` (additive only) · **Rule added:** `E15` in `scripts/validate.py`

## The question

> **How does a brand-new remote peer — an agent, a device, a third-party host — obtain its
> FIRST capability?**

`capability.capnp` assumed an existing authority path. `CapabilityService.issue @0` says so
out loud: *"caller must hold authority by some out-of-band mechanism; this is the genesis
point."* That comment is honest, and it is also the hole: the protocol described every
authority operation except the one that creates the first authority. A peer that holds
nothing could obtain nothing, and the ways implementations worked around it were the
path-shaped and identity-shaped ones the doctrine forbids — a pre-shared path, a uid, a role
string, a bus name.

This receipt answers:

> **What is the contract-defined flow by which a peer that holds NOTHING asks for
> authority, a provider decides, and the result is a scoped, expiring, auditable grant — with
> no path, no peer-identity string and no second authority grammar anywhere in it?**

## The five questions

| # | Question | Answer | Why |
|---|---|---|---|
| 1 | Can two completely different implementations satisfy this contract? | **Yes** | The request names a target, a set of operations, a scope and an expiry; the proof is opaque. A provider that authenticates with a signed challenge, one that accepts a device attestation, and one that asks a human all satisfy the same three methods. None of the three is in the contract. |
| 2 | Does a consumer need this to interoperate with a provider? | **Yes** | The consumer is a new peer with no authority. It needs a contract-defined way to ask, and the provider needs a contract-defined way to answer. Without it, every provider invents its own enrollment protocol and every client bakes in the provider's shape. |
| 3 | Is this describing data that crosses a trust boundary? | **Yes** | The request crosses from an anonymous peer into the provider's authority domain, and the grant crosses back. That is the trust boundary of the whole protocol. |
| 4 | Will this still make sense in ten years, on different hardware? | **Yes** | No uid, no gid, no `CAP_*` flag, no role string, no path, no bus name, no device class, no transport. The proof is opaque bytes; the target is the same free-form vocabulary `IssueRequest.target` already uses; the operations are the canonical `Operation` algebra. |
| 5 | Would swapping the underlying implementation break the contract? | **No** | Swapping the provider's authentication policy changes what `proof` means, not the shape of the request, the decision or the receipt. Swapping the capability backend changes how the grant is enforced, not the flow. The receipt stays the tree's `AuditEntry`. |

## What changed and why

Everything below is **additive**. No ordinal was renumbered, reordered or deleted; no type was
removed; no existing name was reused.

### 1. `CapabilityService.enroll @16` — the request

`schema/capability.capnp:302`

```
enroll @16 (request :EnrollmentRequest) -> (enrollment :Enrollment);
```

Ungated, because the requester holds **nothing** — that is the entire point of the method.
It names what it wants and what it can prove, and the provider decides.

### 2. `CapabilityService.enrollmentAdmin @17` — the gated approval surface

`schema/capability.capnp:306`

```
enrollmentAdmin @17 (authority :Capability) -> (admin :EnrollmentAdmin);
```

Holding the returned reference **is** the authority to decide enrollments; no method behind
it takes a token. The `ai.capnp` root-accessor precedent again, so E11 is satisfied by shape
and not by exemption.

### 3. `Enrollment` — the requester's handle on its own request

`schema/capability.capnp:696`

```
interface Enrollment {
    pull @0 (maxEvents :UInt32) -> (events :List(EnrollmentEvent));
    answer @1 (proof :T.DataHandle) -> T.VoidResult;
    cancel @2 () -> T.VoidResult;
}
```

A **reference**, a **bounded** pull and a **cancel** — the tree's one subscription model, the
same shape as `ProviderSubscription`. Holding it is the authority to observe the outcome and
to answer a challenge; no method takes a token.

`answer @1` exists because a request that carries only a bearer proof is replayable. The
provider may ask for more before it decides; the requester answers on the same reference. The
protocol names no challenge form — a nonce to sign, a question, a second factor — because the
provider's authentication policy is the provider's business.

### 4. `EnrollmentAdmin` — the provider's decision surface

`schema/capability.capnp:709`

```
interface EnrollmentAdmin {
    approve @0 (requestId :EnrollmentRequestId, terms :EnrollmentGrantTerms)
             -> (grant :EnrollmentGrant);
    deny @1 (requestId :EnrollmentRequestId, reason :Text) -> (receipt :AuditEntry);
    listPending @2 (pagination :T.Pagination)
               -> (requests :List(EnrollmentRecord), total :UInt32);
}
```

### 5. The grant is scoped AND expiring — in the type, not in prose

`schema/capability.capnp:579`

```
struct EnrollmentGrantTerms {
    operations @0 :List(Operation);
    constraints @1 :Constraints;
    expiresAt @2 :T.Timestamp;
    metadata @3 :T.StringMap;
}
```

* **Scoped** — `constraints :Constraints` (path prefix, rate box, shareability,
  attenuatability): the same `Constraints` shape every other grant in the tree carries.
* **Expiring** — `expiresAt` is a **required** term of the grant. The contract states that an
  approval with no expiry is refused, and the issued capability carries the lifetime in
  `Capability.expiry`. This is the same pairing `RefreshRequest` already uses
  (`newExpiry` + `tighterConstraints`), for the same reason: a lifetime stated once and
  carried, not restated in two places.

The issued grant is an ordinary `Capability` (`schema/capability.capnp:596`):

```
struct EnrollmentGrant {
    capability @0 :Capability;
    receipt @1 :AuditEntry;
    metadata @2 :T.StringMap;
}
```

It is attenuated, transferred and revoked by exactly the same algebra as every other grant —
no enrolment-only powers, no enrolment-only revocation path.

### 6. The receipt is the tree's canonical grammar — used, not reinvented

`schema/capability.capnp:596` and `:610`

The receipt is **`AuditEntry`** — the tree's ONE authority audit shape (`capability.capnp`'s
own `AuditEntry`, which the batch-A report records as the only authority audit shape left in
the tree). There is no `EnrollmentReceipt` type, no second audit-entry shape, no parallel
"enrollment log" grammar. `AuditEventType` gained three appended variants so the decision is
filterable by type rather than smuggled into metadata:

```
enrollmentRequested @11;   # appended after `custom @10`, never renumbered
enrollmentApproved @12;
enrollmentDenied @13;
```

`custom @10` stays exactly where it was and remains the catch-all; the three new variants are
named instances of it and take fresh ordinals, because ordinals never move. A denial is
auditable too: `deny` returns the `AuditEntry` that records the refusal and its reason.

### 7. `EnrollmentRequestId` — an opaque handle, not an identity

`schema/capability.capnp:689`

```
struct EnrollmentRequestId {
    id @0 :UInt64;
}
```

It identifies a **REQUEST** for the approver's list. It grants nothing and names nobody —
which is why the requester has no peer-identity string anywhere in this surface.

## The pairing with H0 — where the first grant comes from

This is the part that makes H7 usable rather than merely well-shaped:

```
provider  ──announce (discovery)──▶  ProviderAnnouncement
                                          ├─ descriptor          (ServiceDescriptor)
                                          │    └─ attestation    (ServiceAttestation)
                                          └─ addresses          (EndpointAddress, scheme = open token)
                                                    │
peer observes ──────────────────────────────────────┘
   └─ verifies the attestation
   └─ connects to the announced address
        └─ CapabilityService.enroll @16  (provider's capability service)
             └─ provider approves → EnrollmentGrant { capability, receipt }
```

The first grant flows from **the provider's capability service**, reached **through the
announced address**. It never comes from a path, never from a pre-shared path assumption, and
never from a peer-identity string the provider was told to believe.

**The attestation is deliberately not carried into `capability.capnp`.** The peer's trust
comes from verifying the provider's attestation *before* it enrolls, over the channel it
verified; the grant is delivered to the holder of the enrollment reference on that channel.
`capability.capnp` also **cannot** import `discovery.capnp` — discovery imports capability —
so a typed attestation reference would have required either an import cycle or a second
attestation shape (H4, a separate hole). The pairing is at the flow level, and the residual
is recorded below rather than papered over.

## What was deliberately NOT added

| Not added | Why |
|---|---|
| **uid, gid, euid, egid, `CAP_*`, group names** | A peer-classification model is a second authority grammar. E18 measures this on the implementation side; the contract refuses to introduce it on the schema side. |
| **Role strings** ("admin", "operator", "standard-app") | Same. A role is a claim about a peer; a capability is a reference. The doctrine deleted role strings tree-wide; enrollment must not re-import one. |
| **Any path, socket name, bus name or host as an input** | A location is not a permission. The provider is reached through the H0 announcement; enrollment itself takes no location. |
| **A peer-identity string** | The requester proves what it can prove (`proof :T.DataHandle`, opaque) and the provider binds the grant to the holder of the enrollment reference. There is no field in which a peer could *assert* who it is and be believed. |
| **A second capability type or a second grant algebra** | The grant is a `Capability`. It is attenuated, transferred and revoked by the existing algebra. An enrolment-only power would be a second authority system. |
| **A second audit-entry shape** | The receipt is `AuditEntry`. H1 (one audit grammar tree-wide) is a separate hole; this wave uses the canonical shape rather than minting a parallel one. |
| **A bespoke attestation reference** | H4 is a separate hole, and an import cycle forbids the typed version. See above. |
| **A re-gated `issue @0`** | `issue` is an existing ordinal and re-gating it is a wire change, which this append-only wave does not make. The precondition is now *named* — the header points at `enroll @16` as the contract-defined out-of-band mechanism — and the residual is recorded below. |
| **A challenge/response *form*** | A nonce, a question, a second factor: the provider's choice. The contract carries the bytes and says nothing about their shape. |
| **A device/agent/host-specific enrolment flow** | One flow, many implementations. |

## Mistakes found and fixed

1. **A first draft put the lifetime only in `Constraints.timeBox` and had no `expiresAt` on
   the grant terms.** The requirement "scoped **and** expiring" was then satisfiable only in
   prose — a grant with an unbounded time box was representable, and nothing in the type said
   an expiry was mandatory. **Fixed** by adding `expiresAt :T.Timestamp` to
   `EnrollmentGrantTerms`, with the `RefreshRequest` pairing cited as the precedent, and by
   stating in the file that an approval with no expiry is refused.

2. **A first draft made the receipt a new `EnrollmentReceipt` struct** — which is precisely
   the "new bespoke audit shape" the mandate forbids, and would have been a seventh
   authority-audit fork. **Fixed** by using the canonical `AuditEntry` directly in
   `EnrollmentGrant`, `EnrollmentDenial` and `deny`'s result, and by appending three
   `AuditEventType` variants so the decision is filterable by type.

3. **A first draft appended the three `AuditEventType` variants by inserting them *before*
   `custom @10`.** That would have renumbered `custom` — a wire change to an enum other
   schemas may import, and a violation of the append-only rule this wave operates under.
   **Fixed** by appending them after `custom @10` (`enrollmentRequested @11`,
   `enrollmentApproved @12`, `enrollmentDenied @13`) and writing the reason into the enum:
   `custom` stays where it is and remains the catch-all; named instances take fresh ordinals.

4. **A first draft put the provider's attestation proof into `EnrollmentRequest` as a
   `T.DataHandle`, to "bind" the grant to the observed announcement.** That is a second
   attestation shape (H4) wearing a `DataHandle`, and it would have put discovery's
   vocabulary into capability.capnp, which cannot import discovery.capnp anyway.
   **Fixed** by removing it and stating the real pairing in the file header: the peer
   verifies the attestation *before* it enrolls, over the channel it verified.

5. **Name collisions were checked against the tree before naming.** The tree already
   declares `MfaEnrollmentId` (`types.capnp:65`), `MfaEnrollment` (`access.capnp:502`),
   `VoiceEnrollmentProfile` (`biometric.capnp:238`), `EnrollSubscription`
   (`biometric.capnp:346`) and `AccessEnrollmentEvent`-style names in `access.capnp`. The
   `Enrollment*` names here were chosen to avoid all of them, and E12 stayed at 1 (the
   pre-existing `ProxyConfig` pair, untouched by this wave).

## Validator evidence

`E15` covers this surface too: the enrollment declarations are in the rule's scope, so they
are checked for baked-location names, for open transport tokens, for reachability through a
method, for bounded-and-cancellable streams, and for baked-location constants.

On the tree this wave leaves behind:

```
E15 hits (all schemas)        : 0
```

Full before/after counts are in `report.md` §3. Every other rule is unchanged: E6 0, E7 716,
E8 267, E9 0, E10 59, E11 6, E12 1, E13 0, E14 0, **1 049 reported**, exit **0**. The new
surface added **zero** findings of any kind — in particular **E11 did not move**: the
`Capability` parameter appears exactly once in the new surface, on `enrollmentAdmin @17`,
which is a root accessor returning a service (the `ai.capnp` precedent), and no new
authority-as-text field was introduced.

`capnp compile -o- schema/*.capnp` exits **0** with **0 bytes** on stderr.

## Residual risk

1. **`issue @0` is still an ungated genesis point.** An implementation that exposes
   `CapabilityService.issue` without its stated precondition can issue a capability to a
   caller that never enrolled — which bypasses approval, scope and expiry. The precondition
   is now *named* in the file header (enrollment is the contract-defined out-of-band
   mechanism) and the residual is recorded in `report.md`, but the schema cannot enforce it:
   re-gating an existing ordinal is a wire change, and this wave is append-only. **This is
   the single most important residual in H7.** A later wave should either move issuance
   behind a gated accessor or state the precondition as a conformance obligation.

2. **`AuditEntry.actor` has no honest value for an enrollment request.** The requester has
   no identity in this protocol — that is the design — so the actor of an enrollment entry
   is either the provider-issued request handle or empty. The receipt records the
   **decision**, the target, the reason and the proof, but a reader cannot always say
   *who* enrolled from the entry alone. Binding a requester to an audit identity without
   introducing a peer-identity grammar is not solved by this wave; the honest options are a
   provider-issued pseudonymous handle (what `EnrollmentRequestId` is) or an attestation
   digest in `metadata`, and the founder should pick one.

3. **The attestation/grant binding is by channel, not by type.** The peer verifies the
   provider's attestation before it enrolls, over the channel it verified. The contract does
   not carry the attestation reference into the grant, because `capability.capnp` cannot
   import `discovery.capnp` and a second attestation shape is H4's hole. A provider that
   offers several attestations, or a peer that wants to prove later which attestation it
   trusted, has no typed way to say so — `metadata :T.StringMap` is the escape hatch, and
   the escape hatch is free text. Resolving this properly is H4's work.

4. **The challenge round-trip is optional in the type but load-bearing in practice.**
   `Enrollment.challenge` exists so a provider can demand more before deciding, but a
   provider that never challenges and accepts a replayable bearer `proof` has built an
   enrolment protocol with a known weakness. The contract cannot tell a strong proof from a
   weak one — that is the provider's policy, and the rule that measures it (E18) is about
   implementation-side authority, not about proof strength.

5. **`EnrollmentRequest.constraints` reuses `Constraints`, whose `timeBox` and the new
   `expiresAt` are two ways to express time.** The contract states the relationship
   (`expiresAt` is when the grant DIES; `timeBox` is the window it is usable in, and a grant
   whose window outlives its expiry is contradictory and refused), but it is stated in prose
   because the shapes are already published. A future wave that unifies the two would be a
   wire change to `Constraints` and every grant that carries it.

6. **No implementation exists yet.** This is a contract surface. Nothing in the tree
   implements `enroll`/`enrollmentAdmin`; the conformance suite that would prove the flow
   over two different providers is Phase 2's work. The promise is *specified*, not
   *demonstrated*, and this receipt does not claim otherwise.
