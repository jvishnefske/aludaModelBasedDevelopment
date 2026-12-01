//! Build driver for aluda wasm payloads (M2a, shared-core route — the
//! plan of record for the robot per the RL-009 fallback clause).
//!
//! The generic-expression lowering route (`aluda-lower` → wire-core) is
//! unblocked upstream — `Op::Atan2`/`Op::Tanh` (middleware GAP-12)
//! merged via jvishnefske/middleware#44 — but is not implemented yet.
//! The robot ships via `aluda_lower::payload_gen`, which
//! emits a detached `no_std` crate linking `aluda-robot-core` — the same
//! controller the simulator executes, so rung C3 bit-identity holds by
//! construction — and this crate, which turns that source into
//! deployable artifacts. For each
//! [`aluda_lower::payload_gen::ParamSet`], [`build_set`] produces in
//! `<out>/<set>/`:
//!
//! * `payload.wasm` — the `wasm32-unknown-unknown` cdylib, built with the
//!   release recipe proven reproducible upstream
//!   (`../middleware/payloads`): `opt-level = "z"`, `lto`,
//!   `panic = "abort"`, `strip`, one codegen unit, a fixed 64 KiB linear
//!   memory with a 16 KiB shadow stack, `--remap-path-prefix` for every
//!   involved root, and the vendored multi-root
//!   `scripts/rustc-stable-metadata.sh` as `RUSTC_WRAPPER` so crate
//!   metadata hashes do not depend on checkout paths.
//! * `binding.bin` — an encoded [`middleware::loader::binding::Binding`]
//!   for the image (`pose` → `robot/pose`, `goal` → `robot/goal`,
//!   `wheels` → `robot/wheels`); the same bytes work for the in-process
//!   `wasm_host::Payload::instantiate_bound` and for `mwctl bind`.
//! * `manifest.json` — SHA-256 of both artifacts, `rustc -Vv`, the
//!   channel→key map, the baked parameters as decimal and exact bit
//!   patterns, and the pinned `libm` version.
//!
//! Builds are **locked**: a `Cargo.lock` template
//! (`template/Cargo.lock`, generated once with `cargo generate-lockfile`
//! in a generated crate) is copied into every generated crate and the
//! build runs with `--locked`; the driver refuses to build unless the
//! template's `libm` resolution equals the aluda workspace lockfile's
//! (determinism rule K — one kernel set for payload and reference).

use std::fmt;
use std::path::{Path, PathBuf};
use std::process::Command;

use aluda_lower::payload_gen::{self, CHANNEL_KEYS, GenerateCfg, ParamSet, WASM_FILE};
use middleware::Key;
use middleware::loader::binding::{Binding, Target};
use middleware::loader::sha256::ImageHash;
use middleware::loader::trust::Version;

/// The `Cargo.lock` template copied into every generated crate (see the
/// crate docs). Regenerate with `cargo generate-lockfile` inside a
/// generated crate whenever the generated manifest's dependencies change.
const TEMPLATE_LOCK: &str = include_str!("../template/Cargo.lock");

/// Version stamped into every emitted binding record.
const BINDING_VERSION: Version = Version(1);

/// Everything [`build_set`] produced for one parameter set.
#[derive(Debug, Clone)]
pub struct BuiltSet {
    /// The parameter-set name (`default`, `wmax4`, `kw1`).
    pub name: &'static str,
    /// `<out>/<set>/payload.wasm`.
    pub wasm: PathBuf,
    /// `<out>/<set>/binding.bin`.
    pub binding: PathBuf,
    /// `<out>/<set>/manifest.json`.
    pub manifest: PathBuf,
    /// Lower-case hex SHA-256 of `payload.wasm`.
    pub wasm_sha256: String,
    /// Size of `payload.wasm` in bytes.
    pub wasm_size: u64,
}

/// Why a payload build failed.
#[derive(Debug)]
pub enum BuildError {
    /// An I/O error, with the path involved.
    Io(PathBuf, std::io::Error),
    /// The repository layout is not the expected aluda + sibling
    /// `../middleware` checkout.
    Layout(String),
    /// `template/Cargo.lock` resolves a different `libm` than the aluda
    /// workspace `Cargo.lock` (rule K violation; regenerate the template).
    LibmMismatch {
        /// `libm` version in the aluda workspace lockfile.
        workspace: String,
        /// `libm` version in the embedded template lockfile.
        template: String,
    },
    /// `cargo build` exited nonzero; carries its stderr.
    Cargo(String),
    /// Encoding the binding record failed (should be unreachable for the
    /// fixed three-entry binding).
    Binding(String),
}

