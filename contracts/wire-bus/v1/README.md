# Wire Bus v1 appointment bridge

This contract covers the Windows appointment flow between Aurelia and Consilium
over authenticated local IPC. The adapter negotiates version 1 before exchanging
messages. The transport supplies authenticated service identity. Check the sender
and recipient in the envelope against those peer identities before dispatch.

## Messages

| Kind | Direction | Payload |
| --- | --- | --- |
| `context.share.request` | Consilium to Aurelia | `hud.window.entities`, `READ_WINDOW`, and a human-readable purpose |
| `context.share.decision` | Aurelia to Consilium | Approval with the granted topic, scope and snapshot reference, or denial |
| `context.share.data` | Aurelia to Consilium | Granted scope, snapshot reference, and extracted appointments |
| `agent.result` | Consilium to Aurelia | Snapshot reference, summary, and Calendar, Map or Contact display cards |
| `wire.error` | Either direction | Machine-readable terminal error code |

[message.schema.json](message.schema.json) defines the JSON shape. All messages
carry a unique `message_id` and the originating `request_id`. Retries of the
same message reuse both IDs and the original payload. Receivers deduplicate by
authenticated peer and message ID and retain the terminal outcome by request
ID until its deadline. Reusing an ID with altered content is a protocol error.

## Approval and snapshot lifetime

Aurelia captures the selected target reference when it presents the request to
the human. After explicit approval, it binds the grant to the authenticated
Consilium peer, request ID, topic, scope, context ID, revision and deadline.
Aurelia checks that the snapshot is still current before sharing data and again
before rendering a returned result. A stale snapshot ends the exchange with
`stale_context`. A fresh request and approval are required for a new snapshot.

Only the extracted appointment fields in the schema can be shared through this
scope. Treat all text fields as untrusted data and render them as plain text.
Result cards are display data. OS actions use their own capability and approval.

The request sets the deadline in Unix milliseconds, at most 120 seconds from
its send time. Every reply carries that same deadline. Receivers enforce it
against their own clock and discard expired messages. Timeout and cancellation
are terminal and revoke the grant. A denial ends the request without sharing
context. Pending or rejected requests yield no result cards.

## Offline behavior

If Aurelia receives a request while the required provider is unavailable, it
returns `wire.error` with `offline`. If the transport is already unavailable,
the caller reports `offline` locally and emits no wire message. Disconnecting
while a request is pending invalidates its grant. A new connected request
requires fresh approval. The HUD remains usable in standalone mode.

## Contract tests

Run `npm ci` and `npm test` from this directory. The fixtures are examples for
both adapters. The tests validate the JSON shapes and the correlation, ordering
and snapshot invariants in those examples. Live authentication, permission and
reconnect checks belong in the bridge integration tests.
