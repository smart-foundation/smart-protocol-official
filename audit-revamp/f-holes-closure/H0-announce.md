# H0 — the promise: announce / observe (`discovery.capnp`)

**Batch:** F (holes closure) · **Date:** 2026-10-28 · **Tree:** `smart-protocol-official/`
**File touched:** `schema/discovery.capnp` (additive only) · **Rule added:** `E15` in `scripts/validate.py`

## The question

> *Implement the schema, and the protocol makes sure anyone who wants access can find and
> talk to you, without knowing you.*

Until this wave the contract could not answer that question, and the gap was not a missing
method — it was a missing **surface**. `discovery.capnp` defined the registry
(`register`/`deregister`/`update`, gated at `discovery.capnp:296-300` before this wave) and
said the root is "handed to the caller by the host" (`discovery.capnp:247-250` before this
wave). But there was **no contract-defined way for a peer to LEARN OF a provider in the first
place**. So implementations invented paths (`/tmp/smart-service.sock`,
`$XDG_RUNTIME_DIR/...`) and clients baked them in — precisely the assumption the founder
identified.

The question this receipt answers is therefore narrower than "add discovery":

> **What is the smallest contract-defined shape that lets a peer that knows only the schema
> OBSERVE a provider and REACH one — without the contract naming a transport, a path, a
> socket, or any mechanism at all?**

## The five questions

| # | Question | Answer | Why |
|---|---|---|---|
| 1 | Can two completely different implementations satisfy this contract? | **Yes** | A shared-memory pointer-ref with a doorbell, capnp-over-unix/tcp, a platform bus where the platform forces integration, mDNS/LAN for field devices and a runtime file for embedded targets all satisfy it, because the contract fixes only the *shape* of an announcement and of an observation. The mechanism is the implementation's choice; cross-compatible peers lose speed, never capability. |
| 2 | Does a consumer need this to interoperate with a provider? | **Yes** | Without it the consumer has to know the provider's location out of band — which is the exact baking-in this wave removes. The consumer needs the announcement to find the provider and the attestation to decide whether to trust it. |
| 3 | Is this describing data that crosses a trust boundary? | **Yes** | The announcement carries the provider's attestation and the addresses at which authority-bearing services are reachable. That crosses a trust boundary, so it belongs in the contract. |
| 4 | Will this still make sense in ten years, on different hardware? | **Yes** | The scheme is an open token (`EndpointAddress.scheme :Text`), the address is a union of shapes the contract does not enumerate, and every filter is an open token. A 2046 transport needs no schema edit and no ordinal. |
| 5 | Would swapping the underlying implementation break the contract? | **No** | Swapping the announce mechanism (memory → bus → LAN) changes only *how* the announcement travels. The descriptor, the endpoint shape, the attestation and the bounded-pull subscription are identical on every mechanism. This is the Swap Test, and it passes. |

## What changed and why

Everything below is **additive**. No ordinal was renumbered, reordered or deleted; no type was
removed; no existing name was reused.

### 1. `Discovery.observe @13` — the observe side (ungated)

`schema/discovery.capnp:361`

```
observe @13 (request :ObserveRequest) -> (subscription :ProviderSubscription);
```

Ungated, on purpose: a peer must be able to **learn before it can act**, because discovery
that deadlocks on authority is discovery that never runs (the `ai.capnp` rule). Observation
is learning, not acting.

This is **not** the same stream as `Discovery.subscribe @3`. `subscribe` watches *this host's
registry*; `observe` watches *the providers that published themselves*. Two questions, two
streams, two names — and the file header says so, because an implementer who confuses them
would build the wrong thing.

### 2. `Discovery.announcer @14` — the announce side (gated)

`schema/discovery.capnp:366`

```
announcer @14 (authority :Capability) -> (announcer :ProviderAnnouncer);
```

Holding the returned reference **is** the authority to publish; no method behind it takes a
token. This is the `ai.capnp` root-accessor precedent, so E11 is satisfied by shape.

The gate is not decoration. The pre-revamp file let any caller register any service name,
which on a single device is a hijack vector; an **ungated** `announce` would be the same
hijack vector on the observation side, where it would be worse — a forged announcement is a
peer redirecting traffic to an attacker's address.

### 3. `ProviderSubscription` — a bounded pull subscription

`schema/discovery.capnp:505`

