//! Direct ABI-10 wasm emission — fallback backend (RL-009).
//!
//! The primary lowering path for aluda payloads is `aluda-lower`, which
//! targets `../middleware/tools/wire-core`: wire-core checks the wiring
//! and compiles it to a middleware WASM payload, so aluda inherits the
//! middleware ABI (version 10) without ever writing wasm bytes itself.
//!
//! That path is currently blocked: the robot controller model needs
//! `atan2` and `tanh`, which wire-core does not yet expose as ops
//! (tracked as RL-009). This crate is the escape hatch if the upstream
//! ops do not land: it would emit a wasm module directly against the
//! ABI-10 import surface (`mw` module: `publish`, `subscribe`, `log`,
//! `set_tick`, …; exports `init`, `tick`, `mw_alloc`, `on_message`)
//! described in `../middleware/src/wasm_abi.rs` and pinned in
//! `docs/middleware-pin.md`.
//!
//! Deliberately empty until (a) RL-009 is resolved upstream, making this
//! crate unnecessary, or (b) the fallback is scheduled, at which point it
//! gains a wasm encoder and a `emit(ir: &aluda_ir::Ir) -> Vec<u8>` entry
//! point mirroring `aluda_lower::lower`.
