# H2 — one canonical approval primitive (`capability.capnp`)

**Batch:** F (holes closure) · **Date:** 2026-10-28 · **Tree:** `smart-protocol-official/`
**Files touched:** `schema/capability.capnp`, `schema/audio.capnp`, `schema/contacts.capnp`,
`schema/speech.capnp`, `schema/access.capnp`, `schema/compositor.capnp`
**Pre-publish carve-out:** exercised (see "Removals under the pre-publish carve-out"
below) — the tree is pre-publish (`README.md`), so a now-duplicated field/struct may be
removed; **interface method ordinals never move**, and no field ordinal was renumbered
except where Cap'n Proto's no-holes rule made it unavoidable (each instance is named
below with its replacement).

## The question

> **How does a peer ask a provider for permission, and how does the provider say yes or no —
> without every domain inventing its own consent vocabulary?**

The tree had a dozen consent vocabularies, each complete: its own request shape, its own
decision shape, its own receipt-ish identifier, its own method name, sometimes its own
scope enum. `audio.capnp` asked for recording consent and got a `ConsentDecision`;
`contacts.capnp` kept a `ContactConsent` list on every contact and a `ConsentScope` enum;
`speech.capnp` carried a `consentProof` blob and a `consentAttestation` blob; `access.capnp`
carried an `adminApprovalRequired` flag and a `requiresApproval` void; the compositor
carried a `requiresConsent` denial reason.

Every one of those is a **second authority grammar**. They differ in what they ask for, in
what a decision looks like, in how a decision is proved and in how a decision is revoked —
and a backend that implements two of them can be asked the same question twice, with two
different answers, by two different parts of the same program. The doctrine's line is
exact: *"authority is capability; the reference IS the permission."* A consent vocabulary
is a permission model with a different vocabulary, and a dozen of them is a dozen permission
models.

This receipt answers:

> **What is the contract-defined flow by which any domain asks for an approval, the provider
> decides, and the result is a scoped, expiring, auditable grant — with one request shape,
> one decision shape, one receipt and one revocation path anywhere in the tree?**

## The five questions — for the shape as a whole

| # | Question | Answer | Why |
|---|---|---|---|
| 1 | Can two completely different implementations satisfy this contract? | **Yes** | The request names a target, an operation set, constraints, an expiry, opaque proof and free-form context. A provider that asks a human, one that accepts a signed challenge, and one that accepts a device attestation all satisfy the same two methods. None of the three is in the contract. |
| 2 | Does a consumer need this to interoperate with a provider? | **Yes** | Before this wave a client of the audio surface needed `RecordConsentRequest`/`ConsentDecision`, a client of the contact surface needed `ContactConsent`/`ConsentScope`, and a client of the speech surface needed to know what a `consentProof` blob was. After it, every client asks with `ApprovalRequest` and reads an `ApprovalOutcome`. |
| 3 | Is this describing data that crosses a trust boundary? | **Yes** | The request crosses from an anonymous peer into the provider's authority domain; the grant crosses back. The receipt is the tree's canonical authority audit shape (`AuditEntry`). |
| 4 | Will this still make sense in ten years, on different hardware? | **Yes** | No uid, no gid, no `CAP_*`, no role string, no path, no bus name, no device class, no transport. Domain context travels as `metadata :T.StringMap` — open text, never authority. |
| 5 | Would swapping the underlying implementation break the contract? | **No** | Swapping the provider's approval policy changes what `proof` means, not the shape of the request, the decision or the receipt. Swapping the capability backend changes how the grant is enforced, not the flow. |

## The five questions — per shape added or changed

Every shape below answers the five questions **identically in kind** (one table row each,
because "yes" to 1, 2, 3 and 5 and "yes" to 4 is the only answer that is true of a
contract, and the reasons differ per shape):

### `ApprovalRequest` — `schema/capability.capnp:600`

```
struct ApprovalRequest {
    target @0 :Text;
    operations @1 :List(Operation);
    constraints @2 :Constraints;
    expiresAt @3 :T.Timestamp;
    proof @4 :T.DataHandle;
    metadata @5 :T.StringMap;
}
```