```
interface ProviderSubscription {
    pull @0 (maxEvents :UInt32) -> (events :List(ProviderEvent));
    cancel @1 () -> T.VoidResult;
}
```

The tree's one subscription model, stated once in `types.capnp`: a **reference**, a **bounded**
pull, and a **cancel**. No raw subscription id, no offset arithmetic into a live stream, and
no producer that can outrun its consumer. It mirrors `DiscoverySubscription` exactly.

### 4. `ProviderAnnouncement` — the announcement shape

`schema/discovery.capnp:459`

```
struct ProviderAnnouncement {
    descriptor @0 :ServiceDescriptor;
    addresses @1 :List(E.EndpointAddress);
    publishedAt @2 :T.Timestamp;
    metadata @3 :T.StringMap;
}
```

Reuses the shapes the tree already has, as the plan required:

* **`ServiceDescriptor`** — the canonical identity/state/version record, including
  `requiredCapabilityIds` (what a consumer needs before it may use the service) and
  `metadata :T.StringMap` (the extension point).
* **`ServiceAttestation`** — reached through `descriptor.attestation`, so **the announcement
  carries the attestation**. It is deliberately *not* repeated at the top level: one
  attestation, one home. This is the H7 pairing — the peer sees the attestation, verifies it,
  and only then enrolls.
* **`EndpointAddress`** — the canonical transport-agnostic address contract, imported from
  `endpoint.capnp`. `scheme` is an **open token**; the address is a union of shapes the
  contract does not enumerate; `security`, `limits` and `pool` ride along.

### 5. `ObserveRequest`, `ProviderEvent`, `ProviderWithdrawal`, `ProviderAnnouncer`

`schema/discovery.capnp:439`, `:491`, `:478`, `:516`

The filter, the event union (terminated by `unknown @3 :T.UnknownEvent`, per E6), the
withdrawal record, and the provider side of the promise (`announce`/`withdraw`, no token).

## What was deliberately NOT added

| Not added | Why |
|---|---|
| **Any default path, socket name, bus name or host** | The whole point. A peer learns where a provider is from the provider's own announcement, never from an assumption baked into a client. E15 now enforces this mechanically. |
| **Any named transport** | No "the transport is capnp over unix". `scheme` stays an open token; a 2046 transport needs no ordinal and no edit. |
| **A mechanism enumeration** | No `enum Mechanism { sharedMemory, unixSocket, dbus, mdns }`. The moment the contract enumerates mechanisms it has frozen 2026's list into an eternal contract — the exact R1 mistake the crypto schema paid for. |
| **A second authority path** | `announce` is behind a gated accessor; observation is ungated because learning needs no authority. No `announce(authority :Capability)` per-method token, no authority-by-string, no role model. E11 stays at 6 (all pre-existing, none in this file). |
| **A new attestation shape** | H4 (one attestation grammar) is a separate hole. The announcement reuses the canonical `ServiceAttestation` instead of minting a parallel one. |
| **A provider-identity string** | The announcement carries the canonical `ServiceDescriptor` and nothing else. A new identity grammar would be a second way to name a peer. |
| **A reworked registry** | `DiscoveryRegistry` and `DiscoverySubscription` are untouched. The registry is this host's record of services; the announcement is a provider's self-publication. Different questions, different surfaces, both kept. |
| **An `observe` filter that pre-decides the mechanism** | `ObserveRequest` filters on category, name, state, attestation presence and tags — all provider facts, none of them transport facts. |

## Mistakes found and fixed

1. **A first draft declared the announcement's endpoint as a single `EndpointAddress` beside
   `ServiceDescriptor.endpoints`** — two address shapes in one announcement, which is a fork:
   a consumer would have to know which list to connect through. **Fixed** by making the
   announcement carry a *list* of resolved `EndpointAddress` values and by stating in the
   header that `ServiceDescriptor.endpoints` is the registry's summary view while the
   announcement's `addresses` are the resolved, connectable form. The residual cost of the
   tree having two address shapes is recorded below rather than hidden.

2. **A first draft of the event union had both `announced` and `changed` arms carrying the
   same type** — two arms for one event, which forces every consumer to handle a
   re-publication twice. **Fixed** by folding republication into `announced`; the
   announcement's own `publishedAt` says when it was published.

3. **A first draft put the attestation at the top level of the announcement as well as inside
   the descriptor.** **Fixed**: the attestation lives in `descriptor.attestation` only. One
   attestation, one home.

