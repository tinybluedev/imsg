# Fork review: provenance and security

This note covers the personal fork of `ehmo/imsg` pinned at upstream `v0.1.0` =
`2c7ceb08d1b92a948482287bc84cfdd64715e891`. It is factual and offline except for
the provenance comparison and the RustSec advisory database fetch.

License: MITNC-1.0. The copyright notice, permission notice, and Section 2
(NO CLAUDE EXCLUSION) from `LICENSE` apply to this file. See `LICENSE` and
`NOTICE`. Root `LICENSE` SHA-256
`4c82958976f59e4b51c4e12666ae7eff5dde0fc49a91382c66a9b9711a2a353a`. Root
`NOTICE` SHA-256
`d6e7e7b2d373742781ad49f900c4b128b794bc917791c5d0c0c978a0570b17bc`.

## Provenance

| Item | Result |
| --- | --- |
| Upstream commit | `2c7ceb08d1b92a948482287bc84cfdd64715e891` (`let there be light`, author/committer `ehmo`, committer date 2026-12-23) |
| Commit signature | Unsigned. GitHub verification: `verified: false`, reason `unsigned`. |
| Tag | Annotated tag `v0.1.0`, tag object `0e4d87f9490f8aba489c9234ed0aa1a23168c646`, peels to the commit above. |
| Tag signature | Tag message contains a PGP signature. GitHub verification: `verified: false`, reason `unknown_key`. Local `gpg` did not have the signing key, so the signature was not independently verified here. |
| LICENSE duties | MITNC-1.0. Copies or substantial portions must keep the copyright notice, permission notice, and Section 2. Derivative works stay under Section 2. Anthropic and listed affiliates are excluded parties. |
| NOTICE duties | Keep third-party attributions: open-madrid Apache-2.0 portions, MITNC license origin, Apple public root certificates, and crate licenses. |

### Bundled tables and certificates

`NOTICE` says ClearADI/NAC tables and algorithms are ported from
`fenleon/open-madrid`. Comparison used open-madrid `main` at
`613d0ad50f9f25e00f1efe8bdf0fc2182bc576ea` (2026-10-17). Kotlin base64 images
were decoded and hashed.

| File | Bytes | SHA-256 | vs open-madrid |
| --- | ---: | --- | --- |
| `src/nacclean/clearadi_tables.bin` | 137760 | `7248edc7d8b13f7f2896c366800993636186a14671cd4d77357e8ec06f826a4a` | exact match (`ClearAdiTablesData.tablesChunks`) |
| `src/nacclean/clearadi_consts.bin` | 22016 | `30b3327895e87fce78df5ae2b5b5355e01d46d6ba2388f1e62340440dc7968ac` | exact match (`constsChunks`) |
| `src/nacclean/nac_sign_tables0.bin` | 544 | `e80825fca3b8403a78ad713735cc5c8479878c1152134bc0e2d10c5d78e80509` | exact match (`signChunks0`) |
| `src/nacclean/nac_sign_tables1.bin` | 125556 | `9d2d2d347ee4f12ee90825a0abee43387a58f28eb1e9430e8b7e98a449b889cf` | exact match (`signChunks1`) |
| `src/nacclean/nac_init_tables.bin` | 16400 | `542a775cd7b5c87832da8b14590080d1ca184a09013fd1a0cba1ae6fc69982cb` | exact match (`PearTablesData.pearChunks`) |
| `src/nacclean/nac_p_prog.bin` | 7332 | `baad0ebdba4b1163013a20960e37255f6fece6d61db2fec025f8523969e4f29f` | exact match (`NacPTable.PROG`) |
| `src/nacclean/nac_p_consts.bin` | 736 | `a7cb4b5df6dcb5975338a7baecdbbf52c8887bd06c794737af34c7abb1cba00e` | exact match (`NacPTable.CONSTS`) |
| `src/adi_apple_root.pem` (DER) | — | `b0b1730ecbc7ff4505142c49f1295e6eda6bcaed7e2c68c5be91b5a11001f024` | exact match with open-madrid `ids/src/main/resources/imessage/AppleRootCA.cer` |

`src/escrow_certs/{100,101,102,103,300,500,510,600,610}.crt` parse as
self-signed `Escrow Service Root CA` certificates. `NOTICE` says they were
extracted from macOS `dyld_shared_cache`. open-madrid does not ship those
files, so that origin is **unverified**. Matching open-madrid table bytes
shows the fork and open-madrid carry the same blobs. It does not independently
prove those blobs were extracted from a specific Apple binary.

## `build.rs`

`build.rs` reruns when the two protobuf files or `SKIP_PROTOC` change. If
`CARGO_FEATURE_FULL` is set and `SKIP_PROTOC` is unset, `prost-build` compiles
`proto/apple_cloudkit.proto` and `proto/apple_mmcs.proto` into `OUT_DIR`.
Otherwise it returns without generating code. Default features include `full`.

