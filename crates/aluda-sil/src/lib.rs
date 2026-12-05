//! Software-in-the-loop (SIL) harness: the real `payload.wasm` in the
//! loop against the `aluda-sim` plant, lock-step, at rung C3
//! bit-identity.
//!
//! [`run_scenario_sil`] runs the exact scenario engine of
//! [`aluda_sim::robot::run_scenario`] — the two share one loop,
//! [`aluda_sim::robot::run_scenario_with`] — but every controller sample
//! is served by a built payload image loaded through `wasm-host`:
//!
//! 1. the goal is delivered ONCE on `robot/goal` before the first pose
//!    (the goal is a scenario input, RL-011);
//! 2. at each controller sample `t_k = k * Ts` the plant pose goes in on
//!    `robot/pose` and the payload must answer with EXACTLY one
//!    `robot/wheels` publish (zero or more than one is an error);
//! 3. the same sample is also evaluated host-side with
//!    [`aluda_robot_core::controller_step`], and the `w_r`/`w_l` bit
//!    patterns are compared payload-vs-host **per tick from tick 0** —
//!    the rung C3 check, which localizes any divergence to the first
//!    differing sample.
//!
//! The recorder and metrics use the host reference [`aluda_robot_core::CtrlOutput`] for
//! `v`, `omega` and the `saturated` flag (`n_lim`): the payload publishes
//! only `w_r`/`w_l`, and the per-tick bit-identity assertion is what
//! makes that substitution sound — if the payload ever disagreed, the run
//! would have failed before the substituted values could matter. The
//! wheel commands that drive the plant are the payload's own bytes.
//!
//! # Fuel (RL-019)
//!
//! Every call into the payload is metered. After a run the harness reads
//! [`FuelStats`]: a run whose most expensive single call exceeds
//! [`FUEL_BUDGET`] (1,000,000 units — the per-call budget) fails; one
//! above [`FUEL_WARN`] (half the budget) warns on stderr. The stats are
//! part of [`SilRun`] so callers can report the numbers.
//!
//! # Image resolution
//!
//! Scenarios map to the parameter sets baked into the three reference
//! images ([`param_set_for`]): TC-1/TC-2 → `default`, TC-3 → `wmax4`,
//! TC-4 → `kw1`. [`ensure_images`] honours `ALUDA_SIL_WASM=<dir>` (a
//! prebuilt `aluda build -o` output root); when unset it builds all sets
//! via [`aluda_codegen_wasm::build_all`].

use std::fmt;
use std::path::{Path, PathBuf};

use aluda_codegen_wasm::BuildError;
use aluda_lower::payload_gen::{ParamSet, parameter_sets};
use aluda_robot_core::CtrlParams;
use aluda_sim::robot::{
    CONTROL_PERIOD_STEPS, DEFAULT_GOAL, GoToGoalController, default_params, run_scenario_with,
};
use aluda_sim::{DiscreteBlock, Params, Recorder, RunReport, Scenario};
use middleware::Key;
use middleware::loader::binding::Binding;
use wasm_host::{AbiError, Compiled, Device, FuelStats, Limits, LoadError, Payload, Pull, Trap};

/// Per-call fuel budget (RL-019): a run whose most expensive single call
/// exceeds this fails. Equals the host's per-call metering budget
/// (`middleware::wasm_abi::FUEL_PER_CALL`).
pub const FUEL_BUDGET: u64 = 1_000_000;

/// Warning threshold: half of [`FUEL_BUDGET`]. A run above this (but
/// within budget) warns on stderr.
pub const FUEL_WARN: u64 = 500_000;

/// Controller period in milliseconds (`Ts`): [`CONTROL_PERIOD_STEPS`]
/// plant steps of exactly 1 ms each.
const TS_MS: u32 = CONTROL_PERIOD_STEPS as u32;

