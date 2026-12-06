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
planned requirement lines are in `design-rust.md` under "Planned".

*   [ ] **M7: Remote deploy (rung C6).** `aluda deploy` sends a generated, signed payload to a *remote* `mw-posix-node` through a mutual-TLS zenoh router using the operator's mesh identity from `mwctl` (`auth login` once, `enroll --profile tool` for the credential), runs a reference scenario with wall-clock verdicts under a documented C6 tolerance profile, and writes a C6 evidence record (the HIL-12 fields plus node id, payload digest, presented operator CN and router endpoint — no secrets). Same scenario source and golden file as C1/C3/C5. **Prerequisite:** signed `sys/loader/*` and `sys/payload/start|stop` are `Denied` over the mesh on middleware `main` — a zenoh query carries no authenticated principal and the gateway's update gate refuses a non-updater caller. Needs a focused middleware change first; the shape and evidence are in `docs/fleet-rung.md` §7.
*   [ ] **M8: aluda as a web app, deploying over Web Serial.** `aluda-app` (already wasm32 via trunk) generates the payload in the browser and uploads it to a microcontroller running middleware. Signing uses a non-extractable WebCrypto P-256 key generated in the page and held in IndexedDB as a `CryptoKey` with `extractable = false`, enrolled as a `tool-*` operator certificate through the admin `/api/enroll` with a CSR built in the page. **Verified: no middleware protocol change is needed** — ECDSA P-256 over the 54-byte commit message, raw `r ‖ s`, is already a verification path on every node, with an in-tree golden vector proving it. Reuses middleware's *signed* browser upload (`web/src/device/upload.ts` `trustedUpload` + `web/src/trust/crypto.ts` `signImage`), not the Wire tab's path, which is unsigned and accepted only by an unclaimed device. Chrome/Edge desktop only (no Web Serial or JSPI in Safari, Firefox or iOS). First task: split `aluda_codegen_wasm::build_all`'s pure source generation from its `cargo`/`rustc`/filesystem driver — the crates compile to wasm32 today, but the driver cannot run in a page. See `docs/fleet-rung.md` §9.
*   [ ] **M9: the browser to a remote node, over an authenticated mesh endpoint.** A browser reaches a remote `mw-posix-node` (e.g. a Raspberry Pi) over the mesh, authenticated by an OIDC bearer mapped onto operator rights under the same ACL as a `tool-*` mTLS client, with the node a normal mTLS mesh peer and deploys signed by the M8 WebCrypto key. Live telemetry into the Scope pane beside the sim trace rides on this same connection. **The transport does not exist yet:** `src/zenoh/wsbridge.rs` is a native-host loopback TCP↔WSS shim inside `mw-updates`, not a browser bridge, and `docs/browser-mesh.md` is WebRTC between browser tabs with no zenoh involvement. A browser also cannot hold an mTLS client identity the mesh can use. M9 therefore *designs* a server-side terminating endpoint before it builds anything — a new middleware subsystem. See `docs/fleet-rung.md` §5.3.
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
