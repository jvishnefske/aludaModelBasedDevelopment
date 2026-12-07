//! The `wasm-host` half of an in-process rung: one loaded payload image,
//! driven message by message.
//!
//! **This file is compiled by two crates.** `aluda-sil` owns it as
//! `aluda_sil::session` and `aluda-pil` includes it with
//! `#[path = "../../aluda-sil/src/session.rs"] mod session;`. The two
//! builds differ in one thing and nothing else: which interpreter
//! `wasm-host` was built on (`wasm_host::BACKEND` is `"wasmi"` for C3 and
//! `"micro"` for C4). Sharing the source is the same move as
//! `aluda-robot-core` being one controller compiled into both the
//! simulator and the payload — if the harness were written twice, a rung
//! comparison would be comparing two harnesses.
//!
//! Nothing here names an interpreter, and nothing here may: the only
//! `wasm-host` items used are the ones both backends export.

use std::path::Path;

use aluda_rung::physical::TargetFacts;
use aluda_rung::{ControllerImage, Fuel, RungError};
use middleware::Key;
use middleware::loader::binding::Binding;
use wasm_host::{AbiError, Compiled, Device, Limits, Payload, Pull};

/// Capture device for the plant side: records every publish, serves a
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

/// One loaded payload image plus its capture device: the in-process
/// counterpart of the embedded runtime, driven message by message.
pub struct Session {
    payload: Payload<PlantDevice>,
    image_bytes: u32,
    heap_needed_bytes: u32,
    memory_reach_bytes: u32,
}

impl Session {
    /// Loads `payload.wasm` + `binding.bin` from an image directory (the
    /// `aluda build` per-set layout) under the host's default limits.
    ///
    /// # Errors
    ///
    /// As [`Session::open_for`].
    pub fn open(image_dir: &Path) -> Result<Self, RungError> {
        Session::open_for(image_dir, None)
    }

    /// Loads the image under a **target's** linear-memory cap, through
    /// [`Payload::instantiate_bound`].
    ///
    /// `max_memory_bytes` is a physical model's
    /// [`aluda_rung::physical::PhysicalModel::max_memory_bytes`]: the cap
    /// that target's firmware enforces. `None` is
    /// [`Limits::default`] — a host's two pages, which is what rung C3 has
    /// always used.
    ///
    /// Passing the target's cap is what makes a PIL run more than a second
    /// SIL run: the image is loaded by the product's own runtime under the
    /// limits the real chip gives it, so a module that would not fit fails
    /// here with the runtime's own `LoadError` rather than with arithmetic
    /// this repository invented.
    ///
    /// # Errors
    ///
    /// [`RungError::Io`] reading the artifacts, [`RungError::Binding`] on
    /// a bad binding record, [`RungError::Load`] from `wasm-host` — whose
    /// wording is the backend's own.
    pub fn open_for(image_dir: &Path, max_memory_bytes: Option<u32>) -> Result<Self, RungError> {
        let read = |name: &str| -> Result<Vec<u8>, RungError> {
            let path = image_dir.join(name);
            std::fs::read(&path).map_err(|e| RungError::Io(path, e))
        };
        let wasm = read("payload.wasm")?;
        let binding_bytes = read("binding.bin")?;
        let binding =
            Binding::decode(&binding_bytes).map_err(|e| RungError::Binding(format!("{e:?}")))?;
        let limits = match max_memory_bytes {
            Some(bytes) => Limits::bytes(bytes),
            None => Limits::default(),
        };
        // Measured before the image buffer is handed over, under the
        // limits it is actually loaded with.
        let image_bytes = u32::try_from(wasm.len()).unwrap_or(u32::MAX);
        let heap_needed_bytes = limits.heap_needed(&wasm);
        let memory_reach_bytes = wasm_host::abi::memory_reach(&wasm, limits.max_memory_bytes);
        let compiled = Compiled::new(&wasm, limits).map_err(|e| RungError::Load(e.to_string()))?;
        let payload = Payload::instantiate_bound(compiled, PlantDevice::default(), Some(&binding))
            .map_err(|e| RungError::Load(e.to_string()))?;
        Ok(Session {
            payload,
            image_bytes,
            heap_needed_bytes,
            memory_reach_bytes,
        })
    }

    /// The interpreter this session's `wasm-host` was built on
    /// (`"wasmi"` at C3, `"micro"` at C4).
    ///
    /// A property of the build, not of a flag a caller passes, which is
    /// the whole reason C4 is a separate cargo workspace.
    #[must_use]
    pub fn backend() -> &'static str {
        wasm_host::BACKEND
    }

    /// What this session measured about the loaded image, ready to hold
    /// against a physical model
    /// ([`aluda_rung::physical::judge_target`]).
    ///
    /// The fuel figure is whatever has been used so far, so a caller takes
    /// these **after** a run.
    #[must_use]
    pub fn target_facts(&self) -> TargetFacts {
        TargetFacts {
            backend: wasm_host::BACKEND,
            image_bytes: self.image_bytes,
            heap_needed_bytes: self.heap_needed_bytes,
            memory_reach_bytes: self.memory_reach_bytes,
            max_call_fuel: self.payload.fuel_stats().max_call,
        }
    }
}

impl ControllerImage for Session {
    fn deliver_goal(&mut self, goal: [f64; 2]) -> Result<(), RungError> {
        self.payload.device().published.clear();
        let delivered = self
            .payload
            .deliver(Key::from_static("robot/goal"), &le_f64s(&goal))
            .map_err(|e| RungError::Trap(e.to_string()))?;
        if !delivered {
            return Err(RungError::NotDelivered { key: "robot/goal" });
        }
        let published = self.payload.device().published.len();
        if published != 0 {
            return Err(RungError::GoalDrove { published });
        }
        Ok(())
    }

    fn step_pose(&mut self, t_ms: u32, pose: [f64; 3]) -> Result<[f64; 2], RungError> {
        {
            let dev = self.payload.device();
            dev.now_ms = t_ms;
            dev.published.clear();
        }
        let delivered = self
            .payload
            .deliver(Key::from_static("robot/pose"), &le_f64s(&pose))
            .map_err(|e| RungError::Trap(e.to_string()))?;
        if !delivered {
            return Err(RungError::NotDelivered { key: "robot/pose" });
        }
        let published = &self.payload.device().published;
        if published.len() != 1 {
            return Err(RungError::WheelsPublish {
                t_ms,
                got: published.len(),
            });
        }
        let (key, bytes) = &published[0];
        if key != "robot/wheels" || bytes.len() != 16 {
            return Err(RungError::WheelsMessage {
                t_ms,
                key: key.clone(),
                len: bytes.len(),
            });
        }
        Ok([f64_at(bytes, 0), f64_at(bytes, 8)])
    }

    fn fuel(&self) -> Fuel {
        let s = self.payload.fuel_stats();
        Fuel {
            calls: s.calls,
            max_call: s.max_call,
            total: s.total,
        }
    }
}