/// Why a SIL run failed.
#[derive(Debug)]
pub enum SilError {
    /// An I/O error, with the path involved.
    Io(PathBuf, std::io::Error),
    /// The image's `binding.bin` did not decode.
    Binding(String),
    /// `wasm-host` refused to compile or instantiate the image.
    Load(LoadError),
    /// The payload trapped during a delivery.
    Trap(Trap),
    /// A delivery was not routed to the payload (missing subscription:
    /// the image/binding does not serve the named key).
    NotDelivered {
        /// The middleware key that found no subscriber.
        key: &'static str,
    },
    /// The goal delivery alone drove the wheels (it must not).
    GoalDrove {
        /// How many publishes the goal delivery produced.
        published: usize,
    },
    /// A pose did not produce exactly one publish.
    WheelsPublish {
        /// Controller-sample time of the pose (ms).
        t_ms: u32,
        /// How many publishes the pose produced.
        got: usize,
    },
    /// The pose's single publish was not a 16-byte `robot/wheels` message.
    WheelsMessage {
        /// Controller-sample time of the pose (ms).
        t_ms: u32,
        /// The key actually published on.
        key: String,
        /// The published message length in bytes.
        len: usize,
    },
    /// Rung C3 violation: a wheel command's bit pattern differed from the
    /// host reference at one controller sample.
    Divergence {
        /// Controller sample index `k` (the first differing sample).
        k: u32,
        /// Its sample time `t_k` in milliseconds.
        t_ms: u32,
        /// Which wheel diverged (`"w_r"` or `"w_l"`).
        wheel: &'static str,
        /// The payload's `f64` bit pattern.
        payload_bits: u64,
        /// The host reference's `f64` bit pattern.
        host_bits: u64,
    },
    /// A single call into the payload used more than [`FUEL_BUDGET`].
    FuelExceeded {
        /// The most fuel any single call used.
        max_call: u64,
    },
    /// No reference image bakes the scenario's resolved parameters.
    NoParamSet {
        /// The scenario name.
        scenario: String,
    },
    /// The resolved image directory has no `payload.wasm`.
    MissingImage(PathBuf),
    /// Building the images with `aluda-codegen-wasm` failed.
    Build(BuildError),
}

impl fmt::Display for SilError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            SilError::Io(path, e) => write!(f, "{}: {e}", path.display()),
            SilError::Binding(msg) => write!(f, "binding.bin: {msg}"),
            SilError::Load(e) => write!(f, "payload load: {e}"),
            SilError::Trap(e) => write!(f, "payload trap: {e}"),
            SilError::NotDelivered { key } => {
                write!(f, "delivery on {key} found no subscriber in the payload")
            }
            SilError::GoalDrove { published } => write!(
                f,
                "goal delivery alone produced {published} publish(es); it must produce none"
            ),
            SilError::WheelsPublish { t_ms, got } => write!(
                f,
                "pose at t={t_ms} ms produced {got} publishes; exactly one robot/wheels required"
            ),
            SilError::WheelsMessage { t_ms, key, len } => write!(
                f,
                "pose at t={t_ms} ms published {len} bytes on {key}; \
                 expected 16 bytes on robot/wheels"
            ),
            SilError::Divergence {
                k,
                t_ms,
                wheel,
                payload_bits,
                host_bits,
            } => write!(
                f,
                "rung C3 divergence at sample k={k} (t={t_ms} ms): {wheel} payload bits \
                 0x{payload_bits:016x} != host bits 0x{host_bits:016x}"
            ),
            SilError::FuelExceeded { max_call } => write!(
                f,
                "fuel budget exceeded: max_call {max_call} > {FUEL_BUDGET} (RL-019)"
            ),
            SilError::NoParamSet { scenario } => write!(
                f,
                "scenario {scenario}: no reference image bakes its resolved parameters"
            ),
            SilError::MissingImage(dir) => write!(
                f,
                "{}: no payload.wasm (build images or point ALUDA_SIL_WASM at a build)",
                dir.display()
            ),
            SilError::Build(e) => write!(f, "image build: {e}"),
        }
    }
}

impl std::error::Error for SilError {}

/// Capture device for the SIL plant side: records every publish, serves a
/// settable millisecond clock, and refuses peripherals (`gpio` and
/// everything defaulted in [`Device`]) — the reference payload must not
/// touch any.
#[derive(Debug, Default)]
pub struct PlantDevice {
    /// The clock [`Device::now_ms`] serves; the harness sets it to `t_k`
    /// before each delivery.
    pub now_ms: u32,
    /// Every publish since the last clear, as `(key, bytes)`.
    pub published: Vec<(String, Vec<u8>)>,
}

impl Device for PlantDevice {
    fn log(&mut self, _line: &str) {}

