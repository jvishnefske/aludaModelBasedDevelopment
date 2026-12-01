//! Shared `no_std` go-to-goal controller core for the differential-drive
//! robot (`robot-simulation-use-case.md` v0.3 §2.3).
//!
//! This crate holds exactly the controller arithmetic — the block from the
//! pose/goal error through the independently clamped wheel commands — so the
//! simulator, the lowered IR, and generated wasm targets all evaluate the
//! same expressions in the same order with the same `libm` kernels. No
//! allocation, no `std`.
//!
//! Controller (§2.3, discrete go-to-goal; goal is a scenario INPUT, RL-011):
//!
//! ```text
//! dx = xg - x;  dy = yg - y
//! rho   = sqrt(dx*dx + dy*dy)
//! beta  = atan2(dy, dx);  delta = beta - theta
//! alpha = atan2(sin(delta), cos(delta))            // normative (RL-015)
//! v     = min(max(kv * rho, 0), vmax)
//! omega = kw * tanh(rho / rho_gate) * alpha
//! ```
//!
//! Wheel commands (§2.3, after the controller):
//!
//! ```text
//! w_r_raw = (v + omega * track/2) / r
//! w_l_raw = (v - omega * track/2) / r
//! w_r = clamp(w_r_raw, -wmax, wmax);  w_l = clamp(w_l_raw, -wmax, wmax)
//! ```
//!
//! Each wheel clamps **independently** (no ratio-preserving rescale).

#![no_std]

/// Controller and plant-geometry parameters for one [`controller_step`]
/// evaluation (§2.3/§2.4).
///
/// Parameter-path correspondence in the simulator: `plant.r`, `plant.track`,
/// `controller.kv`, `controller.kw`, `controller.vmax`, `controller.wmax`,
/// `controller.rho_gate`.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct CtrlParams {
    /// Wheel radius `r` in metres.
    pub r: f64,
    /// Track width `track` in metres.
    pub track: f64,
    /// Linear-speed gain `kv`.
    pub kv: f64,
    /// Turn gain `kw`.
    pub kw: f64,
    /// Commanded linear-speed limit `vmax` (m/s).
    pub vmax: f64,
    /// Wheel angular-speed limit `wmax` (rad/s), applied per wheel.
    pub wmax: f64,
    /// Distance gate `rho_gate` for the `tanh` turn attenuation (metres).
    pub rho_gate: f64,
}

impl CtrlParams {
    /// Reference defaults (§2.4), identical to the simulator's base
    /// parameter set.
    pub const DEFAULT: Self = Self {
        r: 0.05,
        track: 0.30,
        kv: 0.8,
        kw: 3.0,
        vmax: 0.5,
        wmax: 12.0,
        rho_gate: 0.05,
    };
}

impl Default for CtrlParams {
    fn default() -> Self {
        Self::DEFAULT
    }
}

/// One controller sample's outputs: the commanded values after their own
/// limits (`v`, `omega`), the independently clamped wheel commands
/// (`w_r`, `w_l`), and whether either pre-clamp wheel command had
/// `|w_raw| >= wmax`.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct CtrlOutput {
    /// Commanded linear speed after `clamp(kv * rho, 0, vmax)` (m/s).
    pub v: f64,
    /// Commanded turn rate `kw * tanh(rho / rho_gate) * alpha` (rad/s).
    pub omega: f64,
    /// Right wheel command after its independent clamp (rad/s).
    pub w_r: f64,
    /// Left wheel command after its independent clamp (rad/s).
    pub w_l: f64,
    /// `true` when either pre-clamp wheel command had `|w_raw| >= wmax`.
    pub saturated: bool,
}

/// One discrete go-to-goal controller evaluation (§2.3).
///
/// `pose` is `[x, y, theta]`; `goal` is `[xg, yg]` — the goal is a scenario
/// input, not a parameter (RL-011). The arithmetic is the normative
/// reference method verbatim: all transcendentals via `libm` kernels, and
/// the heading error via `alpha = atan2(sin(delta), cos(delta))` (RL-015).
#[must_use]
pub fn controller_step(pose: [f64; 3], goal: [f64; 2], p: &CtrlParams) -> CtrlOutput {
    let (x, y, theta) = (pose[0], pose[1], pose[2]);
    let (xg, yg) = (goal[0], goal[1]);
    let dx = xg - x;
    let dy = yg - y;
    let rho = libm::sqrt(dx * dx + dy * dy);
    let beta = libm::atan2(dy, dx);
    let delta = beta - theta;
    // Normative formulation (RL-015): alpha = atan2(sin(delta), cos(delta)).
    let alpha = libm::atan2(libm::sin(delta), libm::cos(delta));
    let v = (p.kv * rho).clamp(0.0, p.vmax);
    let omega = p.kw * libm::tanh(rho / p.rho_gate) * alpha;

    let w_r_raw = (v + omega * p.track / 2.0) / p.r;
    let w_l_raw = (v - omega * p.track / 2.0) / p.r;
    let saturated = libm::fabs(w_r_raw) >= p.wmax || libm::fabs(w_l_raw) >= p.wmax;

    CtrlOutput {
        v,
        omega,
        // Clamp each wheel independently to [-wmax, wmax] (§2.3).
        w_r: w_r_raw.clamp(-p.wmax, p.wmax),
        w_l: w_l_raw.clamp(-p.wmax, p.wmax),
        saturated,
    }
}
