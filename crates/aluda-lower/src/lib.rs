//! Lowering from the aluda IR to a middleware wasm payload.
//!
//! The intended pipeline is `aluda-model` → `aluda-ir` → **aluda-lower** →
//! `wire-core`, which checks the wiring and compiles it to a middleware
//! WASM payload (ABI 10). The ABI contract this crate builds against is
//! pinned in `docs/middleware-pin.md` — we pin the contract, not a commit.
//!
//! Status (M2): two routes.
//!
//! * [`lower`] — the generic-expression wire-core route — remains blocked
//!   on upstream `Op::Atan2`/`Op::Tanh` (middleware backlog GAP-12; PR in
//!   flight), so it returns an error describing the blockage.
//! * [`payload_gen`] — the shared-core payload generator — is the **plan
//!   of record for the robot** under the RL-009 fallback clause: it
//!   generates a detached `no_std` cargo crate that links
//!   `aluda-robot-core` directly, which `aluda-codegen-wasm` compiles to
//!   an ABI-10 wasm image. Because payload and reference share the same
//!   `controller_step`, rung C3 bit-identity holds by construction.

pub mod payload_gen;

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