    fn publish(&mut self, key: Key<'_>, data: &[u8]) -> Result<(), AbiError> {
        self.published
            .push((key.as_str().to_string(), data.to_vec()));
        Ok(())
    }

    fn now_ms(&mut self) -> u32 {
        self.now_ms
    }

    fn gpio_output(&mut self, _pin: u8) -> Result<(), AbiError> {
        Err(AbiError::Unsupported)
    }

    fn gpio_input(&mut self, _pin: u8, _pull: Pull) -> Result<(), AbiError> {
        Err(AbiError::Unsupported)
    }

    fn gpio_write(&mut self, _pin: u8, _high: bool) -> Result<(), AbiError> {
        Err(AbiError::Unsupported)
    }

    fn gpio_read(&mut self, _pin: u8) -> Result<bool, AbiError> {
        Err(AbiError::Unsupported)
    }
}

/// `f64` slice to little-endian bytes (the channel wire format).
fn le_f64s(values: &[f64]) -> Vec<u8> {
    values.iter().flat_map(|v| v.to_le_bytes()).collect()
}

/// `f64` from 8 little-endian bytes at `at` (caller checks the length).
fn f64_at(bytes: &[u8], at: usize) -> f64 {
    let mut b = [0u8; 8];
    b.copy_from_slice(&bytes[at..at + 8]);
    f64::from_le_bytes(b)
}

/// One loaded payload image plus its capture device: the SIL counterpart
/// of the embedded runtime, driven message-by-message.
pub struct SilSession {
    payload: Payload<PlantDevice>,
}

impl SilSession {
    /// Loads `payload.wasm` + `binding.bin` from an image directory (the
    /// `aluda build` per-set layout) through
    /// [`Payload::instantiate_bound`].
    ///
    /// # Errors
    ///
    /// [`SilError::Io`] reading the artifacts, [`SilError::Binding`] on a
    /// bad binding record, [`SilError::Load`] from `wasm-host`.
    pub fn open(image_dir: &Path) -> Result<Self, SilError> {
        let read = |name: &str| -> Result<Vec<u8>, SilError> {
            let path = image_dir.join(name);
            std::fs::read(&path).map_err(|e| SilError::Io(path, e))
        };
        let wasm = read("payload.wasm")?;
        let binding_bytes = read("binding.bin")?;
        let binding =
            Binding::decode(&binding_bytes).map_err(|e| SilError::Binding(format!("{e:?}")))?;
        let compiled = Compiled::new(&wasm, Limits::default()).map_err(SilError::Load)?;
        let payload = Payload::instantiate_bound(compiled, PlantDevice::default(), Some(&binding))
            .map_err(SilError::Load)?;
        Ok(SilSession { payload })
    }

    /// Delivers the goal on `robot/goal` (once, before the first pose).
    /// The goal alone must not drive the wheels.
    ///
    /// # Errors
    ///
    /// [`SilError::Trap`], [`SilError::NotDelivered`], or
    /// [`SilError::GoalDrove`] if the goal produced any publish.
    pub fn deliver_goal(&mut self, goal: [f64; 2]) -> Result<(), SilError> {
        self.payload.device().published.clear();
        let delivered = self
            .payload
            .deliver(Key::from_static("robot/goal"), &le_f64s(&goal))
            .map_err(SilError::Trap)?;
        if !delivered {
            return Err(SilError::NotDelivered { key: "robot/goal" });
        }
        let published = self.payload.device().published.len();
        if published != 0 {
            return Err(SilError::GoalDrove { published });
        }
        Ok(())
    }

