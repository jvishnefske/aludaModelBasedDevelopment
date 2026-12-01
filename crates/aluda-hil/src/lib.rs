//! Hardware-in-the-loop (HIL) harness on a `mw-posix-node` (M5): the
//! signed payload image deployed through the product's own tools and the
//! `aluda-sim` plant closing the loop over a real serial link, judged at
//! rung C5 against the §4.2 goldens within the §7.5 HIL tolerances.
//!
//! The rig (one [`rig::Rig`] per run, every path under a scratch run
//! directory):
//!
//! ```text
//!  plant loop (this crate)          socat PTY pair         mw-posix-node
//!  aluda-sim RK4 @ 1 ms  ── robot/pose ──▶ host.pty ═════▶ node.pty ──▶ payload.wasm
//!  wall-clock Ts = 10 ms ◀─ robot/wheels ── host.pty ◀════ node.pty ◀── (wasm-host)
//!                                                             │
//!                 in-process Zenoh listener  ◀── MW_ZENOH_ROUTER (required by the node)
//! ```
//!
//! Deploy is `mwctl` end to end: `key new` (a dev seed in the run dir),
//! `trust claim`, `bind` (the same channel→key map as the committed
//! `binding.bin`), `upload --key --start` (signed commit). The plant
//! loop, metrics subset, HIL-04 statistics and the C5 verdict are in
//! [`plant`] and [`verdict`]; the HIL-12 evidence record in [`evidence`].
//!
//! Not measurable on this rig (documented, not faked): payload **fuel**
//! (RL-019 metering lives inside `wasm-host`; the node does not report it
//! over the serial protocol — SIL covers it) and the trace digest / rung
//! C3 bit-identity (SIL's job).

use std::fmt;
use std::path::{Path, PathBuf};

use middleware::loader::sha256::ImageHash;
use middleware::serial::frame::FrameError;

pub mod evidence;
pub mod plant;
pub mod rig;
pub mod serial;
pub mod verdict;

pub use evidence::ImageFacts;
pub use plant::{HilMetrics, HilStats, PlantRun, run_plant};
pub use rig::{MiddlewareTools, Rig};
pub use verdict::{C5_HIL, Golden, Tolerances, Verdict, judge, load_golden};

/// Why a HIL run failed.
#[derive(Debug)]
pub enum HilError {
    /// Filesystem error with the path involved.
    Io(PathBuf, std::io::Error),
    /// Read/write on the serial link failed.
    LinkIo(std::io::Error),
    /// The serial link closed (the PTY went away mid-run).
    LinkClosed,
    /// A frame could not be encoded.
    Frame(FrameError),
    /// A child process could not be spawned.
    Spawn(&'static str, String),
    /// An `mwctl` step failed; its full output is attached.
    Mwctl {
        /// The arguments of the failed invocation.
        args: String,
        /// The exit status.
        status: String,
        /// Captured stdout+stderr plus the node log tail.
        output: String,
    },
    /// A deploy step did not reach its expected state.
    Deploy(String),
    /// The in-process Zenoh listener failed.
    Zenoh(String),
    /// Building the middleware binaries failed.
    Build(String),
    /// A required tool/checkout is missing.
    MissingTool(PathBuf, String),
    /// Resolving or building the payload images failed.
    Sil(aluda_sil::SilError),
    /// No reference scenario with that name.
    UnknownScenario(String),
    /// The goal publication alone drove the wheels (RL-011).
    GoalDrove(usize),
    /// The golden file could not be read.
    Golden(String),
}

impl fmt::Display for HilError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            HilError::Io(path, e) => write!(f, "{}: {e}", path.display()),
            HilError::LinkIo(e) => write!(f, "serial link: {e}"),
            HilError::LinkClosed => write!(f, "serial link closed"),
            HilError::Frame(e) => write!(f, "frame encode: {e:?}"),
            HilError::Spawn(name, e) => write!(f, "spawn {name}: {e}"),
            HilError::Mwctl {
                args,
                status,
                output,
            } => write!(f, "mwctl {args} failed ({status}):\n{output}"),
            HilError::Deploy(msg) => write!(f, "deploy: {msg}"),
            HilError::Zenoh(msg) => write!(f, "zenoh listener: {msg}"),
            HilError::Build(msg) => write!(f, "middleware build: {msg}"),
            HilError::MissingTool(path, what) => {
                write!(f, "{}: missing {what}", path.display())
            }
            HilError::Sil(e) => write!(f, "image: {e}"),
            HilError::UnknownScenario(name) => write!(f, "unknown scenario {name:?}"),
            HilError::GoalDrove(n) => write!(
                f,
                "the goal delivery alone produced {n} wheels publication(s); it must produce none"
            ),
            HilError::Golden(msg) => write!(f, "golden: {msg}"),
        }
    }
}