4. **Name collisions were checked against the tree before naming, not after.** The tree
   already declares `AnnouncementEvent` (`accessibility.capnp:461`),
   `AdvertisementRecord` (`bluetooth.capnp:139`), `AdvertisedCapabilitiesChanged`
   (`runtime_search.capnp:357`) and `ProvidersSubscription` (`system_search.capnp:137`). The
   `Provider*` prefix and `ObserveRequest` were chosen to avoid all four; E12 stayed at 1
   (the pre-existing `ProxyConfig` pair, untouched by this wave).

## Validator evidence

`E15` was added to `scripts/validate.py` because this surface yields a mechanically
checkable invariant. It is REPORT tree-wide, in the same discipline as E9–E14, and it is
scoped to the promise surface by `(file, type)` — the same discipline as `R2_ESCAPE_HATCH`,
so no second schema can inherit the rule or its silence.

Six checks, all proved to fire (see the negative test in `report.md` §4):

| # | Check |
|---|---|
| 0 | every promise-surface declaration must **exist** — a rename or deletion reports, so the scope cannot go stale silently |
| 1 | no promise-surface field or parameter may be **named** like a baked location (`socketPath`, `defaultEndpoint`, `runtimeDir`, …) |
| 2 | a transport/scheme position must be an **open token** (`Text`), never a closed enum |
| 3 | every promise-surface interface must be **returned by a method** — never a host-injected root (strictly stronger than E14, whose root heuristic would exempt a file's first interface) |
| 4 | a promise-surface stream must be a **bounded pull with a cancel** |
| 5 | no promise-surface file may declare a `const` whose value is a **path, socket name or fixed transport scheme** |

On the tree this wave leaves behind:

```
E15 hits (all schemas)        : 0
```

Full before/after counts are in `report.md` §3. Every other rule is unchanged: E6 0, E7 716,
E8 267, E9 0, E10 59, E11 6, E12 1, E13 0, E14 0, **1 049 reported**, exit **0**. The new
surface added **zero** findings of any kind.

`capnp compile -o- schema/*.capnp` exits **0** with **0 bytes** on stderr.

## Residual risk

1. **The tree has two address shapes and this wave did not remove one.**
   `ServiceDescriptor.endpoints :List(ServiceEndpoint)` (transport token + address text) and
   `ProviderAnnouncement.addresses :List(EndpointAddress)` (scheme + typed address +
   security + limits + pool) both exist and a provider may publish both. They are
   reconcilable — the announcement's addresses are the resolved form of the descriptor's
   summary entries — but nothing in the contract *forces* that correspondence. A consumer
   that reads only the descriptor's summary has a transport token and an address string; one
   that reads the announcement's addresses has the full address contract. **Deliberately not
   fixed here**: collapsing the two is a wire change to `ServiceDescriptor`, which other
   schemas import, and it is not what this wave was chartered to do.

2. **The bootstrap of the `Discovery` root itself is still the host's job.** This wave makes
   "learn of a provider" contract-defined; it does not make "obtain the first `Discovery`
   reference" contract-defined. The root remains host-injected (`discovery.capnp`'s own
   statement), and the platform-specific bootstrap remains an implementation concern — the
   `DiscoveryBootstrap` trait the plan describes. A peer on a platform where the host does
   not inject the root still needs an out-of-band step. Closing *that* is E17
   ("promise surfaces complete"), a later wave.

3. **`ServiceDescriptor.id` is a `T.ServiceId`, whose namespace is the provider's.** Two
   providers on different peers may publish the same id, so an observer cannot treat the id
   as a globally unique provider key. The announcement is identified by the stream it
   arrived on plus its `addresses`, not by its id. A future wave that wants a globally
   unique provider identity needs a new typed id — not a string, and not this wave's job.

4. **The announce gate is only as good as the capability the provider holds.** A provider
   that can obtain an announce capability by asking is a provider that can impersonate
   another. The contract says *holding the reference is the authority*; who may obtain that
   reference is the host's policy, and the contract has no uid/gid/`CAP_*` vocabulary to
   express it (deliberately — E11). E18 ("no second authority path", the implementation-side
   rule) is the wave that measures this side.

5. **No implementation exists yet.** This is a contract surface. Nothing in the tree
   implements `announce`/`observe`; the conformance suite that would prove the promise over
   two different mechanisms is Phase 2's work. Until then the promise is *specified*, not
   *demonstrated*, and this receipt does not claim otherwise.