    /// Delivers one pose on `robot/pose` at clock `t_ms` and returns the
    /// commanded `[w_r, w_l]` from the EXACTLY one `robot/wheels` publish
    /// the payload must answer with.
    ///
    /// # Errors
    ///
    /// [`SilError::Trap`], [`SilError::NotDelivered`],
    /// [`SilError::WheelsPublish`] on zero or more than one publish, and
    /// [`SilError::WheelsMessage`] on a wrong key or length.
    pub fn step_pose(&mut self, t_ms: u32, pose: [f64; 3]) -> Result<[f64; 2], SilError> {
        {
            let dev = self.payload.device();
            dev.now_ms = t_ms;
            dev.published.clear();
        }
        let delivered = self
            .payload
            .deliver(Key::from_static("robot/pose"), &le_f64s(&pose))
            .map_err(SilError::Trap)?;
        if !delivered {
            return Err(SilError::NotDelivered { key: "robot/pose" });
        }
        let published = &self.payload.device().published;
        if published.len() != 1 {
            return Err(SilError::WheelsPublish {
                t_ms,
                got: published.len(),
            });
        }
        let (key, bytes) = &published[0];
        if key != "robot/wheels" || bytes.len() != 16 {
            return Err(SilError::WheelsMessage {
                t_ms,
                key: key.clone(),
                len: bytes.len(),
            });
        }
        Ok([f64_at(bytes, 0), f64_at(bytes, 8)])
    }

    /// Fuel accounting over every call made into the payload so far.
    #[must_use]
    pub fn fuel_stats(&self) -> FuelStats {
        self.payload.fuel_stats()
    }
}

/// [`DiscreteBlock`] adapter that serves each controller sample from the
/// payload while checking rung C3 bit-identity against the host
/// reference.
///
/// [`DiscreteBlock::step`] cannot fail, so the first error is latched in
/// `error` and later samples fall back to the host reference outputs
/// (which keeps the engine well-defined until [`run_scenario_sil`]
/// surfaces the error).
struct SilBlock<'a> {
    session: &'a mut SilSession,
    host: GoToGoalController,
    /// Controller sample counter `k` (`t_k = k * Ts`).
    k: u32,
    error: Option<SilError>,
}

impl DiscreteBlock for SilBlock<'_> {
    fn step(&mut self, t: f64, inputs: &[f64], outputs: &mut [f64], p: &Params) {
        // Host reference first: `[v, omega, w_r, w_l, saturated]`. The
        // recorder/metrics take v/omega/saturated from here (see the
        // crate docs for why the bit-identity check makes that sound).
        self.host.step(t, inputs, outputs, p);
        let k = self.k;
        self.k += 1;
        if self.error.is_some() {
            return;
        }
        let t_ms = k * TS_MS;
        let pose = [inputs[0], inputs[1], inputs[2]];
        match self.session.step_pose(t_ms, pose) {
            Ok(wheels) => {
                // Rung C3, per tick from tick 0: the payload's wheel
                // command bit patterns must equal the host reference's.
                for (wheel, got, want) in [
                    ("w_r", wheels[0], outputs[2]),
                    ("w_l", wheels[1], outputs[3]),
                ] {
                    if got.to_bits() != want.to_bits() {
                        self.error = Some(SilError::Divergence {
                            k,
                            t_ms,
                            wheel,
                            payload_bits: got.to_bits(),
                            host_bits: want.to_bits(),
                        });
                        return;
                    }
                }
                // The payload's own commands drive the plant.
                outputs[2] = wheels[0];
                outputs[3] = wheels[1];
            }
            Err(e) => self.error = Some(e),
        }
    }
}

/// Everything one SIL run produced.
#[derive(Debug)]
pub struct SilRun {
    /// The metric report, computed identically to
    /// [`aluda_sim::robot::run_scenario`].
    pub report: RunReport,
    /// The full-rate traces.
    pub recorder: Recorder,
    /// Fuel accounting over every call into the payload (RL-019).
    pub fuel: FuelStats,
}

/// Runs one scenario with the payload image at `image_dir` in the loop.
///
/// Same engine as [`aluda_sim::robot::run_scenario`] (shared via
/// [`run_scenario_with`]): RK4 plant at `dt_p = 1 ms`, ZOH controller at
/// `t_k = k * Ts` for `k = 0..`, integer step counter. The goal is
/// delivered once before the first pose; every controller sample is
/// bit-compared payload-vs-host (rung C3) — see the crate docs.
///
/// # Errors
///
/// Any [`SilError`]; notably [`SilError::Divergence`] naming the first
/// differing sample, and [`SilError::FuelExceeded`] when a single call
/// used more than [`FUEL_BUDGET`].
pub fn run_scenario_sil(s: &Scenario, image_dir: &Path) -> Result<SilRun, SilError> {
    let mut session = SilSession::open(image_dir)?;
    let (xg, yg) = s.goal.unwrap_or(DEFAULT_GOAL);
    session.deliver_goal([xg, yg])?;

    let mut block = SilBlock {
        session: &mut session,
        host: GoToGoalController,
        k: 0,
        error: None,
    };
    let (report, recorder) = run_scenario_with(s, &mut block);
    let error = block.error.take();
    drop(block);
    if let Some(e) = error {
        return Err(e);
    }

    let fuel = session.fuel_stats();
    if fuel.max_call > FUEL_BUDGET {
        return Err(SilError::FuelExceeded {
            max_call: fuel.max_call,
        });
    }
    if fuel.max_call > FUEL_WARN {
        eprintln!(
            "warning: {}: payload max_call fuel {} exceeds {} (budget {}; RL-019)",
            s.name, fuel.max_call, FUEL_WARN, FUEL_BUDGET
        );
    }
    Ok(SilRun {
        report,
        recorder,
        fuel,
    })
}

