//! Differential-drive robot reference model (acceptance spine, TC-1..TC-4).
//!
//! Plant (continuous, integrated by RK4 at `dt = 1 ms`):
//!
//! ```text
//! v_a     = r * (wR + wL) / 2
//! omega_a = r * (wR - wL) / L
//! xdot = v_a * cos(theta);  ydot = v_a * sin(theta);  thetadot = omega_a
//! ```
//!
//! with `r = 0.05 m`, `L = 0.30 m`.
//!
//! Controller (discrete go-to-goal, zero-order-hold at 10 ms, running at
//! `t = 0` *before* the first plant step):
//!
//! ```text
//! rho   = hypot(xg - x, yg - y)
//! alpha = wrap(atan2(yg - y, xg - x) - theta)        // wrap into (-pi, pi]
//! v     = clamp(Kv * rho, 0, vmax)
//! omega = Kw * tanh(rho / 0.05) * alpha
//! wR    = (2*v + omega*L) / (2*r)
//! wL    = (2*v - omega*L) / (2*r)
//! ```
//!
//! **Wheel-limit choice (redline RL-015):** the spec is silent on how wheel
//! commands saturate; this reference model clamps **each wheel
//! independently** to `[-wmax, wmax]` (no ratio-preserving rescale). The
//! plant receives the clamped wheel speeds, and the recorded `wL_cmd` /
//! `wR_cmd` traces are the clamped (held) commands actually applied.
//!
//! # Metrics (redline RL-002 reference definitions)
//!
//! * `final_error_m` — `hypot(xg - x, yg - y)` evaluated at `t_end`.
//! * `time_to_within_2cm_s` — the first time `rho` crosses below `0.02` and
//!   **stays** below until `t_end`, linearly interpolated between the two
//!   bracketing plant-rate samples; `None` if it never happens.
//! * `path_length_m` — polyline sum over plant-rate samples:
//!   `sum(hypot(dx, dy))` between consecutive 1 ms states (no trapezoid
//!   smoothing).
//! * `wheel_limit_time_s` — total time either wheel command is saturated,
//!   i.e. `|w_pre_clamp| >= wmax` for either wheel at a controller tick;
//!   each saturated tick contributes its full 10 ms hold interval, clipped
//!   at `t_end`.
//! * `final_heading_rad` — `theta` at `t_end`, unwrapped (as integrated).

use crate::{DiscreteBlock, Dynamics, Params, Recorder, Rk4, RunReport, Scenario};
use core::f64::consts::PI;

/// Wheel radius `r` in metres.
pub const WHEEL_RADIUS_M: f64 = 0.05;
/// Wheel base (track width) `L` in metres.
pub const WHEEL_BASE_M: f64 = 0.30;
/// Plant integration step (seconds). Exactly `1e-3`.
pub const PLANT_DT_S: f64 = 1e-3;
/// Controller period in plant steps (zero-order hold every 10 ms).
pub const CONTROL_PERIOD_STEPS: usize = 10;
/// Convergence threshold for `time_to_within_2cm_s` (metres).
pub const WITHIN_THRESHOLD_M: f64 = 0.02;

/// Wrap an angle into the half-open interval `(-pi, pi]`.
///
/// Implemented with `libm::floor` only (determinism rule):
/// `wrap(a) = a + 2*pi*floor((pi - a) / (2*pi))`.
pub fn wrap_angle(a: f64) -> f64 {
    let two_pi = 2.0 * PI;
    a + two_pi * libm::floor((PI - a) / two_pi)
}

/// Differential-drive kinematic plant. States `[x, y, theta]`, inputs
/// `[wL, wR]` (already-clamped wheel angular speeds, rad/s).
#[derive(Debug, Default, Clone, Copy)]
pub struct DiffDrivePlant;

impl Dynamics for DiffDrivePlant {
    fn n_states(&self) -> usize {
        3
    }

    fn deriv(&self, _t: f64, x: &[f64], u: &[f64], dx: &mut [f64]) {
        let theta = x[2];
        let (w_l, w_r) = (u[0], u[1]);
        let v_a = WHEEL_RADIUS_M * (w_r + w_l) / 2.0;
        let omega_a = WHEEL_RADIUS_M * (w_r - w_l) / WHEEL_BASE_M;
        dx[0] = v_a * libm::cos(theta);
        dx[1] = v_a * libm::sin(theta);
        dx[2] = omega_a;
    }
}

