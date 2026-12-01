//! The HIL-12 evidence record: one JSON report per run, written into the
//! run directory and mirrored at `target/aluda-hil/evidence-<tc>.json`.

use std::path::{Path, PathBuf};
use std::process::Command;

use serde_json::{Value, json};

use crate::HilError;
use crate::plant::{HilStats, Summary};
use crate::rig::Rig;
use crate::verdict::{Golden, Tolerances, Verdict};

/// The resolved payload image of a run.
#[derive(Debug, Clone)]
pub struct ImageFacts {
    /// Parameter-set name (`default` / `wmax4` / `kw1`).
    pub set: String,
    /// The image directory used.
    pub dir: PathBuf,
    /// SHA-256 of `payload.wasm` (hex), the hash the signed commit pins.
    pub sha256: String,
}

fn summary_json(s: &Summary) -> Value {
    json!({
        "min_ms": s.min_ms,
        "mean_ms": s.mean_ms,
        "p95_ms": s.p95_ms,
        "max_ms": s.max_ms,
        "n": s.n,
    })
}

fn verdict_json(v: &Verdict) -> Value {
    let rows: Vec<Value> = v
        .rows
        .iter()
        .map(|r| {
            json!({
                "metric": r.name,
                "golden": r.golden,
                "measured": r.measured,
                "delta": r.delta,
                "tolerance": r.tolerance,
                "pass": r.pass,
            })
        })
        .collect();
    json!({ "overall": if v.pass { "pass" } else { "fail" }, "metrics": rows })
}

fn command_line(cmd: &str, args: &[&str]) -> Option<String> {
    Command::new(cmd)
        .args(args)
        .output()
        .ok()
        .filter(|o| o.status.success())
        .map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string())
}

/// Builds the evidence JSON (HIL-12).
#[must_use]
pub fn build(
    test_case: &str,
    rig: &Rig,
    image: &ImageFacts,
    golden: &Golden,
    tolerances: &Tolerances,
    verdict: &Verdict,
    stats: &HilStats,
) -> Value {
    let channels: serde_json::Map<String, Value> = aluda_lower::payload_gen::CHANNEL_KEYS
        .iter()
        .map(|(channel, key)| ((*channel).to_string(), Value::String((*key).to_string())))
        .collect();
    json!({
        "record": "aluda HIL-12 evidence",
        "test_case": test_case,
        "timestamp": command_line("date", &["-u", "+%Y-%m-%dT%H:%M:%SZ"])
            .unwrap_or_else(|| "unknown".into()),
        "image": {
            "set": image.set,
            "dir": image.dir.display().to_string(),
            "payload_wasm_sha256": image.sha256,
        },
        "binding": {
            "version": rig.binding_version,
            "channels": channels,
        },
        "upload": { "signed_version": rig.upload_version },
        "abi_version": rig.info.abi_version,
        "node_id": rig.info.node_id,
        "middleware": {
            "git_describe": rig.tools.describe(),
            "git_commit": rig.tools.commit(),
            "repo": rig.tools.repo.display().to_string(),
            "mw_posix_node": rig.tools.node.display().to_string(),
            "mwctl": rig.tools.mwctl.display().to_string(),
        },
        "tolerances_c5": {
            "final_error_m": tolerances.final_error_m,
            "time_to_within_2cm_s": tolerances.time_to_within_2cm_s,
            "path_length_m": tolerances.path_length_m,
            "n_lim": tolerances.n_lim,
            "wheel_limit_time_s": tolerances.wheel_limit_time_s,
            "final_heading_rad": tolerances.final_heading_rad,
        },
        "golden": {
            "final_error_m": golden.final_error_m,
            "time_to_within_2cm_s": golden.time_to_within_2cm_s,
            "path_length_m": golden.path_length_m,
            "n_lim": golden.n_lim,
            "wheel_limit_time_s": golden.wheel_limit_time_s,
            "final_heading_rad": golden.final_heading_rad,
            "min_distance_m": golden.min_distance_m,
        },
        "hil04": {
            "latency": summary_json(&stats.latency),
            "tick_lateness": summary_json(&stats.lateness),
            "tick_period": summary_json(&stats.period),
            "stale_ticks": stats.stale_ticks,
            "wheels_received": stats.wheels_received,
            "malformed_wheels": stats.malformed_wheels,
        },
        "verdict": verdict_json(verdict),
        "rustc": command_line("rustc", &["-V"]).unwrap_or_else(|| "unknown".into()),
    })
}

/// Writes `value` pretty-printed to `path` (directories created).
///
/// # Errors
///
/// [`HilError::Io`] on any filesystem failure.
pub fn write(path: &Path, value: &Value) -> Result<(), HilError> {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent).map_err(|e| HilError::Io(parent.to_path_buf(), e))?;
    }
    let text = format!("{:#}\n", value);
    std::fs::write(path, text).map_err(|e| HilError::Io(path.to_path_buf(), e))
}
