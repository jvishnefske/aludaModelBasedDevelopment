//! End-to-end tests of the payload build driver: generate + build the
//! `default` set with the real cargo (these tests run under
//! `nix develop -c cargo test`, so cargo is on PATH), then load the image
//! through `wasm-host` with the emitted `binding.bin` and check rung C3
//! bit-identity against the host-side `aluda_robot_core::controller_step`,
//! the `mw.channels` section, and cross-directory reproducibility.
#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

use std::path::{Path, PathBuf};
use std::sync::OnceLock;

use aluda_codegen_wasm::{BuiltSet, build_set};
use aluda_lower::payload_gen::{ParamSet, parameter_sets};
use middleware::Key;
use middleware::loader::binding::Binding;
use middleware::wasm_abi::channels::{DataKind, Direction};
use wasm_host::{AbiError, Compiled, Device, Limits, Payload, Pull};

/// A scratch directory under the workspace target dir (fresh per name).
fn scratch(name: &str) -> PathBuf {
    let dir = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../target/aluda-test-payloads")
        .join(name);
    if dir.exists() {
        std::fs::remove_dir_all(&dir).unwrap();
    }
    dir
}

fn default_set() -> ParamSet {
    parameter_sets()[0]
}

/// The `default` image, built once and shared by the loading tests.
fn built_default() -> &'static BuiltSet {
    static BUILT: OnceLock<BuiltSet> = OnceLock::new();
    BUILT.get_or_init(|| build_set(&default_set(), &scratch("shared")).unwrap())
}

/// Capture-only device: records every publish.
#[derive(Default)]
struct Board {
    published: Vec<(String, Vec<u8>)>,
}

impl Device for Board {
    fn log(&mut self, _: &str) {}
    fn publish(&mut self, key: Key<'_>, data: &[u8]) -> Result<(), AbiError> {
        self.published
            .push((key.as_str().to_string(), data.to_vec()));
        Ok(())
    }
    fn now_ms(&mut self) -> u32 {
        0
    }
    fn gpio_output(&mut self, _: u8) -> Result<(), AbiError> {
        Ok(())
    }
    fn gpio_input(&mut self, _: u8, _: Pull) -> Result<(), AbiError> {
        Ok(())
    }
    fn gpio_write(&mut self, _: u8, _: bool) -> Result<(), AbiError> {
        Ok(())
    }
    fn gpio_read(&mut self, _: u8) -> Result<bool, AbiError> {
        Ok(false)
    }
}

fn load(built: &BuiltSet) -> Payload<Board> {
    let wasm = std::fs::read(&built.wasm).unwrap();
    let binding_bytes = std::fs::read(&built.binding).unwrap();
    let binding = Binding::decode(&binding_bytes).unwrap();
    let compiled = Compiled::new(&wasm, Limits::default()).unwrap();
    Payload::instantiate_bound(compiled, Board::default(), Some(&binding)).unwrap()
}

fn le_f64s(values: &[f64]) -> Vec<u8> {
    values.iter().flat_map(|v| v.to_le_bytes()).collect()
}

#[test]
fn payload_builds_and_loads() {
    let built = built_default();
    let mut p = load(built);

    // goal(2.0, 1.5) then pose(0, 0, pi/2): exactly one wheels publish,
    // bit-equal to the host-side controller_step (rung C3).
    let goal = [2.0f64, 1.5];
    let pose = [0.0f64, 0.0, std::f64::consts::FRAC_PI_2];
    assert!(
        p.deliver(Key::from_static("robot/goal"), &le_f64s(&goal))
            .unwrap()
    );
    assert!(p.device().published.is_empty(), "goal alone must not drive");
    assert!(
        p.deliver(Key::from_static("robot/pose"), &le_f64s(&pose))
            .unwrap()
    );
    let published = p.device().published.clone();
    assert_eq!(published.len(), 1, "exactly one wheels publish per pose");
    let (key, bytes) = &published[0];
    assert_eq!(key, "robot/wheels");
    let want = aluda_robot_core::controller_step(pose, goal, &default_set().params);
    assert_eq!(bytes, &le_f64s(&[want.w_r, want.w_l]), "C3 bit-identity");

    // RL-011 zero-before-goal: a fresh instance commands (0.0, 0.0) bits
    // for a pose that arrives before any goal.
    let mut fresh = load(built);
    assert!(
        fresh
            .deliver(Key::from_static("robot/pose"), &le_f64s(&pose))
            .unwrap()
    );
    let published = fresh.device().published.clone();
    assert_eq!(published.len(), 1);
    assert_eq!(published[0].0, "robot/wheels");
    assert_eq!(published[0].1, le_f64s(&[0.0, 0.0]));

    // Wrong-length messages are ignored: no new publish.
    assert!(
        fresh
            .deliver(Key::from_static("robot/pose"), b"short")
            .unwrap()
    );
    assert_eq!(fresh.device().published.len(), 1);
}

#[test]
fn payload_mw_channels_section() {
    let built = built_default();
    let wasm = std::fs::read(&built.wasm).unwrap();
    // `Compiled::new` decodes the image's `mw.channels` custom section
    // (middleware's `wasm_abi::channels::SECTION`).
    let compiled = Compiled::new(&wasm, Limits::default()).unwrap();
    let decls = compiled.channels();
    let got: Vec<_> = decls
        .iter()
        .map(|c| (c.name.as_str(), c.dir, c.kind, c.required()))
        .collect();
    assert_eq!(
        got,
        [
            ("pose", Direction::In, DataKind::Bytes, true),
            ("goal", Direction::In, DataKind::Bytes, true),
            ("wheels", Direction::Out, DataKind::Bytes, true),
        ]
    );
}

#[test]
fn payload_build_is_reproducible() {
    // Two builds of the same set in two DIFFERENT scratch directories:
    // the metadata wrapper + remapping must make the images byte-equal.
    let a = build_set(&default_set(), &scratch("repro-a")).unwrap();
    let b = build_set(&default_set(), &scratch("repro-b")).unwrap();
    let wasm_a = std::fs::read(&a.wasm).unwrap();
    let wasm_b = std::fs::read(&b.wasm).unwrap();
    assert_eq!(a.wasm_sha256, b.wasm_sha256);
    assert_eq!(
        wasm_a,
        wasm_b,
        "payload.wasm differs between {} and {}",
        a.wasm.display(),
        b.wasm.display()
    );
}