/// Discrete go-to-goal controller (see module docs for the control law).
///
/// Inputs: `[x, y, theta]`. Outputs: `[wL_cmd, wR_cmd, saturated]` where
/// `wL_cmd` / `wR_cmd` are the independently clamped wheel commands and
/// `saturated` is `1.0` when either pre-clamp wheel command had
/// `|w| >= wmax`, else `0.0`.
///
/// Parameter paths (with their defaults, used when a path is absent):
/// `controller.Kv` (0.8), `controller.Kw` (3.0), `controller.vmax` (0.5),
/// `controller.wmax` (12.0), `controller.xg` (2.0), `controller.yg` (1.5).
#[derive(Debug, Default, Clone, Copy)]
pub struct GoToGoalController;

impl DiscreteBlock for GoToGoalController {
    fn step(&mut self, _t: f64, inputs: &[f64], outputs: &mut [f64], p: &Params) {
        let kv = p.get("controller.Kv").unwrap_or(0.8);
        let kw = p.get("controller.Kw").unwrap_or(3.0);
        let vmax = p.get("controller.vmax").unwrap_or(0.5);
        let wmax = p.get("controller.wmax").unwrap_or(12.0);
        let xg = p.get("controller.xg").unwrap_or(2.0);
        let yg = p.get("controller.yg").unwrap_or(1.5);

        let (x, y, theta) = (inputs[0], inputs[1], inputs[2]);
        let dx = xg - x;
        let dy = yg - y;
        let rho = libm::hypot(dx, dy);
        let alpha = wrap_angle(libm::atan2(dy, dx) - theta);
        let v = (kv * rho).min(vmax).max(0.0);
        let omega = kw * libm::tanh(rho / 0.05) * alpha;

        let w_r = (2.0 * v + omega * WHEEL_BASE_M) / (2.0 * WHEEL_RADIUS_M);
        let w_l = (2.0 * v - omega * WHEEL_BASE_M) / (2.0 * WHEEL_RADIUS_M);
        let saturated = libm::fabs(w_r) >= wmax || libm::fabs(w_l) >= wmax;

        // Redline RL-015: clamp each wheel independently to [-wmax, wmax].
        outputs[0] = w_l.min(wmax).max(-wmax);
        outputs[1] = w_r.min(wmax).max(-wmax);
        outputs[2] = if saturated { 1.0 } else { 0.0 };
    }
}

/// Base (default) parameter set for the reference robot.
pub fn default_params() -> Params {
    let mut p = Params::default();
    p.set("controller.Kv", 0.8);
    p.set("controller.Kw", 3.0);
    p.set("controller.vmax", 0.5);
    p.set("controller.wmax", 12.0);
    p.set("controller.xg", 2.0);
    p.set("controller.yg", 1.5);
    p
}

/// The four acceptance scenarios TC-1..TC-4 (all `t_end = 15 s`).
pub fn reference_scenarios() -> Vec<Scenario> {
    vec![
        Scenario {
            name: "tc1_nominal".to_string(),
            t_end_s: 15.0,
            overrides: vec![],
        },
        Scenario {
            name: "tc2_goal_behind".to_string(),
            t_end_s: 15.0,
            overrides: vec![
                ("controller.xg".to_string(), -1.5),
                ("controller.yg".to_string(), -1.0),
            ],
        },
        Scenario {
            name: "tc3_weak_motors".to_string(),
            t_end_s: 15.0,
            overrides: vec![("controller.wmax".to_string(), 4.0)],
        },
        Scenario {
            name: "tc4_low_turn_gain".to_string(),
            t_end_s: 15.0,
            overrides: vec![("controller.Kw".to_string(), 1.0)],
        },
    ]
}

