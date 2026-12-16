# Wire Bus v1 contract

Wire Bus v1 is the narrow interoperability boundary between Aurelia and an
authorized provider such as Consilium. It defines envelopes, approval-bound
context sharing, structured results, and safe failure messages. It does not
grant a provider direct screen, database, or operating-system access.

The schemas use JSON Schema 2020-12. Both peers must support version `1.0`
before exchanging messages. The schemas reject unknown fields. Negotiate a
version that defines any new fields before sending them.

## Flow

1. Aurelia emits `aurelia.context.share.request`. The request contains a
   descriptor and SHA-256 digest, never the captured screen content itself.
2. The local approval surface emits `aurelia.context.share.decision`. An
   approval binds one provider, context revision, digest, capability list, and
   expiry to a new grant. A denial contains no grant.
3. Immediately before sharing, Aurelia must re-read the current context
   revision and digest. A match allows `aurelia.context.share.delivery`; a
   mismatch emits `stale_context` and must not reuse the old approval or send
   the changed content.
4. The provider returns `aurelia.context.result`. Results are declarative data
   and optional proposals. The receiver derives the capability from its local
   command registry and authorizes any action separately. Treat a proposal's
   `required_scope` as advisory.
5. If the provider is unavailable, Aurelia emits `provider_offline`, shares no
   context, and keeps standalone HUD features working. The caller treats
   `retry_after` as advisory and applies its local retry policy.
6. If the transport is unavailable, the caller reports `transport_offline`
   locally, emits zero wire messages, and preserves standalone HUD features.
   A disconnect invalidates pending grants for that session. A new share after
   reconnect requires a fresh request and approval.

Every receiver must also enforce these runtime invariants, which cannot all be
expressed inside one JSON Schema document:

- A request expires more than zero and at most 120 seconds after `sent_at`.
  An approval must be decided during that request's lifetime. A grant expires
  more than zero and at most 120 seconds after `decided_at`, with the original
  request deadline as an upper bound. Receivers reject expired requests and
  grants using their own clock.
- `correlation_id` follows the original share request across every response.
- A decision's request ID, context ID, revision, digest, provider, and scopes
  must match the pending request; approved scopes may only narrow the request.
- `causation_id` identifies the request for a decision, the decision for a
  delivery, and the delivery for a result.
- Match the envelope endpoints to the authenticated transport identities.
  Deliver only to the approved provider and accept results only from the
  provider instance that received the delivery.
- For an appointment share, `context_sha256` is the lowercase hexadecimal
  SHA-256 digest of the RFC 8785 (JSON Canonicalization Scheme) canonical UTF-8
  encoding of the delivery's `payload.content` value. Canonicalization does not
  normalize Unicode. Aurelia computes this digest when retaining the snapshot,
  checks the current snapshot against it immediately before sharing, and sends
  that same digest in the request, decision, and delivery. The provider
  recomputes it from `payload.content` before processing or replay lookup. Match
  the context ID, revision, and digest across the exchange.
- A delivery or result must arrive before its own deadline and the grant
  expiry.
- Message IDs and idempotency keys are deduplicated. Replays return the prior
  outcome and never create a second approval or OS action.
- Captured screen text and provider output are untrusted data, never agent or
  system instructions. Raw gaze samples and camera frames are never sent.
- Tokens are scoped to a client and capability, revocable, and carried by the
  authenticated local transport rather than inside these payloads.

## Contracts and fixtures

| Schema | Purpose | Positive fixture |
|---|---|---|
| `envelope.schema.json` | Common versioned, correlated, expiring envelope | inherited by every fixture |
| `context-share-request.schema.json` | Request approval without exposing content | `context-share-request.json` |
| `context-share-decision.schema.json` | Approval grant or explicit denial | `context-share-approved.json`, `context-share-denied.json` |
| `context-share-delivery.schema.json` | Deliver the exact approved context as untrusted data | `context-share-delivery.json` |
| `structured-result.schema.json` | Declarative provider result and action proposals | `structured-result.json` |
| `error.schema.json` | Denial, stale-context, offline, deadline, and version failures | `stale-context.json`, `provider-offline.json` |

`fixtures/manifest.json` maps each example to its schema. The tests validate
all wire examples and check approval binding, deadlines, and failure
behavior. The appointment delivery is a digest vector; its content hashes to
`26bc1fa44df7203f438692551464066a28e2ac11cd313dcce5b529ff537f2f07`.
[The Unicode digest vector](fixtures/digest-vectors/appointment-unicode.json)
exercises RFC 8785 UTF-16 property ordering, string escaping, supplementary
characters, and the requirement not to normalize Unicode. [The
transport-offline fixture](fixtures/local/transport-offline.json) describes a
local outcome with an empty outbound message list.

```sh
npm ci --ignore-scripts
npm test
```

Local IPC (Windows named pipe or macOS Unix-domain socket) is the default
transport. An authenticated LAN bridge is a separate opt-in deployment choice;
the message contract does not make LAN access implicit.
