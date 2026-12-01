//! Application state: model source, parse/lower products, and run results.
//!
//! The state is UI-free so the egui_kittest tests can assert on it directly
//! through [`crate::AludaApp`]. Parsing is live: every editor change calls
//! [`AppState::reparse`], which re-runs `parse_with_diags` and (when the
//! model is recoverable) `lower`, merging the diagnostics of both stages.

use aluda_ir::Ir;
use aluda_model::{Diag, Model};
use aluda_sim::{Recorder, RunReport};

use crate::sim::SimRunner;

/// The built-in model source: the reference robot, embedded so the wasm32
/// build (no filesystem) opens the same model as the native build.
pub const DEFAULT_MODEL_TOML: &str = include_str!("../../../models/robot.toml");

/// One completed scenario run: the metric report plus the full-rate traces.
///
/// The [`Recorder`] keeps the full-rate data; the Scope pane decimates a
/// *copy* at the plot boundary only (SIM-09) — metrics and digests are
/// always computed upstream from the full-rate traces.
pub struct RunResult {
    /// Scenario name (e.g. `"tc1_nominal"`).
    pub name: String,
    /// Metric summary of the run.
    pub report: RunReport,
    /// Full-rate traces in insertion order (`x, y, theta, v, omega, w_r, w_l`).
    pub recorder: Recorder,
}

/// All mutable application state shared by the panes.
pub struct AppState {
    /// The TOML model source shown in the Editor pane.
    pub source: String,
    /// Last successful parse of [`Self::source`] (present even with warnings).
    pub model: Option<Model>,
    /// All diagnostics of the last parse + lower, in emission order.
    pub diags: Vec<Diag>,
    /// Lowered IR of [`Self::model`]; `None` when parse or lower failed.
    pub ir: Option<Ir>,
    /// Selection id of the ModelTree (e.g. `"block:plant"` or `"signal:x"`).
    pub selected_node: Option<String>,
    /// Pending "jump the Editor to this byte offset" request from Issues.
    pub jump_to: Option<usize>,
    /// Completed runs, newest result replacing an older one of the same name.
    pub results: Vec<RunResult>,
    /// Scenario whose traces the Scope pane plots.
    pub selected_run: Option<String>,
    /// Signal names the Scope pane plots (defaults to `x` and `y`).
    pub enabled_signals: Vec<String>,
    /// Scenario executor (background thread natively, per-frame on wasm).
    pub runner: SimRunner,
}

impl AppState {
    /// Create a state around the given model source and parse it once.
    pub fn with_source(source: String) -> Self {
        let mut state = Self {
            source,
            model: None,
            diags: Vec::new(),
            ir: None,
            selected_node: None,
            jump_to: None,
            results: Vec::new(),
            selected_run: None,
            enabled_signals: vec!["x".to_owned(), "y".to_owned()],
            runner: SimRunner::new(),
        };
        state.reparse();
        state
    }

    /// Re-run `parse_with_diags` and `lower` over [`Self::source`], merging
    /// the diagnostics of both stages into [`Self::diags`].
    pub fn reparse(&mut self) {
        let (model, mut diags) = aluda_model::parse_with_diags(&self.source);
        let ir = model.as_ref().and_then(|m| match aluda_ir::lower(m) {
            Ok(ir) => Some(ir),
            Err(mut lower_diags) => {
                diags.append(&mut lower_diags);
                None
            }
        });
        self.model = model;
        self.diags = diags;
        self.ir = ir;
    }

    /// Number of `Error`-severity diagnostics.
    pub fn n_errors(&self) -> usize {
        self.diags
            .iter()
            .filter(|d| d.severity == aluda_model::Severity::Error)
            .count()
    }

    /// Number of `Warning`-severity diagnostics.
    pub fn n_warnings(&self) -> usize {
        self.diags
            .iter()
            .filter(|d| d.severity == aluda_model::Severity::Warning)
            .count()
    }

    /// The completed run for `name`, if any.
    pub fn result_for(&self, name: &str) -> Option<&RunResult> {
        self.results.iter().find(|r| r.name == name)
    }

    /// Record a completed run (replacing a previous run of the same
    /// scenario) and focus the Scope pane on it.
    pub fn insert_result(&mut self, result: RunResult) {
        self.selected_run = Some(result.name.clone());
        if let Some(slot) = self.results.iter_mut().find(|r| r.name == result.name) {
            *slot = result;
        } else {
            self.results.push(result);
        }
    }
}

impl Default for AppState {
    fn default() -> Self {
        Self::with_source(DEFAULT_MODEL_TOML.to_owned())
    }
}

/// 1-based `(line, column)` of a byte offset into `src`.
///
/// The column is a *byte* column (sufficient for the ASCII-identifier TOML
/// sources the schema allows; multi-byte characters inside strings would
/// shift it).
pub fn line_col(src: &str, byte: usize) -> (usize, usize) {
    let byte = byte.min(src.len());
    let mut line = 1usize;
    let mut col = 1usize;
    for &b in &src.as_bytes()[..byte] {
        if b == b'\n' {
            line += 1;
            col = 1;
        } else {
            col += 1;
        }
    }
    (line, col)
}

/// `(start, end)` *char* indices of the line containing byte offset `byte`,
/// excluding the trailing newline — the range the Editor selects when an
/// issue is clicked (egui text cursors are char-indexed).
pub fn line_char_span(src: &str, byte: usize) -> (usize, usize) {
    let byte = byte.min(src.len());
    let mut line_start = 0usize;
    let mut n_chars = 0usize;
    for (b, ch) in src.char_indices() {
        if ch == '\n' {
            if b < byte {
                line_start = n_chars + 1;
            } else {
                return (line_start, n_chars);
            }
        }
        n_chars += 1;
    }
    (line_start, n_chars)
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

    use super::*;

    #[test]
    fn default_state_parses_robot_model() {
        let state = AppState::default();
        assert!(state.model.is_some());
        assert!(state.ir.is_some());
        assert_eq!(state.n_errors(), 0);
    }

    #[test]
    fn line_col_counts_from_one() {
        let src = "ab\ncd\nef";
        assert_eq!(line_col(src, 0), (1, 1));
        assert_eq!(line_col(src, 1), (1, 2));
        assert_eq!(line_col(src, 3), (2, 1));
        assert_eq!(line_col(src, 7), (3, 2));
    }

    #[test]
    fn line_char_span_selects_whole_line() {
        let src = "ab\ncd\nef";
        assert_eq!(line_char_span(src, 0), (0, 2));
        assert_eq!(line_char_span(src, 4), (3, 5));
        assert_eq!(line_char_span(src, 7), (6, 8));
    }
}
