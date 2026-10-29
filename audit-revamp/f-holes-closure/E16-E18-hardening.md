# E16–E18 — the hardening rules: no required transport, complete promise surfaces, no second authority path

**Batch:** F (holes closure) · **Date:** 2026-10-28 · **Tree:** `smart-protocol-official/`
**File touched:** `scripts/validate.py` (rules + one refinement to E11)
**Schema fixes the rules forced:** `schema/bluetooth.capnp`, `schema/print.capnp`,
`schema/system.capnp`
**Severity:** REPORT tree-wide, exactly like E9–E15 — the rules are measured over every
schema, and each is green on the tree this wave leaves behind.

## The question

> **What stops the tree from growing the three defects that make a contract unusable in
> ten years: a frozen transport vocabulary, a promise surface that asks the client to
> know something it promised not to have to know, and a second authority path that
> decides permission by WHO the caller is?**

Three rules, one per defect. Each is a **mechanical** rule over the parsed schema — not a
review checklist — and each is measured tree-wide, not on a scope somebody remembered to
keep up to date.

### E16 — no required transport

> *"transport/scheme appears only as an open token; no schema may require a specific
> one."*

The tree already believed this: `system.capnp`'s `SystemInfo.arch` is an open token
("x86_64", "aarch64", "riscv64", or a 2046 one), `discovery.capnp`'s endpoint scheme is an
open token, and `endpoint.capnp`'s address contract carries no transport at all. Two
files disagreed: `bluetooth.capnp` typed its transport as a closed `BleTransport` enum,
and `print.capnp` typed its transport as a closed `PrintTransport` enum. Both froze 2026's
list into an eternal contract: a 2046 transport had no spelling, and a consumer that
compared the enum had to know the list was incomplete.

**The rule.** A position whose *normalized name* ends with `transport`/`transports` or
`scheme`/`schemes` is a transport position. If such a position is typed with a **closed
enumeration**, it is reported. Open forms pass: `Text`, `List(Text)`, `T.MimeType`,
`List(T.MimeType)`, and a struct whose own transport field is an open token (`List(
AudioTransportInfo)` is a list of open tokens, not a closed list). The rule also reports
a transport-named **constant** whose value fixes a transport spelling (`none`, `any`,
`default`, `unspecified`, `auto` are sentinels and pass).

**Why by name and not by type?** Because the consumer's question is "is this field a
transport?", and a consumer asks that of the *name*. A rule keyed on type names would
have to enumerate every transport-ish type in the tree and would go stale on the first
new one; a rule keyed on the position's name catches the position wherever it lives. The
name test is deliberately conservative — a field named `transport` is reported only when
its type is closed, so the rule cannot fire on a genuinely open token.

**What it forced.** `BleTransport` and `PrintTransport` were deleted; the two positions
and the one result became open `Text` tokens, with the documented vocabulary written in
prose (a reader may recognise "classic"/"le"/"dual" and "ipp"/"ipps"/"airprint"/…; a
writer is never bound by them).

### E17 — the promise surfaces are complete

> *"discovery, bootstrap/announce, ABI negotiation and capability issuance are reachable
> THROUGH the contract, and no promise surface requires prior knowledge of an address."*

H0 made "learn that a provider exists" contract-defined; H7 made "ask for the first
authority" contract-defined. But the **bootstrap** was still the host's job: the tree
declared `Discovery`, `AbiService` and `CapabilityService` and then never returned them
from any method. A client had to be *told* where they were — by a path, a socket name, a
bus name or an out-of-band injection. That is the promise with a hole in it: the client
still needs to know a service name before it can use the contract.

**The rule**, in three parts:

1. **Reachability.** Each promise interface — `Discovery`, `ProviderSubscription`,
   `ProviderAnnouncer`, `AbiService`, `CapabilityService`, `Approval`, `ApprovalAdmin` —
   must be **returned by a method** somewhere in the tree. Not "declared"; *returned*.
   E14's root heuristic (a file's first-declared interface may be a host-injected root)
   is deliberately not used: a promise surface is never host-injected.
2. **No address in a promise request.** `ObserveRequest`, `AbiHandshakeRequest` and
   `ApprovalRequest` may not carry an address — by type (`EndpointAddress`,
   `ServiceEndpoint`, `Uri`, `IpAddress`, `SocketAddress`, `FilePath`, `MacAddress`) or
   by name (`address`/`addresses`, `uri`/`url`, `endpoint`/`endpoints`, `host`/`hostname`,
   `socket`/`socketPath`, `path`/`filePath`, `ipAddress`, `port`/`ports`).
