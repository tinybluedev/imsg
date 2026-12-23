# What a live pilot would need

This note is taken from the repository code and docs. No Apple account was
used. No Apple server was contacted. No system protection was changed.

License: MITNC-1.0. The copyright notice, permission notice, and Section 2
(NO CLAUDE EXCLUSION) from `LICENSE` apply to this file. See `LICENSE` and
`NOTICE`.

## System protections

**A macOS Secure Enclave signing path needs operating-system protections
turned off.** Stock macOS with SIP and AMFI enabled rejects the helper:
`mobileactivationd` returns `Code=-25`, and AMFI blocks third-party binaries
that carry `com.apple.private.*` entitlements.

`docs/13-setup-and-baa-helper-guide.md` and `scripts/baa-signer/README.md`
say the Mac path requires, from Recovery:

- `csrutil disable` (SIP off)
- `nvram boot-args="amfi_get_out_of_my_way=1"` (AMFI off)
- reboot

Those docs also say not to leave SIP/AMFI off on an everyday Mac. A spare
jailbroken iPhone or iPad is documented as the path that leaves Mac SIP/AMFI
on; that path still weakens the phone by jailbreaking it and signing with
`ldid`. This fork does not add any code to bypass hardware attestation.

## Spare Apple account

Docs say to use a **spare Apple ID**, never a primary personal account
(`docs/13-setup-and-baa-helper-guide.md`, Practical Tips). A new Apple ID
should first be activated in Messages on real Apple hardware. Calling
`id-register` before that native activation often yields IDS `6009`.

Email handles need an Apple ID plus a BAA signer. Phone-number handles add
silent-SMS registration (chapter 14). A live pilot should use an email handle
on the spare account unless phone registration is separately approved.

## Apple hardware step

IDS registration needs a Secure Enclave BAA signature from genuine Apple
hardware (`docs/06-ids-registration-and-baa.md`). The helper is
`scripts/baa-signer/`. The SEP private key stays on the device. `imsg
register` sends the resulting BAA headers to Apple.

Documented hardware options:

1. Spare jailbroken iPhone/iPad, SIP on every Mac.
2. Dedicated lab Mac with SIP/AMFI off only on that machine.
3. Temporary SIP/AMFI toggle on an existing Mac, then turn protections back
   on. Renewal is then manual.

A stock Mac with SIP and AMFI always on cannot run the helper.

## Renewal

`ids_cert.der` is documented as about **90 days**. Code renews at the earlier
of certificate expiry minus 7 days and `registered_at + next_hbi`
(`src/ids.rs` 1680–1718). Docs also cite Apple's limit of about **10
registrations per hardware serial**. Re-register only when the cert is near
expiry.

After a valid `ids_cert.der` exists, docs say daily send/receive can run
without the Apple device in the messaging loop. The hardware step returns at
renewal.

## Account-block risk

Docs list IDS `6005` (registration expired or account-level block) and `6009`
(`IrreparableServerRejection`). Recovery is to stop retrying and request
reinstatement. Datacenter IPs, repeated `id-register`, reused push
certificates from blocked accounts, and unactivated new Apple IDs are called
out as risk factors. A block can affect iMessage activation on genuine Apple
devices signed into the same account.

## What would be stored where

On the `imsg` host, under `IMSG_STATE_DIR` or the default state directory,
mode `0600` files:

- `config.json` — handle, Apple ID email, BAA helper location
- `device.json`, `direct-state.json`
- `client.json` — login and CloudKit session tokens
- `ids_auth.json`, `ids_cert.der`, `ids_key.der`
- `push_identity.json` — APNs identity
- `ngm_identity.json` — message encryption keys
- `store.json` — handles, message text, receipts, ratchet state

Optional: `pcs_messages3.bin`, `pcs_photos.bin`.

Environment, if used: Apple ID password, BAA token, FairPlay key material.

On the signer device: the Secure Enclave key stays there. The helper binary
and, for HTTP mode, a bearer token would live on that device.

Adapter journal, if the adapter is later enabled: event ids and states only,
under `IMSG_ADAPTER_STATE_DIR`, file mode `0600`. A `journal.lock` file
serializes adapter instances and processes that share that directory.
The adapter would call `imsg send --stdin` and `imsg listen --json-events`.
It would not pass `--retry-5032`, because that retry can resubmit to devices
that already accepted.

## Approvals a live pilot would need

A live pilot is out of scope for this change. It would still need explicit
approval for all of the following:

1. Create or assign a spare Apple ID, and activate it on real Apple hardware
   before any `imsg` registration.
2. Choose the hardware signer: jailbroken spare iPhone/iPad, or a Mac on
   which SIP and AMFI will be turned off.
3. If a Mac is used, approve turning SIP and AMFI off on that machine, and
   approve turning them back on afterward if the temporary-toggle option is
   chosen.
4. Approve Apple ID sign-in, 2FA, push enrollment, and IDS registration
   against Apple servers.
5. Accept the risk that Apple may block the spare account (`6005` / `6009`).
6. Approve storage of session tokens, device keys, and message state on the
   pilot host, with `0600`/`0700` permissions and no copy of that state into
   this public repository.
7. Approve the allowlisted test handles and a time-boxed send/receive window.
8. Approve renewal about every 90 days, including another hardware BAA step.
9. Keep the adapter off until those approvals exist. This repository change
   does not enable it.
10. If a later live send uses `--retry-5032`, approve that retry only after
    confirming recipient devices drop a repeated message GUID. Current code
    can resubmit to devices that already returned `s=0`.