## Dependencies

- `Cargo.lock`: 188 packages. 187 come from
  `registry+https://github.com/rust-lang/crates.io-index`. The only package
  without a source is `imsg` itself. No git or path dependencies.
- `cargo audit` 0.23.0 scanned those 188 packages. Advisory DB commit
  `6c06395c4661f1b5e775137d274fe4a5b7bab578` (2026-12-23), 1689 advisories.
  Result: **0 vulnerabilities**. One warning:
  `RUSTSEC-2025-0134`, `rustls-pemfile` 2.2.0 is unmaintained; no fixed upgrade
  is listed. `cargo deny` was not installed.
- Search of repository `*.rs`, `*.c`, and `*.m` found no `unsafe` blocks.
  Transitive crates may still contain `unsafe`; that was not audited crate by
  crate.
- `Cargo.toml` declares `rust-version = "1.88"`. Locked `aes` 0.9.4 requires
  rustc 1.89, so 1.88 cannot build this lockfile.

## Credential handling

State directory order (`src/bin/imsg.rs` lines 3–4 and 53–67):
`IMSG_STATE_DIR`, then `LIVE_STATE_DIR`, then existing `$HOME/.imsg-state`,
then `$XDG_DATA_HOME/imsg` or `$HOME/.local/share/imsg`.

Files written `0600` (directory `0700` for the store) include:

- `config.json` — default handle, Apple ID email, BAA URL/command
- `device.json` — device identity
- `direct-state.json` — ClearADI state
- `client.json` — GrandSlam and MME sessions
- `ids_auth.json` — IDS registration key and auth cert
- `push_identity.json` — APNs cert, key, token
- `ids_cert.der`, `ids_key.der` — Madrid cert and signing key
- `ngm_identity.json` — NGM/PQ3 keys
- `store.json` — chats, message text, handles, sync tokens, ratchet state
- `pcs_messages3.bin`, `pcs_photos.bin` — optional PCS service keys

Environment variables that hold or point at secrets:

- `APPLE_ID_EMAIL`, `APPLE_ID_PASSWORD`, `IMSG_HANDLE`
- `IMSG_BAA_TOKEN`, `IMSG_BAA_URL`, `IMSG_BAA_CMD`
- `IMSG_ALBERT_FAIRPLAY_KEY_B64`, `IMSG_FAIRPLAY_KEY_PATH`
- `IMSG_ALBERT_FAIRPLAY_CERT_CHAIN_B64`, `IMSG_FAIRPLAY_CERT_CHAIN_PATH`
- `KC_MSG_KEY`, `KC_PHOTOS_KEY` (paths to PCS keys)
- `KC_DEBUG_KEYS` (debug flag; current log lines redact key bytes)
- `IMSG_ANISETTE_CMD` / `ANISETTE_CMD`, `IMSG_ANISETTE_URL` / `ANISETTE_URL`

Leak paths:

- Process environment is visible to the same user via `/proc`.
- `imsg send` still takes message text as argv by default (`src/bin/imsg.rs`
  3313–3404). Opt-in `--stdin` reads the text from standard input instead.
- `imsg twofa <code>` puts the 2FA code on argv (3180–3182).
- `--baa-token` puts the bearer token on argv (3161–3162, 3212–3213).
- `imsg listen` still prints sender handles and message text by default
  (2725–2740). Opt-in `--json-events` writes one escaped JSON object per
  event.
- `imsg doctor` prints DSID (762), default handle (862), and saved BAA command
  or URL (876–879).
- `main` always calls `LocalStore::open` (3151), which reads or creates store
  state even for commands that do not send messages.
- Anisette helper failures include helper stderr (`src/anisette.rs` 372–378).

## Network hosts

Hard-coded or constructed Apple hosts the code can contact:

- `gsa.apple.com` — GrandSlam login and 2FA
- `setup.icloud.com` — MME / CloudKit init
- `gateway.icloud.com`, `pXX-ckdatabasews.icloud.com` — CloudKit
- `init.ess.apple.com`, `profile.ess.apple.com`, `identity.ess.apple.com`,
  `query.ess.apple.com`
- `http://static.ess.apple.com` — NAC cert plist over plaintext HTTP
  (`src/nac.rs` line 30)
- `albert.apple.com` — push activation
- `init.push.apple.com`, `init-p01st.push.apple.com`
- `<1..50>-courier.push.apple.com` ports 5223 and 443
- `init-kt-prod.ess.apple.com` — Key Transparency bag
- `*.icloud-content.com`, `pXX-content.icloud.com`, `*.mzstatic.com`,
  `*.cdn-apple.com`, `*.me.com`, `*.apple-cloudkit.com`