3. **No address in a promise method.** No method *on* a promise interface may take an
   address parameter.

**What it forced.** `system.capnp` gained three accessors on `interface System`:

```
discovery @8 () -> (service :D.Discovery);
abi @9 () -> (service :A.AbiService);
capability @10 () -> (service :C.CapabilityService);
```

They are **ungated**: a peer holding nothing can still ask where discovery lives and
what it speaks — a client with no authority must be able to *start*. The `issue @0`
precondition stays where it was (a conformance obligation of the capability surface, not
an access check on the accessor), and gating these three would have restored exactly the
prior knowledge the promise exists to remove.

### E18 — no second authority path (contract side)

> *"no peer classification (uid/gid/`CAP_*`), no compound role strings, no path-derived
> trust in any authority input."*

E11 measures authority **inside** the contract: no per-method token, no authority-by-
string. E18 measures the other half — the vocabulary that would let an implementation
decide authority by **who the caller is** instead of by **what the caller holds**:

1. **Peer classification.** `uid`, `gid`, `euid`, `egid`, `suid`, `sgid`, `fsuid`,
   `fsgid`, `peerUid`, `peerGid`, `callerUid`, `callerGid`, `ownerUid`, `ownerGid`,
   `processUid`, `processGid`, `posixUid`, `posixGid`, `peerCredentials`… typed as a
   **scalar** (`Text`, `Bool`, a number). A *typed* id wrapper (`T.UserId`) is the tree's
   own vocabulary and is not raw classification, so it is not reported — the rule reports
   the shape a raw POSIX classification takes, not the word.
2. **Privilege flags.** Any name containing `CAP_`, or whose normalized form contains a
   POSIX privilege stem (`netadmin`, `sysadmin`, `netraw`, `dacoverride`, `setuid`,
   `setgid`, `mknod`, `macadmin`, `sysmodule`, `auditwrite`, `perfmon`, …). The stems are
   a **denylist in the validator**, never in the contract: the validator may know today's
   bad names; the contract may not carry them. (The tree's 21 `capCreateWindow`-style
   compositor capability **tokens** are open tokens, not privilege flags, and are not
   reported — the check is for the privilege spelling, not for the word "cap".)