1. **Two implementations?** Yes — `proof` is opaque bytes; the policy that accepts them is
   the provider's.
2. **Needed to interoperate?** Yes — it is the request half of every approval in the tree.
3. **Crosses a trust boundary?** Yes — it is a request for authority, made by a peer that
   holds none.
4. **Ten years?** Yes — every field is open or canonical (`Operation`, `Constraints`,
   `T.Timestamp`, `T.DataHandle`, `T.StringMap`). No scope enum, no transport, no peer
   identity.
5. **Swap-safe?** Yes — the shape says *what is asked for*, not who decides or how.

### `ApprovalTerms` — `schema/capability.capnp:627`

```
struct ApprovalTerms {
    operations @0 :List(Operation);
    constraints @1 :Constraints;
    expiresAt @2 :T.Timestamp;
    metadata @3 :T.StringMap;
}
```

1. **Two implementations?** Yes — the approver's policy chooses the terms; the contract
   only says the terms may not exceed the request.
2. **Needed?** Yes — without a grant shape there is nothing to grant.
3. **Crosses?** Yes — it is the authority that crosses back.
4. **Ten years?** Yes — the canonical `Operation` algebra and the canonical `Constraints`.
   A first grant is **always** expiring, stated in the type.
5. **Swap-safe?** Yes — narrowing rules are provider policy.

### `ApprovalGrant` / `ApprovalDenial` — `schema/capability.capnp:644`, `:658`

1. **Two implementations?** Yes — the grant is a `Capability`, enforced by whatever
   capability system the provider runs.
2. **Needed?** Yes — a decision must be actionable and auditable.
3. **Crosses?** Yes — both carry the canonical `AuditEntry` receipt.
4. **Ten years?** Yes — no bespoke receipt type; the tree's ONE audit shape is used.
5. **Swap-safe?** Yes — swapping the audit backend changes the entry, not the grammar.

### `ApprovalOutcome` / `ApprovalEvent` / `ApprovalPending` / `ApprovalChallenge` /
`ApprovalRecord` / `ApprovalRequestId` — `schema/capability.capnp:669`–`:739`

1. **Two implementations?** Yes — a pending request may be decided, challenged or left
   pending; the union has an `unknown` arm for a decision kind this schema does not name.
2. **Needed?** Yes — a requester must be able to observe its own request and an approver
   must be able to list what is waiting.
3. **Crosses?** Yes — the event stream carries the decision.
4. **Ten years?** Yes — `ApprovalRequestId` is opaque (`UInt64` inside a struct that
   grants nothing and names nobody); the rest are canonical shapes.
5. **Swap-safe?** Yes — the subscription model is the tree's one (a reference, a bounded
   pull, a cancel).

### `interface Approval` / `interface ApprovalAdmin` — `schema/capability.capnp:744`, `:757`

1. **Two implementations?** Yes — holding the reference is the authority; no method takes
   a token, so there is no per-call policy to be incompatible with.
2. **Needed?** Yes — the requester's handle and the provider's decision surface.
3. **Crosses?** Yes — `approve` returns the grant and its receipt; `deny` returns the
   receipt of the refusal.
4. **Ten years?** Yes — the same shape as `ProviderSubscription`.
5. **Swap-safe?** Yes — swapping the decision engine changes what `approve` grants, not
   the interface.

### `AuditEventType.approvalRequested @11 / approvalApproved @12 / approvalDenied @13` —
`schema/capability.capnp:489`

1. **Two implementations?** Yes — the decision is filterable by type without a second
   event vocabulary.
2. **Needed?** Yes — an auditor asks "was this approved, and when".
3. **Crosses?** Yes — the audit entry is the receipt.
4. **Ten years?** Yes — appended **after** `custom @10`, so no ordinal moved.
5. **Swap-safe?** Yes — the event names what happened, not how it was decided.

### The folded domain surfaces — `audio`, `contacts`, `speech`, `access`, `compositor`