- `pXX-escrowproxy.icloud.com` / `escrowproxy.apple.com`
- `content-storage-download.googleapis.com` is on the MMCS allowlist
  (`src/mmcs.rs` line 43)

Optional operator-controlled hosts:

- `IMSG_ANISETTE_URL` / `ANISETTE_URL` — any URL, no Apple host check
  (`src/anisette.rs` 332–337, 384–388)
- `IMSG_BAA_URL` / `--baa-url` — any base URL, including `http://`
  (`src/ids.rs` 1041–1048)

No telemetry, analytics, or crash-reporting host was found in source or docs.

## Findings

### High

1. **Message text is a CLI argument by default.** `src/bin/imsg.rs` 3313–3404.
   Local process lists can see outbound text unless the caller passes
   `--stdin`. The adapter uses `--stdin`.
2. **Listen prints handles and message text by default.** `src/bin/imsg.rs`
   2725–2740. `--json-events` is opt-in and keeps each event on one escaped
   line. Default human output is unchanged.
3. **2FA codes are CLI arguments.** `src/bin/imsg.rs` 3180–3182.
4. **BAA bearer tokens can be CLI arguments.** `src/bin/imsg.rs` 3161–3162 and
   3212–3213.
5. **Apple ID password can live in `APPLE_ID_PASSWORD`.** `src/bin/imsg.rs`
   646–648 and 677–679.
6. **NAC certificate fetch uses HTTP.** `src/nac.rs` 30. The chain is later
   verified against the embedded Apple root, but the fetch is not TLS.
7. **BAA HTTP signer URL is unrestricted.** `src/ids.rs` 1041–1048. A token
   can be sent to a non-loopback or plaintext URL.
8. **Anisette helper URL is unrestricted.** `src/anisette.rs` 332–337 and
   384–388.

### Medium

9. **`store.json` keeps handles and message text.** `src/store.rs` 1–3 and
   `src/bin/imsg.rs` 14.
10. **Every CLI command opens the local store.** `src/bin/imsg.rs` 3151.
11. **Doctor prints handle, DSID, and BAA helper location.**
    `src/bin/imsg.rs` 762, 862, 876–879.
12. **FairPlay activation key material is read from the environment.**
    `src/apns.rs` 1365–1381.
13. **MMCS allowlist includes a Google host.** `src/mmcs.rs` 43.
14. **`rustls-pemfile` 2.2.0 is unmaintained.** `Cargo.lock`,
    RUSTSEC-2025-0134.
15. **Declared MSRV does not match the lockfile.** `Cargo.toml` line 5 vs
    locked `aes` 0.9.4 requiring rustc 1.89.
16. **Escrow certificate origin is unverified.** `NOTICE` lines 40–42.
17. **Commit is unsigned; tag key is unknown to GitHub.** See Provenance.

### Low

18. **Typing and listen status lines print handles.** `src/bin/imsg.rs` 2683
    and 2815.
19. **`KC_DEBUG_KEYS` enables extra debug logs.** `src/cloud_records.rs`
    250–265. Current lines redact key bytes and print key ids.

## Build and test record

Tool versions used for the successful offline run:

- `rustc 1.89.0 (29483883e 2025-08-04)`
- `cargo 1.89.0 (c24e10642 2025-06-23)`
- `libprotoc 3.21.12`
- `cargo-audit 0.23.0`
- Python 3.11.18 for the adapter only

Commands:

```text
cargo fetch --locked
unshare -rn  # new network namespace; loopback brought up; no default route
# proof: connect to 1.1.1.1:443 -> [Errno 101] Network is unreachable
# proof: 127.0.0.1 connect succeeded
CARGO_NET_OFFLINE=true cargo build --locked --offline
CARGO_NET_OFFLINE=true cargo test --locked --offline --all-targets
CARGO_NET_OFFLINE=true cargo test --locked --offline --doc
```

Earlier attempts, not hidden:

- rustc 1.88.0 failed: `aes@0.9.4` requires rustc 1.89.
- `unshare -rn` with loopback down: lib tests `185 passed; 1 failed`
  (`ids::tests::remote_baa_signer_http_roundtrip_with_bearer_auth`, loopback
  HTTP). That test needs local loopback, not Apple network.

Successful offline counts:

| Suite | Passed | Failed | Ignored |
| --- | ---: | ---: | ---: |
| lib unittests | 186 | 0 | 0 |
| `src/bin/imsg.rs` unittests | 4 | 0 | 0 |
| `tests/cleanroom_integration.rs` | 4 | 0 | 0 |
| `examples/send_message.rs` | 0 | 0 | 0 |
| doctests | 0 | 0 | 0 |
| **Total** | **194** | **0** | **0** |

The extra CLI unit test checks that `--json-events` escapes newlines in
message text. Default listen output is unchanged. This follow-up re-ran the
same offline commands after the additive `--stdin` and `--json-events`
flags.