3. **Compound role strings.** `roleName`, `peerRole`, `userRole`, `appRole`, `accessRole`,
   `principalRole`, `requiredRole`, `allowedRole`, `callerRole`, `clientRole`,
   `assignedRole`, `groupRole`, `securityRole`, `operatorRole` typed as text. (The bare
   `role`/`roles` are **E11's** business, and E11 still reports them: four domain
   vocabularies — `OrganizationName.role`, `ContentRef.role`, `VCardContact.role`,
   `VCardOrganization.role` — plus two `sandbox.capnp` per-method tokens. The compound
   spellings exist because E11's exact-name set does not match them.)
4. **Path-derived trust.** `trustPath`, `trustedPath`, `pathTrust`, `allowPath`,
   `allowedPath`, `pathDerived`, `derivedFromPath`, `basedOnPath`, `pathBasedTrust`,
   `trustSocket`, `trustedSocket`, `socketTrust`, `trustFile`, `trustedFile`,
   `fileTrust` typed as a scalar — "I trust you because of where you are on the
   filesystem" is a place, not a grant.

**The one exemption.** `vcard.capnp`'s `VCardContact.uid` is the **vCard UID property**
(a contact identifier from the vCard specification), not a POSIX uid, and it is not in an
authority position. It is exempted by `(file, name)` — the same discipline as
`AUTHORITY_FALSE_POSITIVES` and `R2_ESCAPE_HATCH`: the exemption cannot be inherited by
another schema declaring a same-named type.

**The implementation half is not measurable here.** The host-rolled
`uid == 0 || CAP_NET_ADMIN` check in `smart-lib-ng/src/serve/mod.rs` is in another
repository; the contract cannot see another repository's source. It is named in the
residual list below as the **host wave's** work, and this wave does not claim it.

## The five questions — for the rules themselves

| # | Question | Answer | Why |
|---|---|---|---|
| 1 | Can two completely different implementations satisfy this contract? | **Yes** | The rules constrain the *contract*, not the implementation. An implementation that speaks over TCP, over a shared-memory channel, over a 2046 transport invented later, and a provider that decides approvals by policy engine or by human all satisfy the same schemas. |
| 2 | Does a consumer need this to interoperate with a provider? | **Yes** | A consumer needs to know that the transport vocabulary is open (so its 2046 transport is expressible), that the promise surfaces are reachable without knowing a service name, and that no second authority path exists to be negotiated behind the provider's back. |
| 3 | Is this describing data that crosses a trust boundary? | **Yes** | E17 is about the bootstrap of the trust boundary (how a client reaches the first authority surface); E18 is about what may cross it as an authority claim. |
| 4 | Will this still make sense in ten years, on different hardware? | **Yes** | This is the question the three rules exist to keep answering. A frozen transport list, a host-injected root and a uid check all fail it; the rules make each failure mechanical rather than a matter of reviewer attention. |
| 5 | Would swapping the underlying implementation break the contract? | **No** | Swapping the transport, the bootstrap mechanism or the approval policy does not move the wire. E16 makes the transport explicit; E17 makes the bootstrap explicit; E18 forbids the vocabulary that would let a swap smuggle in a second authority model. |

**Agnostic Test.** Each rule is *external*: it constrains what two components exchange
(the transport token a provider publishes; the interface a client is handed; the absence
of a uid in an authority input). None of them says how a component works — not which
transport to use, not how the bootstrap is carried, not what the approver is.

**Swap Test.** Swap the transport (TCP → shared memory → a 2046 mechanism): the contract
does not move, because the transport is a token and the rule keeps it open. Swap the
bootstrap (a host-injected root → a returned interface): the contract does not move,
because the returned interface is the same interface. Swap the authority model (capability
→ POSIX uid → a cloud IAM policy): the contract **breaks** if a uid or a `CAP_*` flag
enters the wire — which is exactly what E18 makes impossible, so the swap fails *at the
contract*, loudly, instead of failing silently in one provider.

## What changed in the schemas (what the rules forced)

| Change | File | Why |
|---|---|---|
| `BluetoothDevice.transport @11 :BleTransport` → `:Text` | `bluetooth.capnp:98` | E16 — a closed enumeration of today's transports |
| `ScanFilter.transport @3 :BleTransport` → `:Text` | `bluetooth.capnp:628` | E16 — same |
| `enum BleTransport` **deleted** (was `bluetooth.capnp:118`) | `bluetooth.capnp` | E16 — the enumeration itself was the defect; the documented vocabulary ("classic", "le", "dual") moved into the field's prose |
| `Print.getTransport @20 -> (transport :PrintTransport)` → `:Text` | `print.capnp:100` | E16 — a closed enumeration of today's transports |
| `enum PrintTransport` **deleted** (was `print.capnp:341`) | `print.capnp` | E16 — same; the vocabulary is now prose |
| `System.discovery @8 () -> (service :D.Discovery)` | `system.capnp` | E17 — the promise surface must be reachable through the contract |
| `System.abi @9 () -> (service :A.AbiService)` | `system.capnp` | E17 |
| `System.capability @10 () -> (service :C.CapabilityService)` | `system.capnp` | E17 |
| `using D/A/C = import "discovery.capnp" / "abi.capnp" / "capability.capnp"` | `system.capnp:48`–`:50` | the accessors need the types; the import graph has no cycle (discovery → capability → types; system → all three) |

**Pre-publish carve-out:** two enums were removed under it. They were closed
vocabularies whose only purpose was to freeze a list; each is named above with its
replacement (an open `Text` token plus prose). **No method ordinal moved**: the three
accessors are appended at `@8`, `@9`, `@10`, after `shutdown @7`.

## The refinement to E11 (and why the count did not move)

E11's accessor exemption — "a `Capability` parameter is legal when the method returns a
service, the `ai.capnp` precedent" — used the **same file's** interface names. The three
new accessors return interfaces declared in **other** files (`D.Discovery`,
`A.AbiService`, `C.CapabilityService`), so the old test could not see them and would have
reported the accessors as per-method tokens.

**Fix:** the exemption now uses the **global** set of interface names — the result must
be an interface declared *somewhere in the tree*, not merely a capitalised word. The
rule's meaning is unchanged, and the tree-wide count is **unchanged at 6**. The six E11
findings are the pre-existing ones, and the refinement changed none of them:

```
E11 contacts.capnp:275 struct OrganizationName.role :Text — an authority declaration as free text/flag; use a Capability reference
E11 content.capnp:341 struct ContentRef.role :Text — an authority declaration as free text/flag; use a Capability reference
E11 sandbox.capnp:150 SandboxCapabilityAdmin.grant(capability :Capability) — authority must be the interface reference granted at acquisition, not a per-method token
E11 sandbox.capnp:150 SandboxCapabilityAdmin.revoke(capabilityId :T.CapabilityId) — authority must be the interface reference granted at acquisition, not a per-method token
E11 vcard.capnp:365 struct VCardContact.role :Text — an authority declaration as free text/flag; use a Capability reference
E11 vcard.capnp:507 struct VCardOrganization.role :Text — an authority declaration as free text/flag; use a Capability reference
```

(four are a `role` that is domain vocabulary — an organisation's job title, a vCard
role — and two are `sandbox.capnp`'s per-method capability tokens, which are a **host
wave** item: the sandbox admin surface takes a `Capability` per call instead of gating
once at acquisition.)

## Validator: before / after

Counts are computed by `scripts/validate.py` over the tree it just parsed.

| Rule | Before this wave | After this wave | Delta |
|---|---|---|---|
| E1 enums in `ai.capnp` | 0 | 0 | — |
| E2 bulk lists in `ai.capnp` | 0 | 0 | — |
| E4 interfaces unreachable | 0 | 0 | — |
| E6 unions without unknown/custom | 0 | 0 | — |
| E7 structs without an extension point | 716 | **711** | −5 (the five deleted consent structs: `RecordConsentRequest`, `ConsentDecision`, `MicAccessRequest`, `MicAccessDecision`, `ContactConsent`) |
| E8 enum `@0` not a neutral sentinel | 267 | **264** | −3 (three enums deleted, each of which was a finding: `BleTransport`, `PrintTransport`, `RecordableDataType`) |
| E9 platform/vendor nouns | 0 | 0 | — |
| E10 bulk payloads | 59 | 59 | — |
| E11 authority-by-text | 6 | 6 | — (refinement only) |
| E12 duplicate type names | 1 | 1 | — |
| E13 ordinal sequencing | 0 | 0 | — |
| E14 reachability | 0 | 0 | — |
| E15 promise surfaces / baked locations | 0 | 0 | — (scope renamed with the family) |
| **E16 required transport** | — (new) | **0** | — |
| **E17 promise-surface completeness** | — (new) | **0** | — |
| **E18 second authority path (contract)** | — (new) | **0** | — |
| **total reported** | **1 049** | **1 041** | −8 |

The E7 delta is −5 because the H2 fold **deleted five structs** — `RecordConsentRequest`,
`ConsentDecision`, `MicAccessRequest`, `MicAccessDecision`, `ContactConsent` — and each
was a finding of "no open extension point" (each was a closed, complete record: a
consent was a finished sentence). No finding was **suppressed**: no exemption was added
for a deleted or renamed shape, and the ten `Enrollment*` → `Approval*` structs keep
their extension points (they were never reported).

**One self-inflicted finding was fixed rather than carried.** The H2 fold replaced
`RecoverySession.adminApprovalRequired @6 :Bool` with `approval @6 :C.Approval`. A
struct whose fields are all scalars, ids and enums is "complete by construction" and E7
exempts it; `RecoverySession` now holds an interface reference, so it is a *describing*
struct and E7 began to report it. The fix is the tree's dominant extension idiom —
`metadata @7 :T.StringMap` (519 uses tree-wide, against 86 `custom :Data`) — **appended
at `@7`**, so no ordinal moved.

`python3 scripts/validate.py` exits **0**.

## Negative tests — the rules were tried and failed on purpose

Every new rule was tested against a **deliberate violation in a COPY of the tree**
(`/tmp/neg-H2`, never the real tree). The copy was made from the finished tree, one
violation was injected, the validator was run, and the copy was restored.

### E16 — closed transport enumeration

Injected into the copy: `BluetoothDevice.transport @11` re-typed `:BleTransport`, with
`enum BleTransport { auto @0; le @1; bredr @2; dual @3; custom @4; }` restored.

```
E16 hits (all schemas)        : 1
  E16 bluetooth.capnp:80 struct BluetoothDevice.transport :BleTransport — a transport/scheme position may not be typed with the closed enumeration `BleTransport`; use an open token (`Text`) so a transport the contract has never heard of stays expressible
```

### E17 — unreachable promise surface, and a promise request that demands an address

Injected into the copy: `System.discovery @8` deleted (so `Discovery` is returned by no
method again), and `ObserveRequest.endpoint @9 :ServiceEndpoint` added.

```
E17 hits (all schemas)        : 2
  E17 discovery.capnp interface Discovery is returned by no method — a promise surface must be reached THROUGH the contract, never injected as a root
  E17 discovery.capnp struct ObserveRequest.endpoint :ServiceEndpoint — a promise surface may not require prior knowledge of an address; the address is DISCOVERED data
```

### E18 — peer classification, role string, path-derived trust, privilege flags

Injected into the copy: five fields on `BleConnectionParams` —
`peerUid @10 :Text`, `roleName @11 :Text`, `trustPath @12 :Text`, `capNetAdmin @13 :Bool`,
`CAP_NET_ADMIN @14 :Bool`.

```
E18 hits (all schemas)        : 5
  E18 bluetooth.capnp:120 struct BleConnectionParams.CAP_NET_ADMIN :Bool — a privilege flag — POSIX capability flags are not the protocol's authority vocabulary
  E18 bluetooth.capnp:120 struct BleConnectionParams.capNetAdmin :Bool — a privilege flag — POSIX capability flags are not the protocol's authority vocabulary
  E18 bluetooth.capnp:120 struct BleConnectionParams.peerUid :Text — a POSIX-style peer classification — authority is decided by what the caller HOLDS, never by who the caller IS
  E18 bluetooth.capnp:120 struct BleConnectionParams.roleName :Text — a role string — a role is a permission model in disguise; authority is a Capability reference
  E18 bluetooth.capnp:120 struct BleConnectionParams.trustPath :Text — path-derived trust — a path is a place, not a grant
```

The vCard exemption was checked at the same time: `vcard.capnp`'s `VCardContact.uid` is
**not** reported (E18 = 0 on the real tree), while the copy's `peerUid` is.

## Residuals

1. **The implementation half of E18 is the host wave's job.** `smart-lib-ng/src/serve/mod.rs`
   still hand-rolls the POSIX root check (`uid == 0 || CAP_NET_ADMIN`) outside the
   contract. The contract cannot see another repository's source, so this rule cannot
   measure it; it is **named, not claimed**. *Host wave.*

2. **E16 measures transport/scheme positions, not every closed vocabulary.** A closed
   enum that is *not* a transport — `location.capnp`'s `PrivacyLevel` (`coarse`/`fine`/
   `exact`/`none`/`custom`) — is still closed, and a 2046 precision level still has no
   spelling. E16 does not report it, by design (a privacy precision is not a transport),
   and the general "closed vocabulary" problem is **not** solved by this wave. *Open
   item.*

