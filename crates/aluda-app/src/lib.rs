//! aluda editor — M4.
//!
//! An eframe/egui app with an `egui_tiles` layout: model tree on the left
//! (tabbed with scenarios and deploy), TOML editor in the center, scope on
//! the right, issues along the bottom. The library target carries all state
//! ([`state::AppState`]) and pane UI ([`panes`]) so the egui_kittest
//! integration tests drive exactly the production code; `main.rs` is a
//! thin native/wasm entry point.
//!
//! Compiles natively and for wasm32 (`trunk build`); the reference robot
//! model is embedded ([`state::DEFAULT_MODEL_TOML`]) so both targets open
//! the same model without filesystem access.

pub mod decimate;
pub mod deploy;
pub mod live;
pub mod panes;
pub mod remote;
pub mod sim;
pub mod site;
pub mod state;
pub mod verdict;

use eframe::egui;

use state::AppState;

/// The application: all mutable state plus the `egui_tiles` layout.
pub struct AludaApp {
    /// Model, diagnostics, run results — everything the panes act on.
    pub state: AppState,
    tree: egui_tiles::Tree<panes::Pane>,
}

impl AludaApp {
    /// Create an app editing the given TOML model source.
    pub fn with_source(source: String) -> Self {
        Self {
            state: AppState::with_source(source),
            tree: panes::default_tree(),
        }
    }

    /// One frame of the full application UI. Shared verbatim by the eframe
    /// entry point and the egui_kittest harness.
    pub fn show(&mut self, ui: &mut egui::Ui) {
        // Collect finished scenario runs first so every pane sees them
        // this frame (on wasm this also pumps one queued run — see `sim`).
        let finished = self.state.runner.poll(ui.ctx());
        let received_any = !finished.is_empty();
        for result in finished {
            self.state.insert_result(result);
        }
        // When a batch just drained and any verdict is FAIL, focus the
        // Scope on the first failing run (PDR 3b) — the outlier, not
        // whichever run happened to finish last.
        if received_any
            && self.state.runner.in_flight() == 0
            && let Some(failing) = self.state.first_failing_run()
        {
            self.state.selected_run = Some(failing);
        }
        // The template load and the deploy's event stream are pumped here
        // rather than from the Deploy pane, so both keep making progress
        // while the user is looking at another tab (`crate::deploy`).
        self.state.deploy.poll(ui.ctx());
        // And the live telemetry, for the same reason and in the same
        // place: a monitor must keep collecting while the operator is in
        // the Editor, so a trace is not full of holes wherever they
        // looked away (`crate::live`).
        self.state.live.poll(ui.ctx());
        let mut behavior = panes::PaneBehavior {
            state: &mut self.state,
        };
        self.tree.ui(&mut behavior, ui);
    }
}

impl Default for AludaApp {
    /// An app editing the embedded reference robot model.
    fn default() -> Self {
        Self::with_source(state::DEFAULT_MODEL_TOML.to_owned())
    }
}

impl eframe::App for AludaApp {
    fn ui(&mut self, ui: &mut egui::Ui, _frame: &mut eframe::Frame) {
        self.show(ui);
    }
}
