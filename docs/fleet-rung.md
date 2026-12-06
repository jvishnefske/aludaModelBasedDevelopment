# The fleet rung — aluda beyond the bench

Phase 2 extends the determinism ladder from a bench rig to authenticated
remote nodes, and brings the evidence back into the editor. This document
is the architecture record for that phase: what talks to what, which keys
mean what, what is local and what is remote, how it fails, and the
decisions that are already made so they do not get re-litigated.

Milestone status lives in `TODO.md`; requirement-to-test traceability in
`design-rust.md`; the middleware ABI contract in `docs/middleware-pin.md`.

Every address in this document comes from the environment or a config
file. No repository names a site; examples use `example.com` and
`127.0.0.1`.

---

## 1. Where the ladder stands

| Rung | What closes the loop | Equality | Landed |
| --- | --- | --- | --- |
| C1 | `aluda-sim` reference kernel, in process | bit patterns | M1 |
| C3 | `aluda-sil`: the real wasm image lock-step against the plant under `wasm-host` | bit patterns, per tick | M3 |
| C5 | `aluda-hil`: a signed payload on a local `mw-posix-node` over a `socat` PTY | §7.5 wall-clock tolerances | M5 |
| **C6** | **a signed payload on a *remote* `mw-posix-node` through an mTLS mesh router** | **C6 tolerances (§4)** | **M7** |

C1/C3/C5/C6 share one scenario source (`aluda_sim::robot::reference_scenarios`)
and one golden file (`golden/robot.toml`). That is the point of the ladder:
the same TC-1 is asked the same question at four levels of realism, and
only the tolerance changes.

---

## 2. Architecture: aluda ↔ mwctl ↔ mesh ↔ node

```
   ┌─────────────────────────── operator's machine ───────────────────────────┐
   │                                                                          │
   │   aluda deploy                                                           │
   │     ├── aluda-codegen-wasm ──► payload.wasm + binding.bin + manifest     │
   │     ├── aluda-hil::plant    ──► the plant loop + C6 verdict + evidence   │
   │     └── mwctl (subprocess, --features zenoh)                             │
   │           --zenoh tls/<router>  --zenoh-tls-dir <creds>  --node <id>     │
   │           --key <payload signing key>                                    │
   └───────────────────────────────────┬──────────────────────────────────────┘
                                       │  mutual TLS, zenoh client session
                                       ▼
                        ┌──────────────────────────────┐
                        │  zenohd 1.10.1 (mesh router) │   ACL: default deny,
                        │  tls/0.0.0.0:7447            │   subjects by client
                        │  enable_mtls: true           │   certificate CN
                        └──────────────┬───────────────┘
                                       │  mutual TLS, zenoh peer session
                                       ▼
                        ┌──────────────────────────────┐
                        │  mw-posix-node               │   verifies the payload
                        │  MW_ZENOH_ROUTER=tls/…       │   signature against its
                        │  MW_ZENOH_TLS_DIR=…          │   own pinned key
                        │  key expr @mw/node/<id>/…    │
                        └──────────────────────────────┘
```

The operator session is a zenoh **client**; the node is a zenoh **peer**.
That asymmetry is required, not incidental: zenoh 1.10 does not relay
between two peers of one router, so a peer-mode operator tool cannot reach
a peer-mode node (`middleware/src/zenoh.rs`, and the comment in
`tools/mwctl/src/zlink.rs` where `Route::Connect` selects `.client()`).

Each request is a zenoh query on the node's own key expression
(`@mw/node/<node-id>/<key>`), so exactly one node answers even when the
whole fleet is subscribed.

---

## 3. Trust model: three keys doing three different jobs

This is the part that is easy to get wrong, because "the operator's key"
is three things.

### 3.1 The mesh TLS identity — who may talk on the mesh