impl fmt::Display for BuildError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            BuildError::Io(path, e) => write!(f, "{}: {e}", path.display()),
            BuildError::Layout(msg) => write!(f, "repository layout: {msg}"),
            BuildError::LibmMismatch {
                workspace,
                template,
            } => write!(
                f,
                "libm version drift: workspace Cargo.lock has {workspace} but \
                 crates/aluda-codegen-wasm/template/Cargo.lock has {template}; \
                 regenerate the template (cargo generate-lockfile in a generated crate)"
            ),
            BuildError::Cargo(stderr) => write!(f, "cargo build failed:\n{stderr}"),
            BuildError::Binding(msg) => write!(f, "binding encode: {msg}"),
        }
    }
}

impl std::error::Error for BuildError {}

/// The aluda checkout root, derived from this crate's manifest directory.
fn aluda_root() -> Result<PathBuf, BuildError> {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .ancestors()
        .nth(2)
        .map(Path::to_path_buf)
        .ok_or_else(|| BuildError::Layout("cannot locate the aluda root".into()))
}

/// The sibling `../middleware` checkout (see `docs/middleware-pin.md`).
fn middleware_root(aluda: &Path) -> Result<PathBuf, BuildError> {
    let parent = aluda
        .parent()
        .ok_or_else(|| BuildError::Layout("aluda root has no parent".into()))?;
    let mw = parent.join("middleware");
    if mw.join("payloads").join("sdk").is_dir() {
        Ok(mw)
    } else {
        Err(BuildError::Layout(format!(
            "expected the middleware checkout at {} (payloads/sdk missing)",
            mw.display()
        )))
    }
}

/// The `libm` version a `Cargo.lock` resolves, if any.
fn libm_version_in(lock: &str) -> Option<String> {
    let mut lines = lock.lines();
    while let Some(line) = lines.next() {
        if line.trim() == "name = \"libm\"" {
            let version = lines.next()?.trim();
            return version
                .strip_prefix("version = \"")
                .and_then(|v| v.strip_suffix('"'))
                .map(str::to_owned);
        }
    }
    None
}

fn read(path: &Path) -> Result<Vec<u8>, BuildError> {
    std::fs::read(path).map_err(|e| BuildError::Io(path.to_path_buf(), e))
}

fn write(path: &Path, bytes: &[u8]) -> Result<(), BuildError> {
    std::fs::write(path, bytes).map_err(|e| BuildError::Io(path.to_path_buf(), e))
}

fn hex(bytes: &[u8]) -> String {
    let mut s = String::with_capacity(bytes.len() * 2);
    for b in bytes {
        s.push_str(&format!("{b:02x}"));
    }
    s
}

/// Asserts the rule-K pin: the template lockfile and the aluda workspace
/// lockfile must resolve the same `libm`. Returns that version.
fn pinned_libm(aluda: &Path) -> Result<String, BuildError> {
    let ws_lock_path = aluda.join("Cargo.lock");
    let ws_lock = std::fs::read_to_string(&ws_lock_path)
        .map_err(|e| BuildError::Io(ws_lock_path.clone(), e))?;
    let workspace = libm_version_in(&ws_lock)
        .ok_or_else(|| BuildError::Layout("workspace Cargo.lock resolves no libm".into()))?;
    let template = libm_version_in(TEMPLATE_LOCK)
        .ok_or_else(|| BuildError::Layout("template Cargo.lock resolves no libm".into()))?;
    if workspace != template {
        return Err(BuildError::LibmMismatch {
            workspace,
            template,
        });
    }
    Ok(workspace)
}