3. **E17's reachability test is a type-name test.** It proves that each promise interface
   is *returned* by some method; it does not prove that a particular **host** implements
   that method, nor that the returned reference is the one the client wants. An
   implementation that returns a null `Discovery` satisfies the rule and satisfies
   nothing. *Conformance-suite work.*

4. **The three accessors are ungated, which is a promise and a risk.** Ungated is
   correct for the bootstrap (a client with nothing must be able to start) and it means
   an implementation must not treat `System.discovery` as a privileged surface. The
   `issue @0` precondition inside `CapabilityService` remains a conformance obligation,
   not an enforced gate — the H7 residual, unchanged. *Founder call, unchanged.*

5. **The privilege-stem denylist is today's list.** A 2046 privilege spelling
   (`CAP_SYS_TIME`-shaped, or a vendor privilege) is not in the validator's denylist. The
   denylist is a backstop, not the primary defence: the primary defence is that the
   contract has no privilege-flag position at all, and E18's *name-shape* checks (`CAP_`
   anywhere) catch the general spelling.

6. **E18 does not report `AuditEntry.actor :Text`.** It must not: the audit entry is the
   tree's canonical *record* of a decision, and its actor field is audit grammar, not an
   authority input. The H2 residual about there being no honest actor value for an
   anonymous requester is therefore unchanged and unmeasured.

## Files changed by this wave

* `scripts/validate.py` — E16, E17, E18 implemented; E15's scope renamed with the
  `Approval*` family; E11's accessor exemption made global; the docstring's Rules and
  Severity blocks updated.
* `schema/bluetooth.capnp`, `schema/print.capnp` — the E16 fixes (two enums deleted, three
  positions opened).
* `schema/system.capnp` — the E17 fixes (three accessors + three imports).
* `audit-revamp/f-holes-closure/H2-approval.md`, `E16-E18-hardening.md`, `report.md` — the
  receipts.