1. **Two implementations?** Yes — a domain's own vocabulary is **context**
   (`metadata :T.StringMap`), never a type the provider must understand.
2. **Needed?** Yes — these are the surfaces a consumer actually calls.
3. **Crosses?** Yes — every one of them is an authority request.
4. **Ten years?** Yes — the request shape is canonical and will not drift per domain.
5. **Swap-safe?** Yes — the domain's backend is free to decide differently.

## What changed, domain by domain

The fold rule, applied uniformly: **the domain's request struct is deleted; its fields
land in `ApprovalRequest` (or in the canonical request the domain method now takes); the
domain's decision/record struct is deleted; the canonical `ApprovalOutcome`,
`ApprovalGrant`, `ApprovalDenial` and `AuditEntry` carry the decision; the domain's
method keeps its ordinal and is re-typed to
`(request :ApprovalRequest) -> (approval :Approval)`.**

| Domain | Before (removed) | After | Domain context now travels as |
|---|---|---|---|
| `audio.capnp` | `recordConsent @26 (request :RecordConsentRequest) -> (decision :ConsentDecision)`; `requestMicAccess @73 (request :MicAccessRequest) -> (decision :MicAccessDecision)`; `struct RecordConsentRequest { appId, purpose, dataTypes :List(RecordableDataType), expiresAt, perSession }`; `struct ConsentDecision { granted :Bool, grantedUntil, reason, receiptId :Text, denialReason :T.Error }`; `struct MicAccessRequest { appId, sources :List(MicSourceType), purpose, foregroundOnly, duration }`; `struct MicAccessDecision { granted :Bool, grantedSources, reason, receiptId :Text }`; `enum RecordableDataType` | `recordConsent @26 (request :C.ApprovalRequest) -> (approval :C.Approval)` (`audio.capnp:105`); `requestMicAccess @73 (request :C.ApprovalRequest) -> (approval :C.Approval)` (`audio.capnp:204`) | recording: `metadata` keys `"appId"`, `"purpose"`, `"dataTypes"`, `"perSession"`; microphone: `"appId"`, `"sources"`, `"purpose"`, `"foregroundOnly"`, `"duration"`. The closed `RecordableDataType` enum became **open conformance tokens** `recordableDataTypeAudio/Video/Biometric/Environmental` (`audio.capnp:1338`) and `micSourceMicrophone/SystemAudio/ScreenAudio/Ambient` (`audio.capnp:1347`). `enum MicSourceType` **stays** — it types the *state* record `MicAccess.allowedSources`, not a request |
| `contacts.capnp` | `recordConsent @7 (contactId :T.ContactId, consent :ContactConsent) -> T.VoidResult`; `revokeConsent @8 (contactId :T.ContactId, consentScope :Text) -> T.VoidResult`; `getConsentStatus @9 (contactId :T.ContactId) -> (consents :List(ContactConsent))`; `struct ContactConsent { consentedAt, scope, expiresAt, revokedAt, recordedBy :T.UserId }`; `Contact.consent @21 :List(ContactConsent)`; `const consentStorage/Sharing/Analytics/Marketing/All` | `requestApproval @7 (request :C.ApprovalRequest) -> (approval :C.Approval)` (`contacts.capnp:180`); `revokeApproval @8 (grant :C.ApprovalGrant) -> T.VoidResult` (`contacts.capnp:187`); `getApprovals @9 (contactId :T.ContactId) -> (approvals :List(C.ApprovalRecord))` (`contacts.capnp:192`) | `metadata` key `"scope"` (the scope tokens moved to `capability.capnp:792`–`:796` as `approvalScopeStorage/Sharing/Analytics/Marketing/All`) and `"contactId"`. `ContactConsent.recordedBy :T.UserId` — the record's peer-identity field — is gone: the actor is in the canonical `AuditEntry.actor`, and the audit entry is **not** an authority input (E18) |
| `speech.capnp` | `VoiceCloneRequest.consentProof @3 :Data`; `VoiceCloneProvenance.consentAttestation @1 :Data` | `VoiceCloneRequest.parameters @3 :T.StringMap` (the proof field is deleted — `speech.capnp:334`); `VoiceCloneProvenance.receipt @1 :C.AuditEntry` (`speech.capnp:349`) | the request's own parameters (language, quality) stay in `parameters`; the **proof** moved to the canonical `ApprovalRequest.proof`, and the **attestation** became the canonical `AuditEntry` |
| `access.capnp` | `RecoverySession.adminApprovalRequired @6 :Bool`; `RecoveryResult.requiresApproval @3 :Void` | `RecoverySession.approval @6 :C.Approval` (`access.capnp:294`); `RecoveryResult.requiresApproval @3 :C.Approval` (`access.capnp:711`) | none — the flag became the canonical approval **reference** itself, so "an admin must approve" is now "hold this approval handle" |
| `compositor.capnp` | `DenialReason.requiresConsent @3` | `DenialReason.requiresApproval @3` (`compositor.capnp:148`) | none — a denial reason names the canonical primitive |