/// The scenario's resolved [`CtrlParams`] (base parameters plus
/// overrides, same path resolution as [`GoToGoalController`]).
fn ctrl_params_for(s: &Scenario) -> Option<CtrlParams> {
    let mut p = default_params();
    for (path, value) in &s.overrides {
        p.set(path, *value);
    }
    Some(CtrlParams {
        r: p.get("plant.r")?,
        track: p.get("plant.track")?,
        kv: p.get("controller.kv")?,
        kw: p.get("controller.kw")?,
        vmax: p.get("controller.vmax")?,
        wmax: p.get("controller.wmax")?,
        rho_gate: p.get("controller.rho_gate")?,
    })
}

/// The reference parameter set whose baked parameters equal the
/// scenario's resolved ones: TC-1/TC-2 → `default`, TC-3 → `wmax4`,
/// TC-4 → `kw1`. `None` when no image matches (e.g. an unknown override).
#[must_use]
pub fn param_set_for(s: &Scenario) -> Option<ParamSet> {
    let cp = ctrl_params_for(s)?;
    parameter_sets().into_iter().find(|set| set.params == cp)
}

/// The image directory under `root` serving `s` (see [`param_set_for`]).
///
/// # Errors
///
/// [`SilError::NoParamSet`] when no reference set matches, or
/// [`SilError::MissingImage`] when the directory has no `payload.wasm`.
pub fn image_dir_for(root: &Path, s: &Scenario) -> Result<PathBuf, SilError> {
    let set = param_set_for(s).ok_or_else(|| SilError::NoParamSet {
        scenario: s.name.clone(),
    })?;
    let dir = root.join(set.name);
    if dir.join("payload.wasm").is_file() {
        Ok(dir)
    } else {
        Err(SilError::MissingImage(dir))
    }
}

/// Resolves the payload image root: `ALUDA_SIL_WASM=<dir>` (a prebuilt
/// `aluda build -o` output root) when set; otherwise builds all three
/// reference sets into `out_default` via
/// [`aluda_codegen_wasm::build_all`] and returns it.
///
/// # Errors
///
/// [`SilError::Build`] when the build fails.
pub fn ensure_images(out_default: &Path) -> Result<PathBuf, SilError> {
    if let Some(dir) = std::env::var_os("ALUDA_SIL_WASM")
        && !dir.is_empty()
    {
        return Ok(PathBuf::from(dir));
    }
    aluda_codegen_wasm::build_all(out_default).map_err(SilError::Build)?;
    Ok(out_default.to_path_buf())
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]
mod tests {
    use super::*;
    use aluda_sim::robot::reference_scenarios;

    #[test]
    fn param_set_resolution_matches_the_reference_images() {
        let want = [
            ("tc1_nominal", "default"),
            ("tc2_goal_behind", "default"),
            ("tc3_weak_motors", "wmax4"),
            ("tc4_low_turn_gain", "kw1"),
        ];
        for (scenario, set) in want {
            let s = reference_scenarios()
                .into_iter()
                .find(|s| s.name == scenario)
                .unwrap();
            assert_eq!(param_set_for(&s).unwrap().name, set, "{scenario}");
        }
        // An override no image bakes resolves to no set.
        let odd = Scenario {
            name: "odd".into(),
            t_end_s: 1.0,
            goal: None,
            overrides: vec![("controller.kv".into(), 0.123)],
        };
        assert!(param_set_for(&odd).is_none());
    }
}
