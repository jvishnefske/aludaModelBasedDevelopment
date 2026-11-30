//! Lowering from the aluda IR to a middleware wasm payload.
//!
//! The intended pipeline is `aluda-model` → `aluda-ir` → **aluda-lower** →
//! `wire-core`, which checks the wiring and compiles it to a middleware
//! WASM payload (ABI 10). The ABI contract this crate builds against is
//! pinned in `docs/middleware-pin.md` — we pin the contract, not a commit.
//!
//! Status (M2): blocked. The robot controller model needs `atan2` and
//! `tanh` blocks, which `wire-core` does not yet expose as ops (RL-009).
//! Until those land upstream (or `aluda-codegen-wasm` grows the direct
//! ABI-10 emission fallback), [`lower`] returns an error describing the
//! blockage.

// The compilation backend; kept as a dependency so that this crate fails
// to build loudly if ../middleware/tools/wire-core drifts out from under us.
use wire_core as _;

/// Lower an aluda IR module to a middleware wasm payload byte stream.
///
/// # Errors
///
/// Currently always returns `Err`: lowering is blocked on wire-core
/// `Op::Atan2` / `Op::Tanh` (RL-009).
pub fn lower(_ir: &aluda_ir::Ir) -> Result<Vec<u8>, Vec<String>> {
    Err(vec![
        "blocked on wire-core Op::Atan2/Op::Tanh (RL-009); see docs/middleware-pin.md".into(),
    ])
}
