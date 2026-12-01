//! Scope pane: traces of the selected run, min-max decimated for display.
//!
//! Signal checkboxes pick which traces to plot (`x` and `y` by default).
//! DISPLAY decimation only (SIM-09): each trace is min-max bucketed down
//! to about 2x the plot's pixel width before being handed to `egui_plot`,
//! so the 15,001-sample full-rate traces are never fed raw every frame.
//! Metrics and digests are always computed upstream from the full-rate
//! recorder data; nothing decimated ever flows back.

use eframe::egui;
use egui_plot::{Legend, Line, Plot, PlotPoints};

use crate::decimate::min_max_decimate;
use crate::state::AppState;

pub fn ui(state: &mut AppState, ui: &mut egui::Ui) {
    if state.results.is_empty() {
        ui.label("no runs yet - run a scenario");
        return;
    }

    // Run picker. Falls back to the first completed run.
    let mut selected = state
        .selected_run
        .clone()
        .filter(|name| state.result_for(name).is_some())
        .unwrap_or_else(|| state.results[0].name.clone());
    egui::ComboBox::from_id_salt("scope_run_picker")
        .selected_text(selected.clone())
        .show_ui(ui, |ui| {
            for r in &state.results {
                ui.selectable_value(&mut selected, r.name.clone(), &r.name);
            }
        });
    state.selected_run = Some(selected.clone());

    // Signal checkboxes. Names are collected first because toggling needs
    // `&mut state` while the run result borrows `&state`.
    let names: Vec<String> = match state.result_for(&selected) {
        Some(r) => r.recorder.names().iter().map(|s| (*s).to_owned()).collect(),
        None => return,
    };
    ui.horizontal_wrapped(|ui| {
        for name in &names {
            let mut on = state.enabled_signals.iter().any(|s| s == name);
            if ui.checkbox(&mut on, name).changed() {
                if on {
                    state.enabled_signals.push(name.clone());
                } else {
                    state.enabled_signals.retain(|s| s != name);
                }
            }
        }
    });

    // Display decimation budget: ~2 samples per plot pixel.
    let max_points = (ui.available_width().max(64.0) as usize) * 2;

    let Some(run) = state.result_for(&selected) else {
        return;
    };
    let mut lines = Vec::new();
    for name in &names {
        if !state.enabled_signals.iter().any(|s| s == name) {
            continue;
        }
        if let Some(trace) = run.recorder.trace(name) {
            let points = min_max_decimate(trace, max_points);
            lines.push(Line::new(name.clone(), PlotPoints::from(points)));
        }
    }

    Plot::new("scope_plot")
        .legend(Legend::default())
        .x_axis_label("t [s]")
        .y_axis_label("value")
        .show(ui, |plot_ui| {
            for line in lines {
                plot_ui.line(line);
            }
        });
}