/// Run one scenario and return its metric report plus the full-rate traces.
///
/// Engine: the plant integrates with [`Rk4`] at `dt = 1 ms`; the controller
/// runs zero-order-hold every 10 ms (every 10th plant step), starting at
/// `t = 0` *before* the first plant step. The loop uses an integer step
/// counter (`t = i as f64 * dt`). Scenario overrides are applied to a clone
/// of the base parameters; the base set is never mutated.
///
/// Recorded signals (full rate, in this exact order): `x`, `y`, `theta`,
/// `wL_cmd`, `wR_cmd`, `rho`. Plant states are sampled every plant step;
/// command signals are recorded at their held value each plant step.
pub fn run_scenario(s: &Scenario) -> (RunReport, Recorder) {
    let base = default_params();
    let mut p = base.clone();
    for (path, value) in &s.overrides {
        p.set(path, *value);
    }

    let xg = p.get("controller.xg").unwrap_or(2.0);
    let yg = p.get("controller.yg").unwrap_or(1.5);

    let plant = DiffDrivePlant;
    let mut controller = GoToGoalController;
    let rk4 = Rk4;
    let dt = PLANT_DT_S;
    let ctrl_dt = dt * CONTROL_PERIOD_STEPS as f64;
    let n_steps = libm::floor(s.t_end_s / dt + 0.5) as usize;

    let mut x = [0.0_f64, 0.0_f64, PI / 2.0];
    let mut held = [0.0_f64; 3];
    let mut rec = Recorder::new();
    let mut wheel_limit_time_s = 0.0_f64;

    let record = |rec: &mut Recorder, t: f64, x: &[f64; 3], held: &[f64; 3]| {
        let rho = libm::hypot(xg - x[0], yg - x[1]);
        rec.push("x", t, x[0]);
        rec.push("y", t, x[1]);
        rec.push("theta", t, x[2]);
        rec.push("wL_cmd", t, held[0]);
        rec.push("wR_cmd", t, held[1]);
        rec.push("rho", t, rho);
    };

    for i in 0..n_steps {
        let t = i as f64 * dt;
        if i % CONTROL_PERIOD_STEPS == 0 {
            controller.step(t, &x, &mut held, &p);
            if held[2] > 0.5 {
                wheel_limit_time_s += ctrl_dt.min(s.t_end_s - t);
            }
        }
        record(&mut rec, t, &x, &held);
        rk4.step(&plant, t, dt, &mut x, &held[0..2]);
    }
    let t_end = n_steps as f64 * dt;
    record(&mut rec, t_end, &x, &held);

    let final_error_m = libm::hypot(xg - x[0], yg - x[1]);
    let final_heading_rad = x[2];
    let path_length_m = path_length(rec.trace("x").unwrap_or(&[]), rec.trace("y").unwrap_or(&[]));
    let time_to_within_2cm_s =
        time_to_within(rec.trace("rho").unwrap_or(&[]), WITHIN_THRESHOLD_M);

    let digest = rec.digest();
    let report = RunReport {
        scenario: s.name.clone(),
        final_error_m,
        time_to_within_2cm_s,
        path_length_m,
        wheel_limit_time_s,
        final_heading_rad,
        digest,
    };
    (report, rec)
}

/// Polyline path length over consecutive plant-rate samples.
fn path_length(xs: &[(f64, f64)], ys: &[(f64, f64)]) -> f64 {
    let mut total = 0.0_f64;
    for (pair_x, pair_y) in xs.windows(2).zip(ys.windows(2)) {
        let dx = pair_x[1].1 - pair_x[0].1;
        let dy = pair_y[1].1 - pair_y[0].1;
        total += libm::hypot(dx, dy);
    }
    total
}

/// First time `rho` drops below `thresh` and stays below until the end,
/// linearly interpolated between the bracketing samples. `None` if never.
fn time_to_within(rho: &[(f64, f64)], thresh: f64) -> Option<f64> {
    let mut last_at_or_above: Option<usize> = None;
    for (i, &(_, r)) in rho.iter().enumerate() {
        if r >= thresh {
            last_at_or_above = Some(i);
        }
    }
    match last_at_or_above {
        None => rho.first().map(|&(t, _)| t),
        Some(i) if i + 1 >= rho.len() => None,
        Some(i) => {
            let (t0, r0) = rho[i];
            let (t1, r1) = rho[i + 1];
            let frac = (r0 - thresh) / (r0 - r1);
            Some(t0 + frac * (t1 - t0))
        }
    }
}