### The canonical family, as it now stands

`schema/capability.capnp:600`–`:768`:

```
struct ApprovalRequest   { target, operations, constraints, expiresAt, proof, metadata }
struct ApprovalTerms     { operations, constraints, expiresAt, metadata }
struct ApprovalGrant     { capability :Capability, receipt :AuditEntry, metadata }
struct ApprovalDenial    { reason :Text, receipt :AuditEntry, metadata }
struct ApprovalPending   { requestedAt, requestId, metadata }
struct ApprovalChallenge { challenge :T.DataHandle, metadata }
struct ApprovalOutcome   { union { granted, denied, pending, unknown } }
struct ApprovalEvent     { timestamp, union { decided, challenged, unknown } }
struct ApprovalRecord    { requestId, request, requestedAt, decided, grant, metadata }
struct ApprovalRequestId { id @0 :UInt64 }

interface Approval {
    pull @0 (maxEvents :UInt32) -> (events :List(ApprovalEvent));
    answer @1 (proof :T.DataHandle) -> T.VoidResult;
    cancel @2 () -> T.VoidResult;
}

interface ApprovalAdmin {
    approve @0 (requestId :ApprovalRequestId, terms :ApprovalTerms) -> (grant :ApprovalGrant);
    deny @1 (requestId :ApprovalRequestId, reason :Text) -> (receipt :AuditEntry);
    listPending @2 (pagination :T.Pagination) -> (requests :List(ApprovalRecord), total :UInt32);
}
```

Reached through:

```
CapabilityService.enroll @16 (request :ApprovalRequest) -> (approval :Approval);          # :318
CapabilityService.approvalAdmin @17 (authority :Capability) -> (admin :ApprovalAdmin);   # :328
```

`enroll @16` keeps its ordinal and its name (the name is now a little narrower than the
shape it returns — it returns an approval, not an enrolment); `approvalAdmin @17` is the
same accessor as before, renamed to say what it grants.

## Removals under the pre-publish carve-out (named, with replacements)

The tree is pre-publish (`README.md`), so a shape that has just been duplicated may be
removed. **Every removal below is named, with the reason and the replacement.** No
**interface method** was removed, renumbered or reordered: the domain methods keep their
ordinals and their positions, re-typed onto the canonical grammar.

### Structs and enums removed

