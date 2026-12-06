# Aluda Project Backlog

Milestone status for the Aluda Model-Based Development environment.
Requirement-to-test traceability lives in `design-rust.md` (areas
`AL-*`, enforced by the `trace_every_requirement_has_a_test` CI guard);
the middleware ABI contract is pinned in `docs/middleware-pin.md`.

---

## 🦀 Rust Rewrite Milestones (Complete)

Aluda is a Rust workspace (`crates/aluda-*`) targeting WASM payloads on
the `../middleware` runtime. All milestones M0–M6 are done; the Python
stack is retired (see `docs/python-parity.md` and REQUIREMENTS.md).

*   [x] **M0: Spec redlines.** All 19 redlines (RL-001..019) dispositioned; use-case spec at v0.3, our sim method normative, `golden/robot.toml` is the spec's golden copy.
*   [x] **M1: Model/IR/sim spine.** TOML model → IR → deterministic sim kernel (RK4 1 ms plant, ZOH 10 ms controller, libm-only, FNV-1a digests); rung G round-trips the spec goldens.
*   [x] **M2: Payload generation.** `aluda-robot-core` no_std shared controller, `aluda_lower::payload_gen` + `aluda-codegen-wasm` emit three reproducible `payload.wasm` images (default/wmax4/kw1) with `binding.bin` + `manifest.json` (`AL-GEN-01..03`). Upstream `Op::Atan2`/`Op::Tanh` landed in parallel (M2b).
*   [x] **M3: SIL harness.** `aluda-sil` runs the real images lock-step against the `aluda-sim` plant under `wasm-host`: per-tick rung C3 bit-identity vs the host reference, TC-1/2/4 golden equality, TC-3 fails identically, RL-019 fuel budget enforced (`AL-SIL-01..06`).
*   [x] **M4: egui editor app MVP.** `aluda-app` eframe/egui_tiles editor (native + wasm32 via trunk): loads `models/robot.toml` through `parse_with_diags`/`lower`, Issues pane lists spanned diagnostics, Scenarios pane runs the reference scenarios with visible `RunReport` metrics and Scope traces (`AL-APP-01..03`, egui_kittest UI tests); CI uploads the trunk `dist/` artifact.
*   [x] **M5: Sign/deploy/HIL on posix-node.** `aluda-hil` deploys the signed image through `mwctl` (key, claim, bind, upload `--start`) onto a real `mw-posix-node` and closes the TC-1 loop over a `socat` serial link at wall-clock Ts = 10 ms; rung C5 verdict within the §7.5 HIL tolerances, HIL-04 latency/period/staleness stats, HIL-12 evidence record per run (`AL-HIL-01..02`; see `docs/middleware-pin.md` M5 section). The determinism-ladder spine now spans sim (C1) → SIL (C3) → HIL (C5) from one scenario source (`aluda-sim` reference scenarios) and one golden file (`golden/robot.toml`).
*   [x] **M6: Thermostat parity + Python retirement.** The legacy thermostat state machine is captured normatively in `docs/python-parity.md`, ported as `models/thermostat.toml` with declarative state machines in `aluda-model` lowered to `state_table::Machine` (the middleware crate's `check()`/`step()` semantics are the reference); table issues mirror as spanned `SM-*` diags and the ported dispatch matches the reference tables line-for-line (`AL-MOD-05..06`, `AL-TRC-02`). The Python/C++ stack (Pydantic messages, `python_logic` transpiler, C++17/CMake/GTest generator, FastAPI server, `aluda_system_model.toml`) is removed; the C++ codegen deliverable is retired per RL-006, not ported. REQUIREMENTS.md records the kept/retired requirement dispositions.

---

## 🛰️ Phase 2: the fleet rung

The determinism ladder extends from the bench to authenticated remote
nodes, and the evidence comes back into the editor. Architecture, trust
model and the decisions already made are in `docs/fleet-rung.md`;
planned requirement lines are in `design-rust.md` under "Planned". M7
and M8 are done, so the ladder runs C1 → C3 → C5 → C6 from one scenario
source and one golden file, and the images it runs are now produced by
the same pure function a browser calls (`docs/payload-image.md`).

*   [x] **M7: Remote deploy (rung C6).** `aluda deploy --node <id> --router tls/… --creds <dir> --key <keyfile>` sends a generated, signed payload to a *remote* `mw-posix-node` through a mutual-TLS zenoh router, runs a reference scenario with wall-clock verdicts under the measured C6 tolerance profile, and writes a C6 evidence record (`AL-FLT-01..11`). The C5 machinery is reused, not forked: one deploy verb sequence (`aluda_hil::ctl::run_deploy`) behind one transport seam (`CtlLink`, the `mwctl` argv prefix — the C5 argv is pinned token for token by `c5_argv_is_unchanged`), one wall-clock plant loop over `&mut dyn PlantTransport`, one verdict, one evidence builder parameterised by rung. The `payload.wasm` is byte-identical to C5's, because the channel→key binding is a separate record — which is why `golden/robot.toml` applies unchanged; C6 binds `app/robot/{pose,goal,wheels}`, the only key space the node's gateway bridges onto the mesh. Measured on a real `zenohd` 1.10.1 container with mutual TLS and a real remote node: pose→wheels latency mean 0.9–1.2 ms (C5: 0.45 ms), p95 1.2–1.7 ms, max 2.7–2.9 ms, zero stale ticks, 1500 of 1500 poses answered and every judged delta against the golden exactly 0.0 on a quiet machine; under load one round trip reached 10.12 ms, one tick went stale and the deltas moved by 6 nm, which is exactly the mechanism the profile budgets for. The profile widens the three *timing* rows by ten controller intervals — ten times the worst staleness observed (t₂cm 0.25 s, N_lim 15, wheel-limit 0.15 s) — and leaves the trajectory rows at their normative §7.5 values (`docs/fleet-rung.md` §4). Claiming stays out of band (the rig claims over the node's local serial port; `aluda deploy` reports an unclaimed node with the propose/accept remedy and never claims over the mesh), and the evidence record labels the operator CN as `cn_asserted` with `authenticated_by_node: false`, because a zenoh query carries no principal — the attributable identity is the payload signing key the node pinned. The rig is a three-layer test PKI minted in process with `rcgen` (no openssl, no softhsm), a router config *derived* from middleware's own `deploy/zenoh/mtls/zenohd.json5` with a loud failure on drift, and docker-gated tests that **skip with a printed reason** rather than fail (a deliberate departure from the C5 precedent). **Upstream, landed:** the C6 end-to-end tests needed the middleware change "posix-node: a signed deploy straight off the mesh", now on `main` — before it `sys/loader/*` and `sys/payload/start|stop` were `Denied` over the mesh, because a zenoh query carries no authenticated principal and the gateway's update gate refuses a non-updater caller (`docs/fleet-rung.md` §7).
*   [x] **M8: aluda as a web app, deploying over Web Serial.** `aluda-app` generates the payload **in the page** and deploys it over Web Serial, signed by a non-extractable WebCrypto P-256 key (`AL-WEB-01..04`, `AL-WEB-07..11`). The crux was not the split the plan named: separating `aluda_codegen_wasm::build_all`'s pure source generation from its `cargo`/`rustc` driver was necessary and insufficient, because **a page that can emit Rust still cannot compile it**. Three designs were measured (`docs/payload-image.md`). Emitting wasm from the IR was rejected on correctness: `controller_step` calls six `libm` kernels (`sqrt`, `atan2` ×2, `sin`, `cos`, `tanh`, `fabs`) and a hand-written emitter would have to reproduce them bit-for-bit, which is the very equality rung C3 exists to prove — today the payload and the reference are one implementation compiled twice. Rewriting a built image's parameter *constants* was rejected on measurement: `default` and `wmax4` differ in exactly 8 bytes, but the optimizer also folds derived values (`-wmax`, four sites) and for `kw = 1.0` — TC-4, one of the three reference sets — deletes the multiply outright, leaving a 10-byte-shorter, structurally different image with nothing to rewrite. **What landed instead:** the generated payload keeps its seven parameters in one contiguous 56-byte block of its own data, read once behind `core::hint::black_box`; the new `no_std` crate `aluda-payload-image` (no filesystem and no process API available to it at all) produces a deployable image by rewriting those 56 bytes; and `aluda build` now compiles **one** image, the template, and patches it. The native driver and the browser call the same `patch`, so `template_patching_equals_a_baked_build` builds every reference image *both* ways — patched, and compiled from a crate with those parameters in its source — and they are byte-identical, `kw1` included. Cost: `payload.wasm` 10,453 → 10,667 bytes (+2.0%), after `aluda_robot_core::held` replaced `f64::clamp` at the two normative limit sites — `clamp` asserts `lo <= hi`, undischargeable once the limits are image data, and the surviving assertion dragged `core::fmt`'s panic formatting in for **+24.9 KB and +34 functions** (10.5 → 35.4 KB, measured); `held` is bit-identical to `clamp` wherever `clamp` is defined, NaN and signed zeroes included. The ladder is unchanged: the patched images pass the same SIL rung C3 gate as before — per-tick bit-identity against the host reference, TC-1/2/4 against `golden/robot.toml`, TC-3's failure signature, and the RL-019 per-call fuel budget. Signing reuses middleware's *signed* browser upload (`web/src/device/upload.ts` `trustedUpload`), never the Wire tab's unsigned path, through a JS boundary that contains no protocol; `aluda-payload-image`'s `p256_commit_signature_verifies` asserts the contract against `middleware::loader::trust::verify_signature`, the function the node runs. Chrome/Edge desktop only, reported as an unsupported-browser message rather than a failure. The trust and threat model of a browser-held key — non-extractable but usable by any script in the origin, no backup, revocation only by certificate expiry — is `docs/fleet-rung.md` §3.5. **Upstream:** the P-256 signing path, the in-page CSR and the `/api/enroll` client are a middleware PR (TypeScript only; its node already verifies P-256). **What a live run still needs, and nobody can fake:** the admin server must accept a `tool-*` CN and answer a CORS preflight, and the realm must list the page's origin as a web origin — see `middleware/web/docs/browser-enrolment.md`.
*   [ ] **M9: the browser to a remote node, over an authenticated mesh endpoint.** A browser reaches a remote `mw-posix-node` (e.g. a Raspberry Pi) over the mesh, authenticated by an OIDC bearer mapped onto operator rights under the same ACL as a `tool-*` mTLS client, with the node a normal mTLS mesh peer and deploys signed by the M8 WebCrypto key. Live telemetry into the Scope pane beside the sim trace rides on this same connection. **The transport does not exist yet:** `src/zenoh/wsbridge.rs` is a native-host loopback TCP↔WSS shim inside `mw-updates`, not a browser bridge, and `docs/browser-mesh.md` is WebRTC between browser tabs with no zenoh involvement. A browser also cannot hold an mTLS client identity the mesh can use. That design is now done and is `docs/fleet-rung.md` §10: a server-side terminating endpoint (`mw-wsgw`) that authenticates a page by an OIDC bearer, maps it onto operator rights under the same router ACL as a `tool-*` mTLS client, and **never signs anything** — so the node still verifies against the key it pinned and the endpoint is a transport, not a second authority. zenoh's own `ws` transport behind a proxy, the in-page `mwctl` over the mesh, and a store-and-forward queue are rejected there with their reasons. Its blast radius in middleware and in the deployment repository, including the Keycloak delta a browser sign-in needs, is §10.5.
*   [ ] **M10: fleet view, or a PIL rung.** Either: list enrolled nodes and the digest each is running (read-only, over the mesh or a fleet admin API), deploy to a selection with confirmation. Or: a PIL rung between SIL and HIL. Decide with evidence from M7–M9, and record why.

Explicitly **not** chosen: PeerJS/WebRTC from the browser to a node. The
browser mesh's peers are unauthenticated and its gate drops `sys/`, `ch/`
and `drv/` keys by design — that gate is what makes an unauthenticated
room safe, so granting it deploy rights would remove the property that
makes it acceptable. Recorded in `docs/fleet-rung.md` §5.2 as a later
LAN-only option, with what it would need.

---

## 🚀 Future Backlog (Longer Term Goals)

Post-retirement ideas, to be promoted into `design-rust.md` lines when
scheduled. Items promoted into Phase 2 above have been removed from this
list.

### Modeling & Simulation
*   [ ] Dimensional unit algebra (PDR 1a residue). Today units are opaque strings checked for *equality* across connections (`unit-mismatch` warning, `AL-MOD-10`); there is no inference of derived units (`[m]/[s] = [m/s]`) or dimensional checking through component math. See `docs/pdr-dispositions.md` §1a.
*   [ ] General multi-rate / cyclic execution scheduling (PDR 1b residue). The MVP's ordering is the normative spec §2.5 method (fixed ZOH 10 ms controller / RK4 1 ms plant); arbitrary models need topology-driven scheduling of multiple independent rates and cycle handling. See `docs/pdr-dispositions.md` §1b.
*   [x] Parameter sweeps / Monte-Carlo batch runs (PDR 2b) — **implemented (MVP)**. Optional `[[sweeps]]` schema entries (grid = cartesian product over value axes, one scenario run per cell; monte_carlo = seeded HIL-08-precedent LCG drawing each `[min, max)` axis, reproducible from the recorded seed), `aluda sweep` cell table + worst-case summary, and an app Sweeps section with a cell results grid (`AL-SIM-08..11`, `AL-APP-08`). See `docs/pdr-dispositions.md` §2b. Residue below.
*   [ ] Sweep distribution shapes beyond uniform `[min, max)` draws (PDR 2b residue) — e.g. normal/triangular axes on the same seeded stream.
*   [ ] Parallel sweep cell execution (PDR 2b residue). Cells run sequentially today; they are independent scenario runs, so a worker pool must only preserve the pinned cell order and the one-stream Monte-Carlo draws.
*   [ ] Sweep-over-sweeps composition (PDR 2b residue) — e.g. a grid outer product over Monte-Carlo inner batches.
*   [ ] Faster-than-realtime batch simulation for regression sweeps and analysis.
*   [ ] Additional plant/scenario libraries beyond the robot and thermostat models.
*   [ ] Formal verification of state-machine properties (reachability, liveness) on the lowered `state_table::Machine`.

### Payload & Targets
*   [ ] Additional middleware node targets beyond `mw-posix-node` (e.g. ARM Cortex-M nodes) up the same determinism ladder. Phase 2's M8 reaches a microcontroller over Web Serial; carrying the *full* ladder (C3 lock-step and a wall-clock verdict) onto a non-posix target is the residue.
*   [ ] PIL rung between SIL and HIL — a Phase 2 M10 candidate (see above).

### Editor App
*   [ ] Model editing (not just viewing) with round-trip TOML preservation.
*   [ ] State-machine visualization in `aluda-app`.
*   [ ] Hosted `aluda-app` behind the site's OIDC (considered for Phase 2 M10 and not chosen; M8 puts the app in a browser without needing it hosted).

### High-Assurance
*   [ ] Tool-qualification evidence bundle generated from the traceability guard and HIL-12 evidence records.
*   [ ] Runtime monitoring/diagnostic channels generated into payloads.
