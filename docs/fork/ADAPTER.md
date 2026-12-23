# Optional imsg transport adapter

This adapter is a Python 3.11 standard-library package in
`adapters/imsg_broker/`. It is off by default. Upstream Rust sources are
unchanged.

License: MITNC-1.0. The copyright notice, permission notice, and Section 2
(NO CLAUDE EXCLUSION) from `LICENSE` apply to this file and to the adapter
sources. See `LICENSE` and `NOTICE`, including the copies in
`adapters/imsg_broker/`.

## Turn on and off

The adapter starts no `imsg` process, opens no connection, and reads no
account state unless `IMSG_ADAPTER_ENABLED` is exactly `1`, `true`, or `yes`
(case-insensitive, surrounding space ignored). Unset, `0`, `false`, empty, and
any other value leave it off. A malformed value is treated as off.

Required when on:

| Variable | Meaning |
| --- | --- |
| `IMSG_ADAPTER_ENABLED` | Feature flag. Must be an explicit on value. |
| `IMSG_ADAPTER_ALLOWLIST` | Comma-separated handles. Empty means nothing is allowed. |
| `IMSG_ADAPTER_STATE_DIR` | Adapter journal directory. Created `0700`. |
| `IMSG_STATE_DIR` | Existing imsg state directory. Identity files must already exist. |
| `IMSG_BIN` | Path to `imsg` or a fake used in tests. Default `imsg`. |
| `IMSG_ADAPTER_TIMEOUT_SECS` | Child timeout. Default 30. |
| `IMSG_ADAPTER_LISTEN_SECS` | `imsg listen --duration` value. Default 2. |

Turn off: unset `IMSG_ADAPTER_ENABLED` or set it to `0`.

The adapter never syncs history, never reads contacts, never handles
attachments, and never opens a listening port.

## Broker interface

Python 3.11:

```python
from imsg_broker import open_adapter

adapter = open_adapter()
result = adapter.send("evt-1", "mailto:peer@example.com", "hello")
events = adapter.poll()
status = adapter.status("evt-1")
metrics = adapter.metrics()
```

`send(event_id, handle, text)`:

- Rejects handles that are not on the allowlist.
- Records `accepted`, then `in_flight`, then `sent` after `imsg send` prints
  `sent guid=...`.
- A repeated `event_id` never sends twice, including after restart.
- If a crash leaves `accepted` or `in_flight`, restart marks the event
  `unknown` and a later send with that id raises `SendUnknown`. The adapter
  does not resend automatically.

`poll()` runs `imsg listen` with a timeout and returns each new allowlisted
incoming message once. Non-allowlisted incoming messages are dropped. The
journal stores the incoming id and a drop marker only. Handle and content are
not written.

`status(event_id)` returns one of `accepted`, `sent`, `delivered`, `wake`, or
`unknown`. Delivery receipts move `sent` to `delivered`. Delivery is not a
wake receipt. Only an allowlisted reply whose text contains
`[[imsg-event:<event_id>]]` moves the send to `wake`.

CLI (text on stdin, not argv):

```bash
printf '%s' 'hello' | python3.11 -m imsg_broker send \
  --event-id evt-1 --handle mailto:peer@example.com
python3.11 -m imsg_broker poll
python3.11 -m imsg_broker status --event-id evt-1
```

Set `PYTHONPATH=adapters/imsg_broker`. CLI poll output omits text and handles.

If identity files `ids_cert.der`, `ids_key.der`, `ngm_identity.json`, and
`push_identity.json` are missing, the adapter raises
`NoRegisteredIdentity` with the message `no registered identity`.

Logs, metrics, errors, and the journal do not store message text, handles, or
chat history. Incoming event objects returned to the broker still hold text
and sender in memory so the broker can act on them.

## Finding: imsg send text is argv-only

`imsg send` accepts message text only as command-line arguments
(`src/bin/imsg.rs` 3270–3355). There is no stdin or file option. The adapter
CLI keeps text off its own argv by reading stdin, then has to pass that text
to `imsg send` as argv. Local process listings can still see it.

## Tests

```bash
cd adapters/imsg_broker
python3.11 -m unittest discover -s tests -v
```

Last run: **19 passed, 0 failed, 0 ignored**. Tests use
`tests/fake_imsg.py`. One test is labeled **SIMULATED** and is not a live
iMessage round trip.

## What is not proven

- No live Apple account, registration, attestation, or Apple server contact.
- No real `imsg send` or `imsg listen` against Apple.
- Delivery and wake behavior are proven only against the fake executable.
- The adapter does not hide `imsg send` argv from the local process list.
- `imsg listen` still prints handles and text to the child stdout; the adapter
  parses that stream and does not write those values to its journal or logs.
- Crash recovery is tested with injected hooks, not a real `kill -9` during a
  live send.
- Allowlist matching is exact after mailto/tel normalization. It is not a
  contacts or group policy engine.