A P-256 key plus a leaf certificate from the three-layer PKI
(`middleware/docs/pki-three-layer.md`): an offline root (EC P-384) signs
one issuing CA (EC P-256, in a TPM via PKCS#11), which signs every leaf.
Clients trust the **root** alone, so every holder presents a *chain*:
leaf first, then the issuing CA.

* CN conventions: operators are `tool-<name>`, boards are
  `kd240-<16 lowercase hex>`, a router is its own DNS or IP name.
* The router's ACL is `default_permission: "deny"` with subjects matched
  on the client certificate's CN. A certificate from the right CA with a
  CN the ACL does not list completes the TLS handshake and is then denied
  every key — a failure mode worth recognising on sight (§6).
* Operators obtain this identity with
  `mwctl key new --p256` → `mwctl auth login` → `mwctl enroll --profile tool`.

**This key signs nothing the node sees.** It authenticates the transport
to the *router*. Verified consequence: the node cannot learn the operator
CN — `mwctl` hands rustls three file paths and never parses the
certificate, the CN is not in the query attachment, and
`middleware/src/zenoh/responder.rs` builds its `RequestMeta` from
`RequestMeta::NONE`. A C6 evidence record therefore records the
*presented* certificate's CN and fingerprint as a self-assertion by the
tool, clearly labelled as such, and records the payload signing key
fingerprint as the attributable identity. Writing the CN down as though
the node had authenticated it would be a lie in an evidence record.

### 3.2 The payload signing key — who may change what a node runs

A separate key, pinned on the node by `sys/trust/claim` (trust on first
use plus physical presence; re-pinning needs the BOOT button held).
Every `sys/loader/commit` carries a detached signature over

```
b"mw-payload-v1\0" ‖ len u32 LE ‖ version u32 LE ‖ sha256(image)      (54 bytes)
```

and every control request (`start`, `stop`, …) over

```
b"mw-control-v1\0" ‖ op u8 ‖ target MAC 6 ‖ counter u64 LE            (29 bytes)
```

Ed25519 and ECDSA P-256 are both accepted; there is no algorithm byte on
the wire, and verification always follows the *pinned* key's kind, so a
signature can never choose its own algorithm. P-256 signatures are raw
`r ‖ s`, 64 bytes, and either S half is accepted — replay protection is
the version counter, never signature uniqueness.

Note the CLI policy: `mwctl --p256 <FILE>` is a *mesh identity* key and
is refused for payload signing, because whoever reads the file has the
key. Payload signing uses `--key <KEYFILE>` (Ed25519 seed) or
`--pkcs11 <LABEL>` (a P-256 token key). This is a deliberate policy at
the CLI, not a protocol limit — the protocol accepts either curve.

### 3.3 The OIDC session — who may ask for a certificate

`mwctl auth login` runs the OAuth 2.0 Device Authorization Grant
(RFC 8628) against `MW_AUTH_ISSUER` and caches a refresh token under
`$XDG_CONFIG_HOME/mwctl/auth.json` (mode 0600). `mwctl enroll` sends it
as a bearer token to `$MW_ADMIN_URL/api/enroll`. The session only ever
gates *certificate issuance*; it never touches a node.

### 3.4 Summary

| Key | Held by | Proves to | Checked by |
| --- | --- | --- | --- |
| mesh TLS identity (P-256 + chain) | operator / node / router | the router | router ACL, by certificate CN |
| payload signing key | operator | the node | the node, against its pinned key |
| OIDC session | operator | the admin server | token introspection at enrolment |

---

## 4. What is local and what is remote

| Step | C5 (M5) | C6 (M7) |
| --- | --- | --- |
| generate + build the payload | local | local |
| `mwctl key new` | local, portless | local, portless |
| `sys/trust/claim` | over the PTY | **not over the mesh** — see below |
| `bind`, `upload`, `start`, `info` | over the PTY | over the mesh, mTLS |
| the plant loop (pose out, wheels in) | over the PTY | over the mesh (telemetry channels) |
| verdict + evidence | local | local |

**Claiming stays out of band, by design.** `mwctl` refuses
`trust claim` over zenoh, and the router ACL denies
`@mw/node/*/sys/trust/claim` independently. A node with no serial port is
claimed with the two-step propose/accept path: the operator sends
`sys/trust/propose`, then a human runs `mw-posix-node trust accept
<fingerprint>` as root on the box. Pinning the key that authorises every
future deploy is exactly the operation that should need presence. M7 does
not relax this; `aluda deploy` reports an unclaimed or wrongly-claimed
node as a clear error and names the propose/accept remedy.

### C6 tolerances

C5's §7.5 tolerances assume a PTY: a few hundred microseconds of
transport. C6 adds a TLS handshake, a router hop, and a network. The C6
profile therefore widens the *timing* tolerances and keeps the
*trajectory* ones, because a slower control loop changes when the robot
arrives, not where:

| Metric | C5 | C6 | Why |
| --- | --- | --- | --- |
| `final_error_m` | 0.005 | 0.005 | trajectory, unchanged |
| `path_length_m` | 0.010 | 0.010 | trajectory, unchanged |
| `final_heading_rad` | 0.03 | 0.03 | trajectory, unchanged |
| `time_to_within_2cm_s` | 0.15 | widened | network jitter moves arrival time |
| `wheel_limit_time_s` | 0.05 | widened | same |
| `n_lim` | 5 | widened | same |

The exact C6 numbers are set by measurement against the rig when M7
lands, recorded in `crates/aluda-hil` beside `C5_HIL`, and justified in
this section — not guessed here. The HIL-04 latency/period/staleness
stats are reported for both rungs; on C6 they are the honest record of
what the network did, and a C6 run that passes on trajectory while
blowing its latency budget is reported as such rather than averaged away.

---

## 5. Decisions already made

### 5.1 mwctl as a subprocess, not a linked library

`aluda deploy` shells out to the `mwctl` binary. It does not link
`mwctl`'s library crate. Reasons, in order of weight:

1. **Deploy is middleware's product, and the deploy we test must be the
   one an operator runs.** The C5 rig already made this choice
   (`docs/middleware-pin.md`, M5) and it is why the HIL evidence is worth
   anything: if aluda reimplemented the upload sequence against
   middleware's libraries, a green HIL run would prove aluda agrees with
   itself.
2. **Dependency containment.** A zenoh-capable `mwctl` pulls tokio,
   rustls, quinn and the whole zenoh stack. `aluda-cli` is a small
   deterministic tool; keeping that tree behind a process boundary keeps
   it out of the sim and codegen paths, which `docs/middleware-pin.md`
   constrains deliberately.
3. **The credential surface stays in middleware's hands.** PKCS#11
   tokens, OIDC sessions and TLS material are `mwctl`'s problem. aluda
   passes paths and labels.
4. **Honest version provenance.** The evidence record names the `mwctl`
   binary, its `git describe` and its commit. A linked library would be
   whatever the workspace resolved.

The cost is text parsing: the rig polls `mwctl info` and matches lines.
That cost is already paid and already proven (`parse_info` in
`crates/aluda-hil/src/rig.rs`), and `mwctl` has a `--json` envelope for
the machine contract where stricter parsing is wanted.

The feature set is a real trap: `mwctl`'s `zenoh` and `auth` features are
**off by default**, and merely checking that the binary exists is not
enough — a `mwctl` built without `--features zenoh` fails at the point of
use with "built without Zenoh". The C6 rig builds with
`--features zenoh` and probes the capability before claiming a target is
reachable.

### 5.2 Not chosen: PeerJS / WebRTC from the browser to a node

A browser could reach a Raspberry Pi over WebRTC data channels, and
middleware has browser-to-browser WebRTC rooms already
(`middleware/docs/browser-mesh.md`). Phase 2 does **not** use that path.

Why not: the browser mesh's peers are unauthenticated, and its gate drops
`sys/`, `ch/` and `drv/` key prefixes *by design*. That gate is the only
thing that makes an unauthenticated room safe. Granting a browser peer
the `sys/` rights a deploy needs would remove the property that makes the
mechanism acceptable, so the room is the wrong vehicle — not a
restriction to be relaxed.

Recorded as a possible later **LAN-only** option. It would need, at
minimum:

* a signature-gated `sys/loader/*` passthrough in the room gate —
  commits only, verified against the node's pinned key, and **never**
  `sys/trust/claim`;
* a native WebRTC peer inside `mw-posix-node` (it has none today);
* a TURN server for anything that is not the same LAN, which puts a
  relay in the trust path.

That is a larger change than the WSS route and buys only NAT traversal,
so it waits until something actually needs it.

### 5.3 The browser↔mesh transport for M9 is undecided, on purpose

The brief named `middleware/src/zenoh/wsbridge.rs` as the WSS mesh
bridge. It is not one: it is a native-host, loopback TCP↔WSS framing shim
used only by the `mw-updates` client, gated on the `zenoh-ws` feature,
pulling tokio and rustls, and never compiled to wasm.
`middleware/docs/browser-mesh.md` describes WebRTC between browser tabs,
with no zenoh involvement. There is no code path today that joins a
browser to the zenoh mesh.

A browser also cannot hold an mTLS client identity in a way the mesh can
use: client-certificate selection is a user-agent and OS decision, not a
`fetch` parameter, and zenohd's subject model offers only
`cert_common_names` over TLS links or usernames — neither reachable from
a page. So M9 needs a **server-side terminating endpoint**: it
authenticates the browser by something a page *can* present (an OIDC
bearer over WSS), maps that identity onto operator rights under the same
ACL as a `tool-*` mTLS client, and speaks zenoh on the mesh side. That is
a new middleware subsystem, and M9 must design it before it builds
anything. See §8.

---

## 6. Failure modes

Each of these has a distinct cause and deserves a distinct message.
`aluda deploy` is expected to name the remedy, not just the symptom.

| Symptom | Cause | Remedy |
| --- | --- | --- |
| `Unable to connect to any of [tls/…]` | router down, wrong port, or no credentials passed | check `MW_ZENOH_ROUTER`; confirm `--zenoh-tls-dir` holds `ca`, `cert`, `key` |
| TLS `UnknownIssuer` at the router | `cert` is a leaf without its issuing CA | present the chain: leaf then issuing CA, in one `cert` file |
| TLS `unknown ca` | credential from the wrong PKI, or `ca` is not the root the router trusts | re-enrol against the right issuing CA |
| handshake succeeds, every key `Denied` | certificate CN is not a subject in the router ACL | enrol with a CN the ACL lists (`tool-<name>`), or add the subject |
| `no such file` for `<dir>/key` | `mwctl enroll` writes `cert`, `ca` and `serial` — **never** a `key` | place the P-256 key from `mwctl key new --p256` in the same dir as `key` |
| `--zenoh-tls-dir` ignored, connection unencrypted | the endpoint is not `tls/…`; TLS parameters are attached only to `tls/` endpoints | use a `tls/` locator |
| node never answers `sys/info` | node offline, wrong node id, or node not connected to this router | `mwctl scout`; check the node's `MW_ZENOH_ROUTER` |
| `upload`/`start` `Denied` on a claimed node | signed by a key the node has not pinned | sign with the pinned key, or re-claim with presence |
| `upload`/`start` `Denied`, right key | **the gateway blocker** — see §7 | needs the middleware change in §7 |
| commit refused, version not greater | `min_version` monotonic counter | pass a higher `--version` |
| trajectory passes, HIL-04 latency over budget | the network, not the controller | reported as a latency failure; do not widen the tolerance to hide it |
| PKCS#11 operator key with `--zenoh-tls-dir` | rustls has no PKCS#11 provider, so a token-held key cannot be a TLS client key | use a file-backed P-256 key for the *mesh identity*; a token key is still right for *payload signing* |

---

## 7. The M7 prerequisite: signed deploy over the mesh

Verified by running it, not inferred. On middleware `main`, with a real
`zenohd` 1.10.1, a real three-layer PKI and a real `mw-posix-node`
connected through the router:

* `sys/info` and `sys/manifest` over `--zenoh --node <id>`: **work**.
* `sys/loader/begin` — step 0 of a signed upload — **`Denied`**, with the
  node claimed and every deploy key allowlisted.
* signed `sys/payload/start`: **`Denied`**. Unsigned: `Denied`.
* `sys/trust/claim`: not served over the mesh (§4, by design).

Cause, isolated by varying one thing at a time: the same request on the
same handler succeeds with an authenticated principal and fails without
one. `middleware/src/zenoh/responder.rs` never sets
`RequestMeta::principal` — a zenoh query carries no principal — and the
gateway's update gate (`middleware/gateway/src/update.rs`) refuses any
`sys/loader/*` or `sys/payload/start|stop` request whose caller is not a
known updater. `posix-node/src/sysnode.rs` documents this directly.

So C6 needs an upstream change. The chosen shape, and why:

**Route the deploy keys straight to the node's controller and gate them
on the device's own signature**, exactly as `sys/os/*` already is
(`posix-node/src/sysnode.rs` `is_direct`, with the signature gate in
`posix-node/src/os.rs`). The precedent exists, already works over the
mesh with no principal, and is the stronger model: the node verifies the
operator's signature against the key *it* pinned, rather than trusting a
transport-asserted principal. The alternative — carrying a self-asserted
principal in the query attachment — would make `middleware/src/zenoh.rs`'s
documented "the responder authenticates nothing" false and put policy
weight on an unauthenticated field.

Two defects must land with it, or the change opens a hole:

* a signed `start`/`stop` body is `InvalidRequest` on a posix-node: every
  other transport verifies the signature and strips the body to empty
  before dispatch, and the posix node passes the raw body through;
* `bind` is sent unsigned over the mesh (`--key` is optional for it), and
  the posix node treats network-origin requests as local, so it would
  accept an unsigned binding from the network.

Until that lands, the honest C6 scope is a real router and a real remote
node for discovery, binding and the plant loop, with the commit driven
locally — and `aluda deploy` must say which of the two modes it ran.

---

## 8. How M7 gets exercised against a live mesh

Not now: the live mesh comes up after the root ceremony, and nothing in
Phase 2 touches a cluster, a real router, a real admin server or any key
on real hardware. When it does come up, this is the procedure. No address
is written here; every one comes from the environment.

```bash
# 1. once per operator: a mesh identity and an enrolled tool certificate
export MW_AUTH_ISSUER=https://auth.example.com/realms/mesh
export MW_ADMIN_URL=https://admin.example.com

mwctl auth login                                  # device flow; prints a code to enter
mwctl key new --p256 ~/.mesh/tool.key             # the mesh identity key (PKCS#8 PEM, 0600)
mwctl enroll --profile tool --cn tool-<name> \
      --p256 ~/.mesh/tool.key --out-dir ~/.mesh/tls
cp ~/.mesh/tool.key ~/.mesh/tls/key               # enroll writes cert, ca, serial — not key

# 2. once per node: pin the payload signing key, with presence
mwctl key new ~/.mesh/payload.key                 # the payload signing key (separate!)
#   then, on the node, as root:
#     mw-posix-node trust accept <fingerprint>

# 3. every deploy
export MW_ZENOH_ROUTER=tls/router.example.com:7447
aluda deploy --node <kd240-node-id> \
             --router "$MW_ZENOH_ROUTER" \
             --creds ~/.mesh/tls \
             --key ~/.mesh/payload.key \
             --scenario tc1_nominal
```

The expected result is the C6 verdict table, the HIL-04 stats and a C6
evidence record. A first live run should be done against a node that is
not doing anything else, with the scenario that has a golden
(`tc1_nominal`), so that a disagreement is attributable to the rung and
not to the model.

---

## 9. What Phase 2's later milestones rest on

Recorded here so M8 and M9 start from evidence rather than the premise
each was proposed with.

### M8 — aluda in the browser, deploying over Web Serial

Well founded. The load-bearing question — can a non-extractable WebCrypto
key produce a signature a middleware node accepts? — is **yes, with no
middleware protocol change**. ECDSA P-256 over the 54-byte message, raw
`r ‖ s`, either S half, is already a verification path on every node, and
the repository already carries an OpenSSL-generated P-256 golden vector
that `accept_commit` accepts. P-256 is also the right curve for a
browser: WebCrypto Ed25519 needs Chrome 137+, ECDSA P-256 is universal.

Two corrections to the shape, though:

* **The Wire tab's upload is unsigned.** It runs
  `mwctl --port web wire --json wire.json` with no `--key`, so its commit
  body is empty — accepted only by an *unclaimed* device. It is not the
  path to reuse for a signed deploy.
* **The signed browser upload already exists, and it is not mwctl.** It
  is the Device tab, in TypeScript, driving Web Serial directly:
  `web/src/device/upload.ts` `trustedUpload(...)` → `web/src/trust/crypto.ts`
  `signImage(...)`, with the non-extractable key in IndexedDB
  (`web/src/trust/keyStore.ts`, which refuses to store an extractable
  private key). That is the path to reuse.

So M8 reuses `trustedUpload` for the signed upload and the in-page mwctl
only where it already earns its place (compiling, `--port web`
plumbing). Signing inside mwctl would require either an extractable seed
sitting in JavaScript memory — a regression against the non-extractable
model John chose — or a new JSPI-suspended signer import.

An aluda-side blocker, found by building it: `aluda-lower` (including
`payload_gen`), `aluda-codegen-wasm`, `aluda-model` and `aluda-ir` **do**
compile to `wasm32-unknown-unknown` today. But `aluda_codegen_wasm::build_all`
shells out to `cargo` and `rustc` and writes a crate to disk, so it
cannot run in a page. The pure source-generating half of `payload_gen`
can. M8's first real task is that split: the pure generator on one side
of a `cfg`, the filesystem-and-process driver on the other.

Browser support: Chrome and Edge desktop only. Web Serial exists in
neither Safari nor Firefox nor on iOS, and JSPI (needed for any mwctl
command that touches the port) has the same reach. The threat model of a
browser-held signing key is: the key cannot be exported, but any script
that runs in the page's origin can *use* it, so origin integrity is the
whole defence — and a non-extractable key has no backup, so losing it
means a physical trip to the board to re-pin.

### M9 — the browser to a remote node

Rests on a premise that is not in the code (§5.3). Before anything is
built, M9 decides what the browser↔mesh transport *is*, and that decision
is a middleware design, not an aluda one. Also still open upstream: the
PKI's production ceremony has not been run, and nothing is enrolled on
the mesh yet.

Live telemetry into the Scope pane rides on whatever that connection
turns out to be; it is scheduled with M9 rather than ahead of it, so it
is not built twice.