| Removed | Where | Why | Replaced by |
|---|---|---|---|
| `struct RecordConsentRequest` | `audio.capnp` (was `:476`) | A second, audio-shaped request grammar; the request is now the canonical `ApprovalRequest` | `C.ApprovalRequest` + `metadata` keys (`appId`, `purpose`, `dataTypes`, `perSession`) |
| `struct ConsentDecision` | `audio.capnp` (was `:493`) | A second decision grammar — and its `receiptId :Text` was a **second receipt**, the exact fork H1 exists to close | `C.ApprovalOutcome` → `C.ApprovalGrant` / `C.ApprovalDenial`, receipt = canonical `AuditEntry` |
| `enum RecordableDataType` | `audio.capnp` (was `:485`) | A closed vocabulary for a context field; a 2046 data type had no spelling | open conformance tokens `recordableDataTypeAudio/Video/Biometric/Environmental` (`audio.capnp:1338`), carried as text in `metadata["dataTypes"]` |
| `struct MicAccessRequest` | `audio.capnp` (was `:1053`) | A second, microphone-shaped request grammar | `C.ApprovalRequest` + `metadata` keys (`appId`, `sources`, `purpose`, `foregroundOnly`, `duration`) |
| `struct MicAccessDecision` | `audio.capnp` (was `:1062`) | A second decision grammar, with its own `receiptId :Text` | `C.ApprovalOutcome`, receipt = canonical `AuditEntry` |
| `struct ContactConsent` | `contacts.capnp` (was `:467`) | A second, contact-shaped consent record — with its own `recordedBy :T.UserId` peer-identity field | `C.ApprovalRecord` (the request, the decision, the timestamps) + canonical `AuditEntry` for the actor and the receipt |
| `const consentStorage/Sharing/Analytics/Marketing/All` | `contacts.capnp` (was `:526`–`:530`) | The scope vocabulary belongs to the approval grammar, not to the contact domain that published it first | `const approvalScopeStorage/Sharing/Analytics/Marketing/All` (`capability.capnp:792`–`:796`) |

`ConsentScope` was **not** an enum in this tree — the file's own header records that it
had already been deleted in an earlier wave, and the scope was an open `Text` plus five
conformance constants. The fold therefore had no closed scope enum to remove; it moved
the open vocabulary to the approval grammar and took the vocabulary's *name* out of the
consent namespace.

### Fields removed (and the ordinals that had to move with them)

| Removed | Where | Why | Replaced by |
|---|---|---|---|
| `Contact.consent @21 :List(ContactConsent)` | `contacts.capnp` (was `:200`) | A per-contact list of consent records — the second grammar, stored | `getApprovals @9` on the gated surface returns the canonical `C.ApprovalRecord`s |
| `VoiceCloneRequest.consentProof @3 :Data` | `speech.capnp` (was `:323`) | A bearer proof carried **in the request** was a second authority path (E18): two artefacts could say "you may clone this voice", and a backend checking one and not the other would clone on the weaker of the two | the canonical `ApprovalRequest.proof`, at the point where the authority is acquired |
| `VoiceCloneProvenance.consentAttestation @1 :Data` | `speech.capnp` (was `:334`) | A bespoke attestation blob — a second proof shape | `VoiceCloneProvenance.receipt @1 :C.AuditEntry` (the canonical receipt) |