impl std::error::Error for HilError {}

impl From<aluda_sil::SilError> for HilError {
    fn from(e: aluda_sil::SilError) -> Self {
        HilError::Sil(e)
    }
}

/// The workspace root (this crate lives at `crates/aluda-hil`).
#[must_use]
pub fn workspace_root() -> PathBuf {
    let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
    root.canonicalize().unwrap_or(root)
}

/// Everything one end-to-end HIL run produced.
#[derive(Debug)]
pub struct HilOutcome {
    /// The scenario run.
    pub scenario: String,
    /// The resolved image.
    pub image: ImageFacts,
    /// The plant run (metrics, HIL-04 stats, traces).
    pub run: PlantRun,
    /// Golden values judged against.
    pub golden: Golden,
    /// The per-metric and overall verdict.
    pub verdict: Verdict,
    /// Where the evidence record was written (run dir copy, target copy).
    pub evidence_paths: [PathBuf; 2],
    /// The run directory (kept only when `keep` was set).
    pub run_dir: PathBuf,
}

/// Runs one scenario end to end: resolve/build the image, deploy it on a
/// fresh rig, run the wall-clock plant loop, judge at C5, and write the
/// HIL-12 evidence record.
///
/// `images`: a prebuilt `aluda build -o` root; `None` resolves like
/// `aluda-sil` (`ALUDA_SIL_WASM`, else build into
/// `target/aluda-hil/images`). `keep` preserves the run directory.
///
/// # Errors
///
/// Any [`HilError`]. The rig is torn down (children killed, run dir
/// removed unless `keep`) on both paths.
pub fn run_hil(
    scenario: &str,
    images: Option<&Path>,
    keep: bool,
) -> Result<HilOutcome, HilError> {
    let s = aluda_sim::robot::reference_scenarios()
        .into_iter()
        .find(|s| s.name == scenario)
        .ok_or_else(|| HilError::UnknownScenario(scenario.to_string()))?;

    let root = workspace_root();
    let images_root = match images {
        Some(dir) => dir.to_path_buf(),
        None => aluda_sil::ensure_images(&root.join("target/aluda-hil/images"))?,
    };
    let image_dir = aluda_sil::image_dir_for(&images_root, &s)?;
    let set = aluda_sil::param_set_for(&s)
        .map(|set| set.name.to_string())
        .unwrap_or_default();
    let wasm_path = image_dir.join("payload.wasm");
    let wasm = std::fs::read(&wasm_path).map_err(|e| HilError::Io(wasm_path.clone(), e))?;
    let image = ImageFacts {
        set,
        dir: image_dir.clone(),
        sha256: hex(&ImageHash::digest(&wasm)),
    };

    let rig = Rig::deploy(&image_dir, keep)?;
    let mut link = serial::PlantLink::open(&rig.host_pty)?;
    let run = run_plant(&mut link, &s)?;

    let golden = load_golden(&root.join("golden/robot.toml"), &s.name)?;
    let verdict = judge(&run.metrics, &golden, &C5_HIL);

    let record = evidence::build(
        &s.name,
        &rig,
        &image,
        &golden,
        &C5_HIL,
        &verdict,
        &run.stats,
    );
    let in_run = rig.run_dir.join(format!("evidence-{}.json", s.name));
    let in_target = root
        .join("target/aluda-hil")
        .join(format!("evidence-{}.json", s.name));
    evidence::write(&in_run, &record)?;
    evidence::write(&in_target, &record)?;

    Ok(HilOutcome {
        scenario: s.name,
        image,
        run,
        golden,
        verdict,
        evidence_paths: [in_run, in_target],
        run_dir: rig.run_dir.clone(),
    })
}

/// Lowercase hex of a digest.
#[must_use]
pub fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}
