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

## 🚀 Future Backlog (Longer Term Goals)

Post-retirement ideas, to be promoted into `design-rust.md` lines when
scheduled.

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
*   [ ] Additional middleware node targets beyond `mw-posix-node` (e.g. ARM Cortex-M nodes) up the same determinism ladder.
*   [ ] PIL rung between SIL and HIL.

### Editor App
*   [ ] Model editing (not just viewing) with round-trip TOML preservation.
*   [ ] State-machine visualization in `aluda-app`.

### High-Assurance
*   [ ] Tool-qualification evidence bundle generated from the traceability guard and HIL-12 evidence records.
*   [ ] Runtime monitoring/diagnostic channels generated into payloads.
