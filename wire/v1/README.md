# Wire Bus v1 contract

Wire Bus v1 is the narrow interoperability boundary between Aurelia and an
authorized provider such as Consilium. It defines envelopes, approval-bound
context sharing, structured results, and safe failure messages. It does not
grant a provider direct screen, database, or operating-system access.

The schemas use JSON Schema 2020-12. The version is `1.0`; adding optional
fields is compatible, while changing required fields or their meaning requires
a new major contract directory.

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
   and optional proposals. A proposal is not permission to execute it.
5. If the provider is unavailable, Aurelia emits `provider_offline`, shares no
   context, keeps standalone HUD features working, and retries only after the
   advertised bounded delay.

Every receiver must also enforce these runtime invariants, which cannot all be
expressed inside one JSON Schema document:

- `expires_at` and grant `valid_until` must be later than their issue times.
- `correlation_id` follows the original share request across every response.
- A decision's request ID, context ID, revision, digest, provider, and scopes
  must match the pending request; approved scopes may only narrow the request.
- A result must match the approved context revision and digest and arrive
  before both the message deadline and grant expiry.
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
all examples, check the cross-message approval binding, and mutate the examples
to prove that content-before-approval, grant-on-denial, incomplete stale errors,
and unsafe offline fallbacks are rejected.

```sh
npm ci --ignore-scripts
npm test
```

Local IPC (Windows named pipe or macOS Unix-domain socket) is the default
transport. An authenticated LAN bridge is a separate opt-in deployment choice;
the message contract does not make LAN access implicit.