/// Runs the locked, reproducible `cargo build` for the generated crate at
/// `crate_dir`.
fn cargo_build(crate_dir: &Path, aluda: &Path, mw: &Path) -> Result<(), BuildError> {
    let cargo = std::env::var_os("CARGO").unwrap_or_else(|| "cargo".into());
    let home = std::env::var("HOME").unwrap_or_default();
    let cargo_home =
        std::env::var("CARGO_HOME").unwrap_or_else(|_| format!("{home}/.cargo"));

    // The payloads link recipe (fixed 64 KiB memory, 16 KiB shadow stack)
    // plus path remapping for every root that can appear in the build.
    // rustc applies the *last* matching remap entry, so the broad $HOME
    // mapping comes first and the specific roots after it.
    let rustflags = format!(
        "-C link-arg=-zstack-size=16384 \
         -C link-arg=--initial-memory=65536 \
         -C link-arg=--max-memory=65536 \
         --remap-path-prefix={home}=/h \
         --remap-path-prefix={cargo_home}=/cargo-home \
         --remap-path-prefix={mw}=/mw \
         --remap-path-prefix={aluda}=/aluda \
         --remap-path-prefix={gen}=/gen",
        mw = mw.display(),
        aluda = aluda.display(),
        gen = crate_dir.display(),
    );
    // Roots for the metadata wrapper, most deeply nested first: the
    // generated crate may live under the aluda checkout (target/...), and
    // everything may live under $HOME.
    let meta_roots = format!(
        "gen={gen}:mw={mw}:aluda={aluda}:home={home}",
        gen = crate_dir.display(),
        mw = mw.display(),
        aluda = aluda.display(),
    );
    let wrapper = aluda.join("scripts").join("rustc-stable-metadata.sh");

    let output = Command::new(cargo)
        .current_dir(crate_dir)
        .args([
            "build",
            "--release",
            "--locked",
            "--target",
            "wasm32-unknown-unknown",
        ])
        .env_remove("RUSTFLAGS")
        .env_remove("CARGO_ENCODED_RUSTFLAGS")
        .env_remove("CARGO_BUILD_TARGET")
        .env_remove("RUSTC_WORKSPACE_WRAPPER")
        .env("CARGO_TARGET_DIR", crate_dir.join("target"))
        .env("RUSTFLAGS", rustflags)
        .env("RUSTC_WRAPPER", &wrapper)
        .env("ALUDA_META_ROOTS", meta_roots)
        .output()
        .map_err(|e| BuildError::Io(crate_dir.to_path_buf(), e))?;
    if !output.status.success() {
        return Err(BuildError::Cargo(
            String::from_utf8_lossy(&output.stderr).into_owned(),
        ));
    }
    Ok(())
}

/// Encodes the standard binding record for an image with `sha`.
fn binding_bytes(sha: [u8; 32]) -> Result<Vec<u8>, BuildError> {
    let mut b = Binding::new(sha, BINDING_VERSION);
    for (channel, key) in CHANNEL_KEYS {
        let key = Key::new(key).map_err(|e| BuildError::Binding(format!("key {key}: {e:?}")))?;
        b.bind(channel, Target::Key(key))
            .map_err(|e| BuildError::Binding(format!("bind {channel}: {e:?}")))?;
    }
    let mut buf = [0u8; 512];
    let n = b
        .encode(&mut buf)
        .ok_or_else(|| BuildError::Binding("record does not fit".into()))?;
    Ok(buf[..n].to_vec())
}

/// Minimal JSON string escaping (quotes, backslashes, control chars).
fn json_escape(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out
}

/// `rustc -Vv` of the toolchain that built the payload.
fn rustc_version() -> String {
    let rustc = std::env::var_os("RUSTC").unwrap_or_else(|| "rustc".into());
    Command::new(rustc)
        .arg("-Vv")
        .output()
        .ok()
        .filter(|o| o.status.success())
        .map(|o| String::from_utf8_lossy(&o.stdout).into_owned())
        .unwrap_or_else(|| "unknown".into())
}

/// The manifest.json text for one built set.
fn manifest_json(
    set: &ParamSet,
    wasm_sha256: &str,
    binding_sha256: &str,
    wasm_size: u64,
    libm: &str,
) -> String {
    let p = &set.params;
    let param = |name: &str, v: f64| {
        format!(
            "    \"{name}\": {{ \"value\": \"{v:?}\", \"bits\": \"0x{:016X}\" }}",
            v.to_bits()
        )
    };
    let params = [
        param("r", p.r),
        param("track", p.track),
        param("kv", p.kv),
        param("kw", p.kw),
        param("vmax", p.vmax),
        param("wmax", p.wmax),
        param("rho_gate", p.rho_gate),
    ]
    .join(",\n");
    let channels = CHANNEL_KEYS
        .iter()
        .map(|(c, k)| format!("    \"{c}\": \"{k}\""))
        .collect::<Vec<_>>()
        .join(",\n");
    format!(
        "{{\n  \"set\": \"{set}\",\n  \"payload_wasm_sha256\": \"{wasm_sha256}\",\n  \
         \"binding_bin_sha256\": \"{binding_sha256}\",\n  \"payload_wasm_size\": {wasm_size},\n  \
         \"libm_version\": \"{libm}\",\n  \"rustc\": \"{rustc}\",\n  \
         \"channels\": {{\n{channels}\n  }},\n  \"params\": {{\n{params}\n  }}\n}}\n",
        set = set.name,
        rustc = json_escape(&rustc_version()),
    )
}

