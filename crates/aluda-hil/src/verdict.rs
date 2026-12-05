//! The §7.5 rung-C5 verdict: measured HIL metrics against the normative
//! goldens in `golden/robot.toml`, within the HIL tolerance row.
//!
//! Tolerance row (use-case v0.3 §7.5, "HIL (signal or electrical)"):
//! final error ≤ 5 mm, t₂cm ± 0.15 s, path length ± 0.010 m,
//! N_lim ± 5 (wheel-limit time ± 0.05 s), final heading ± 0.03 rad.
//! `min_distance_m` has no TC-1/2/4 tolerance column (it is the TC-3
//! verdict input) and is reported informatively, not judged.

use std::path::Path;

use crate::HilError;
use crate::plant::HilMetrics;

/// The §7.5 C5 HIL tolerance row.
#[derive(Debug, Clone, Copy)]
pub struct Tolerances {
    /// `|Δ final_error_m|` bound (≤ 5 mm).
    pub final_error_m: f64,
    /// `|Δ t2cm|` bound (± 0.15 s).
    pub time_to_within_2cm_s: f64,
    /// `|Δ path_length_m|` bound (± 0.010 m).
    pub path_length_m: f64,
    /// `|Δ n_lim|` bound (± 5 samples).
    pub n_lim: u32,
    /// `|Δ wheel_limit_time_s|` bound (± 0.05 s, implied by N_lim ± 5).
    pub wheel_limit_time_s: f64,
    /// `|Δ final_heading_rad|` bound (± 0.03 rad).
    pub final_heading_rad: f64,
}

/// The normative §7.5 values.
pub const C5_HIL: Tolerances = Tolerances {
    final_error_m: 0.005,
    time_to_within_2cm_s: 0.15,
    path_length_m: 0.010,
    n_lim: 5,
    wheel_limit_time_s: 0.05,
    final_heading_rad: 0.03,
};

/// One scenario's golden metrics from `golden/robot.toml`.
#[derive(Debug, Clone)]
pub struct Golden {
    /// `final_error_m`.
    pub final_error_m: f64,
    /// `time_to_within_2cm_s`; absent when the run never converged.
    pub time_to_within_2cm_s: Option<f64>,
    /// `path_length_m`.
    pub path_length_m: f64,
    /// `n_lim`.
    pub n_lim: u32,
    /// `wheel_limit_time_s`.
    pub wheel_limit_time_s: f64,
    /// `final_heading_rad`.
    pub final_heading_rad: f64,
    /// `min_distance_m`.
    pub min_distance_m: f64,
}

/// Loads scenario `name` from the golden file (`golden/robot.toml`).
///
/// # Errors
///
/// [`HilError::Golden`] on a missing file, section or field.
pub fn load_golden(path: &Path, name: &str) -> Result<Golden, HilError> {
    let text = std::fs::read_to_string(path)
        .map_err(|e| HilError::Golden(format!("{}: {e}", path.display())))?;
    let value: toml::Value = text
        .parse()
        .map_err(|e| HilError::Golden(format!("{}: {e}", path.display())))?;
    let table = value
        .get(name)
        .and_then(toml::Value::as_table)
        .ok_or_else(|| HilError::Golden(format!("no [{name}] in {}", path.display())))?;
    let num = |field: &str| -> Result<f64, HilError> {
        table
            .get(field)
            .and_then(toml::Value::as_float)
            .or_else(|| {
                table
                    .get(field)
                    .and_then(toml::Value::as_integer)
                    .map(|i| i as f64)
            })
            .ok_or_else(|| HilError::Golden(format!("[{name}] has no float {field}")))
    };
    let n_lim = table
        .get("n_lim")
        .and_then(toml::Value::as_integer)
        .and_then(|i| u32::try_from(i).ok())
        .ok_or_else(|| HilError::Golden(format!("[{name}] has no integer n_lim")))?;
    Ok(Golden {
        final_error_m: num("final_error_m")?,
        time_to_within_2cm_s: table
            .get("time_to_within_2cm_s")
            .and_then(toml::Value::as_float),
        path_length_m: num("path_length_m")?,
        n_lim,
        wheel_limit_time_s: num("wheel_limit_time_s")?,
        final_heading_rad: num("final_heading_rad")?,
        min_distance_m: num("min_distance_m")?,
    })
}

/// One metric's comparison.
#[derive(Debug, Clone)]
pub struct MetricVerdict {
    /// Metric name (the golden file's key).
    pub name: &'static str,
    /// The golden value (`None`: golden t2cm absent).
    pub golden: Option<f64>,
    /// The measured value (`None`: measured t2cm absent).
    pub measured: Option<f64>,
    /// `measured - golden` when both exist.
    pub delta: Option<f64>,
    /// The tolerance applied (`None`: informative row, not judged).
    pub tolerance: Option<f64>,
    /// Whether this row passes.
    pub pass: bool,
}

/// The per-metric rows and the overall verdict.
#[derive(Debug, Clone)]
pub struct Verdict {
    /// One row per metric.
    pub rows: Vec<MetricVerdict>,
    /// All judged rows passed.
    pub pass: bool,
}

fn row(
    name: &'static str,
    golden: Option<f64>,
    measured: Option<f64>,
    tolerance: Option<f64>,
) -> MetricVerdict {
    let delta = match (measured, golden) {
        (Some(m), Some(g)) => Some(m - g),
        _ => None,
    };
    let pass = match tolerance {
        // Informative row: always passes.
        None => true,
        Some(tol) => match delta {
            Some(d) => d.abs() <= tol,
            // Judged row where one side is absent: pass only when BOTH
            // are absent (e.g. TC-3 never converges in golden and HIL).
            None => measured.is_none() && golden.is_none(),
        },
    };
    MetricVerdict {
        name,
        golden,
        measured,
        delta,
        tolerance,
        pass,
    }
}

/// Judges `m` against `g` within `tol`.
#[must_use]
pub fn judge(m: &HilMetrics, g: &Golden, tol: &Tolerances) -> Verdict {
    let rows = vec![
        row(
            "final_error_m",
            Some(g.final_error_m),
            Some(m.final_error_m),
            Some(tol.final_error_m),
        ),
        row(
            "time_to_within_2cm_s",
            g.time_to_within_2cm_s,
            m.time_to_within_2cm_s,
            Some(tol.time_to_within_2cm_s),
        ),
        row(
            "path_length_m",
            Some(g.path_length_m),
            Some(m.path_length_m),
            Some(tol.path_length_m),
        ),
        row(
            "n_lim",
            Some(f64::from(g.n_lim)),
            Some(f64::from(m.n_lim)),
            Some(f64::from(tol.n_lim)),
        ),
        row(
            "wheel_limit_time_s",
            Some(g.wheel_limit_time_s),
            Some(m.wheel_limit_time_s),
            Some(tol.wheel_limit_time_s),
        ),
        row(
            "final_heading_rad",
            Some(g.final_heading_rad),
            Some(m.final_heading_rad),
            Some(tol.final_heading_rad),
        ),
        // Informative: judged only by the TC-3 §4.3 verdict, which is
        // out of this rung's tolerance row.
        row(
            "min_distance_m",
            Some(g.min_distance_m),
            Some(m.min_distance_m),
            None,
        ),
    ];
    let pass = rows.iter().all(|r| r.pass);
    Verdict { rows, pass }
}