**Two field ordinals moved, because Cap'n Proto does not allow ordinal holes** (`capnp
compile` → `error: Skipped ordinal @1. Ordinals must be sequential with no holes.`):

* `contacts.capnp`: `Contact.consent @21` removed → `Contact.version` moved **`@22` →
  `@21`** (`contacts.capnp:261`). The field's name, type and meaning are unchanged.
* `speech.capnp`: `VoiceCloneRequest.consentProof @3` removed → `VoiceCloneRequest.parameters`
  moved **`@4` → `@3`** (`speech.capnp:334`). The field's name, type and meaning are
  unchanged.

No **method** ordinal moved. `recordConsent @26`, `requestMicAccess @73`,
`recordConsent @7`/`revokeConsent @8`/`getConsentStatus @9`, `enroll @16` and
`enrollmentAdmin @17` all keep their ordinals and their positions in their interfaces.

### Names renamed (no shape removed)

| Before | After | Where | Why |
|---|---|---|---|
| `Enrollment*` (10 structs, 2 interfaces) | `Approval*` | `capability.capnp` | The family is the tree's **approval** primitive; "enrolment" names one use of it (the first grant) and would have invited a second one. The H7 flow is unchanged: `enroll @16` still returns the requester's handle on its own request |
| `interface Enrollment` | `interface Approval` | `capability.capnp:744` | as above |
| `interface EnrollmentAdmin` | `interface ApprovalAdmin` | `capability.capnp:757` | as above |
| `CapabilityService.enrollmentAdmin @17` | `CapabilityService.approvalAdmin @17` | `capability.capnp:328` | the method grants the *approval* surface; the ordinal is unchanged |
| `CapabilityService.enroll @16` | **name kept**, re-typed to `(request :ApprovalRequest) -> (approval :Approval)` | `capability.capnp:318` | deleting or renaming an existing method name would break every client for no gain; the shape behind it is canonical now |
| `AuditEventType.enrollmentRequested/Approved/Denied` | `approvalRequested @11` / `approvalApproved @12` / `approvalDenied @13` | `capability.capnp:489` | the event names the decision; the ordinals are unchanged and appended after `custom @10` |
| `Audio.recordConsent @26` | **name kept**, re-typed | `audio.capnp:105` | as `enroll`: the ordinal is permanent, the shape is canonical |
| `Audio.requestMicAccess @73` | **name kept**, re-typed | `audio.capnp:204` | as above |
| `Contacts.recordConsent @7` | `Contacts.requestApproval @7` | `contacts.capnp:180` | the old name said "consent" — the vocabulary this wave removes; the ordinal is unchanged |
| `Contacts.revokeConsent @8` | `Contacts.revokeApproval @8` | `contacts.capnp:187` | as above |
| `Contacts.getConsentStatus @9` | `Contacts.getApprovals @9` | `contacts.capnp:192` | as above |
| `DenialReason.requiresConsent @3` | `DenialReason.requiresApproval @3` | `compositor.capnp:148` | as above |

## What was deliberately NOT folded

| Not folded | Why |
|---|---|
| **`location.capnp`'s `PrivacyLevel` (`coarse`/`fine`/`exact`/`none`/`custom`) and `setPrivacyLevel @14` / `getPrivacyLevel @15`** | `PrivacyLevel` is a **precision vocabulary**, not an approval. It says how precisely a location may be reported, and it is set by the **holder of the capability** about its own data — there is no requester/approver pair and no decision. Folding it onto the approval primitive would make a privacy *preference* into a permission *request*, and would give the location domain a second way to say "this may be shared" — exactly the drift this wave removes. It is a closed enum, and a 2046 precision level would have no spelling; that is a **separate** E16-class problem, recorded as a residual below, not part of this fold |
| **`signature.capnp`'s threshold counters** | A signature quorum threshold is a cryptographic property of the signature set, not a user permission. Nothing there says "a human said yes". |
| **`clipboard.capnp`** | Already clean: `requireConsent` was removed in an earlier wave; there is no consent shape left to fold. |
| **`biometric.capnp`'s `VoiceEnrollmentProfile`, `EnrollSubscription`, `partialEnrollment`; `access.capnp`'s `MfaEnrollment`; `auth.capnp`'s credential enrolment; `types.capnp`'s `MfaEnrollmentId`** | These are **enrolments of secrets and profiles into a device** — a voice template, an MFA factor, a credential. They are not approvals: nobody is asked for permission, and there is no requester/approver pair. The word "enrolment" here means "install", and folding it would be a false positive. The name collision was checked before the rename (see "Mistakes found and fixed", #5). |
| **Any second decision shape, receipt shape, scope enum or method** | The point of the wave. |
| **A uid/gid/`CAP_*`/role/path input on the new shapes** | E18 (this wave) measures it; the contract refuses to introduce one. |
| **H1 (one audit grammar) and H4 (one attestation grammar)** | Separate holes, explicitly out of scope. This wave *uses* the canonical `AuditEntry` and the canonical `ServiceAttestation` rather than minting parallels. |

## Mistakes found and fixed

1. **The canonical grammar was first going to live in `types.capnp`.** That would have
   created an **import cycle**: `capability.capnp` imports `types.capnp`, and
   `discovery.capnp` imports `capability.capnp`, so a types-level approval grammar that
   capability needs would have to be imported by types — impossible. **Fixed** by keeping
   the canonical grammar in `capability.capnp`, which already owns `Capability`,
   `Operation`, `Constraints`, `AuditEntry` and the authority algebra, and importing it
   into the domains (`using C = import "capability.capnp";`).

2. **The first fold plan deleted the domain methods** (`recordConsent @26`,
   `requestApproval @7`, …) as part of the deduplication. Deleting an interface method
   **renumbers every later method in that interface** — a wire change the append-only rule
   forbids outright, and the carve-out does not cover method ordinals. **Fixed** by keeping
   every method, its ordinal and its position, and re-typing it to the canonical request
   and response. The methods remain **domain-named aliases**; they are now thin, honest
   forwarders onto one grammar, and they are named as an open item in the
   residual list below.

3. **`Contact.consent @21` was deleted, which forced `version @22` → `@21`.** Cap'n Proto
   does not allow ordinal holes (`capnp compile` → `error: Skipped ordinal @1. Ordinals
   must be sequential with no holes.`), so removing a field in the middle of a struct
   forces the following fields to move. **Fixed** under the pre-publish carve-out, with the
   move named here and in the file itself (`contacts.capnp:246`).

4. **`VoiceCloneRequest.consentProof @3` was deleted, which forced `parameters @4` → `@3`.**
   The same no-holes rule. **Fixed** the same way, with the reason written into
   `speech.capnp:324`.

5. **Name collisions were checked tree-wide before the rename.** The tree already declares
   `MfaEnrollmentId` (`types.capnp:65`), `MfaEnrollment` (`access.capnp:510`),
   `VoiceEnrollmentProfile` (`biometric.capnp:238`), `EnrollSubscription`
   (`biometric.capnp:346`). `Approval*` was checked against the whole tree and collides
   with nothing; E12 stayed at its pre-existing 1 (`ProxyConfig`).

6. **The scope vocabulary had to move with the grammar.** `contacts.capnp` published
   `consentScopeStorage/Sharing/Analytics/Marketing/All`. Leaving them there would have
   kept a consent vocabulary alive under a new spelling. **Fixed** by moving them to
   `capability.capnp:792`–`:796` as `approvalScope*` — the scope belongs to the approval
   grammar, not to the contact domain that happened to publish it first.

7. **`AuditEventType`'s three variants were appended after `custom @10`, not inserted
   before it.** Inserting them would have renumbered `custom` — a wire change to an enum
   other schemas import. **Fixed** by appending `approvalRequested @11`,
   `approvalApproved @12`, `approvalDenied @13`.

## The Agnostic Test

> *Is this an external contract — what two components exchange to interoperate — or an
> internal implementation — how a component works?*

**External, and only external.** What crossed the wire before this wave was a
domain-specific pair of blobs whose meaning depended on which domain they came from: a
`RecordConsentRequest` meant one thing to the audio service and nothing to anyone else; a
`ContactConsent` meant one thing to the contact service. What crosses now is
`ApprovalRequest` → `Approval` → `ApprovalOutcome` → `AuditEntry`: the same four shapes
for audio, for contacts, for speech cloning, for session recovery, and for whatever
domain is invented in 2035. The **context** that made each domain's request intelligible
(`recordableDataTypes`, `sources`, `contactId`, `scope`) is free-form metadata, which is
exactly what it is: not part of the contract, only part of the conversation.

Nothing internal leaked in: no approval policy, no prompt text, no human-presence
mechanism, no "the approver must be a parent" rule, no notification strategy. The provider
decides how it asks a human; the contract carries only the request, the decision and the
receipt.

## The Swap Test

> *If a swap breaks the protocol, the protocol leaked implementation.*

Swap the approval engine — a provider that asks a human through a modal dialog, one that
runs a policy engine, one that delegates to a device-local biometric prompt, one that
approves automatically because the peer already holds a capability. **The wire does not
move.** The request is the same, the terms are the same, the grant is the same
`Capability`, the receipt is the same `AuditEntry`.

Swap the domain — the audio service becomes a WASAPI backend, a PipeWire graph, a cloud
transcoder. **The wire does not move.** `recordConsent @26` still takes an
`ApprovalRequest`.

Swap the capability system — the tree's `Capability` becomes an RPID, a Linux keyring, a
cloud IAM policy. **The wire does not move.** `ApprovalGrant.capability` is still a
`Capability` reference, attenuated and revoked by the same algebra.

The one swap that *would* have broken the wire was the one this wave removed: a provider
whose recording flow and whose contact-sharing flow used different decision shapes could
not be swapped for a provider whose recording flow uses the canonical one, because the
client had to be rewritten per domain. After the fold, one provider implementation serves
every domain.

## Validator evidence

`E15`'s scope was renamed with the family (`Enrollment*` → `Approval*`), so the rule
keeps measuring the promise surface it was written for; the new rules `E16`–`E18` are
documented in `E16-E18-hardening.md`.

On the tree this wave leaves behind:

```
E15 hits (all schemas)        : 0
```

Full before/after counts are in `report.md` §0.1 and §10, and in
`E16-E18-hardening.md` §"Validator: before / after".
`capnp compile -o- schema/*.capnp` exits **0** with **0 bytes** on stderr.

## Residual risk

1. **The domain methods survive as aliases.** `recordConsent @26`,
   `requestMicAccess @73`, `requestApproval @7`, `revokeApproval @8` and `getApprovals @9`
   still exist as domain-named entry points, because deleting them would renumber every
   later method in their interfaces. They are re-typed onto the canonical grammar, so they
   are aliases, not a second grammar — but a client can still call `recordConsent` rather
   than `enroll`, and two spellings of one flow is one more thing to keep straight. The
   honest fix is to delete the aliases in a **post-publish** wave that can renumber, or to
   deprecate them by documentation and a later removal. *Open item.*

2. **`audio.capnp` keeps a mic state record and an ungated mic surface.** `MicAccess` /
   `MicAccessEntry` remain as the *state* of a granted microphone grant, and
   `requestMicAccess @73` is not itself gated behind a capability — the authority comes
   from the approval the request produces, not from the call. That is the H7 shape
   (`enroll` is ungated for the same reason), but it is the same "ungated genesis point"
   shape that `issue @0` has. *Open item for the next wave.*

3. **`ApprovalRequest.target` is free-form text.** The backend resolves it; the protocol
   never says what a target means. A provider that cannot resolve a target must refuse —
   but the refusal is a provider behaviour, not a contract guarantee. This is the same
   deliberate looseness as `IssueRequest.target`.

4. **`metadata` is the escape hatch, and it is free text.** A domain's context (scope
   token, recordable data types, app id) travels as `T.StringMap`. Two providers may read
   different keys — the contract defines no key vocabulary, only the **scope** tokens at
   `capability.capnp:792`–`:796` as published conventions. A domain that needs a
   structured context will want a typed one; that is a later wave, and it must not become
   a second authority grammar.

5. **`AuditEntry.actor` has no honest value for an anonymous requester** (inherited from
   H7 and unchanged): the decision is audited, the requester is not nameable without a
   peer-identity grammar. *Founder call, unchanged.*

6. **The revocation path is per domain.** `revokeApproval @8` takes an `ApprovalGrant` and
   `revokeMicAccess @74` takes an app id; the **canonical** revocation of a capability is
   `CapabilityService.revoke`, and a provider may also revoke on the `Capability` itself.
   The domain-level revoke methods are conveniences over the canonical algebra, but a
   provider that implements only the domain method has a second revocation path. *Open
   item.*

7. **Nothing implements any of this yet.** The wave is a contract wave: the fold is
   *specified*, not *demonstrated*. A conformance suite that proves one provider serves
   audio, contacts and speech through the same approval flow is Phase 2's work.

8. **`location.capnp`'s `PrivacyLevel` is still a closed enum** (`location.capnp:37`) —
   `coarse`/`fine`/`exact`/`none`/`custom`. It is a precision vocabulary, not an approval,
   so this wave did not fold it; but a 2046 precision level has no spelling, which is the
   same class of defect E16 measures for transports. **E16 does not report it** because the
   rule measures *transport/scheme* positions, and a precision level is neither. Recorded
   here so it is not mistaken for something this wave fixed. *Open item for the next
   hardening wave.*