/// Generates, builds and packages one parameter set under
/// `<out_root>/<set>/` (`payload.wasm`, `binding.bin`, `manifest.json`;
/// the generated crate stays in `<out_root>/<set>/crate/` for
/// inspection).
///
/// # Errors
///
/// See [`BuildError`]; in particular the build refuses to run when the
/// template lockfile's `libm` disagrees with the workspace lockfile's.
pub fn build_set(set: &ParamSet, out_root: &Path) -> Result<BuiltSet, BuildError> {
    let aluda = aluda_root()?;
    let mw = middleware_root(&aluda)?;
    let libm = pinned_libm(&aluda)?;

    // Absolute paths throughout: the nested cargo runs with the generated
    // crate as its working directory, where a relative `out_root` (and the
    // CARGO_TARGET_DIR derived from it) would resolve wrongly.
    let out_root = std::path::absolute(out_root)
        .map_err(|e| BuildError::Io(out_root.to_path_buf(), e))?;
    let set_dir = out_root.join(set.name);
    let crate_dir = set_dir.join("crate");
    payload_gen::generate(
        set,
        &crate_dir,
        &GenerateCfg {
            middleware_root: &mw,
            aluda_root: &aluda,
            libm_version: &libm,
        },
    )
    .map_err(|e| BuildError::Io(crate_dir.clone(), e))?;
    write(&crate_dir.join("Cargo.lock"), TEMPLATE_LOCK.as_bytes())?;

    cargo_build(&crate_dir, &aluda, &mw)?;

    let built = crate_dir
        .join("target")
        .join("wasm32-unknown-unknown")
        .join("release")
        .join(WASM_FILE);
    let wasm_bytes = read(&built)?;
    let wasm_path = set_dir.join("payload.wasm");
    write(&wasm_path, &wasm_bytes)?;

    let sha = ImageHash::digest(&wasm_bytes);
    let binding = binding_bytes(sha)?;
    let binding_path = set_dir.join("binding.bin");
    write(&binding_path, &binding)?;

    let wasm_sha256 = hex(&sha);
    let binding_sha256 = hex(&ImageHash::digest(&binding));
    let wasm_size = wasm_bytes.len() as u64;
    let manifest = manifest_json(set, &wasm_sha256, &binding_sha256, wasm_size, &libm);
    let manifest_path = set_dir.join("manifest.json");
    write(&manifest_path, manifest.as_bytes())?;

    Ok(BuiltSet {
        name: set.name,
        wasm: wasm_path,
        binding: binding_path,
        manifest: manifest_path,
        wasm_sha256,
        wasm_size,
    })
}

/// Builds all three reference parameter sets
/// ([`payload_gen::parameter_sets`]) under `out_root`, stopping at the
/// first failure.
///
/// # Errors
///
/// The first [`BuildError`] encountered.
pub fn build_all(out_root: &Path) -> Result<Vec<BuiltSet>, BuildError> {
    payload_gen::parameter_sets()
        .iter()
        .map(|set| build_set(set, out_root))
        .collect()
}

#[cfg(test)]
#[allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]
mod tests {
    use super::*;

    #[test]
    fn libm_version_parses_a_lock_snippet() {
        let lock = "[[package]]\nname = \"libm\"\nversion = \"0.2.16\"\n";
        assert_eq!(libm_version_in(lock).as_deref(), Some("0.2.16"));
        assert_eq!(libm_version_in("nothing here"), None);
    }

    #[test]
    fn json_escape_handles_newlines_and_quotes() {
        assert_eq!(json_escape("a\n\"b\"\\"), "a\\n\\\"b\\\"\\\\");
    }

    #[test]
    fn binding_record_round_trips() {
        let bytes = binding_bytes([7u8; 32]).unwrap();
        let b = Binding::decode(&bytes).unwrap();
        assert_eq!(b.image_sha256, [7u8; 32]);
        assert_eq!(b.version, BINDING_VERSION);
        let entries: Vec<_> = b.entries().collect();
        assert_eq!(entries.len(), 3);
        for ((name, target), (want_name, want_key)) in entries.iter().zip(CHANNEL_KEYS) {
            assert_eq!(*name, want_name);
            match target {
                Target::Key(k) => assert_eq!(k.as_str(), want_key),
                other => panic!("unexpected target {other:?}"),
            }
        }
    }
}
