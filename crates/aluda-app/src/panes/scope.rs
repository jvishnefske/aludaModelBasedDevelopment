//! Scope pane: traces of the selected run, grouped by unit, min-max
//! decimated for display.
//!
//! Signal checkboxes pick which traces to plot (`x` and `y` by default).
//! The PDR review (3a) found that plotting `x [m]`, `theta [rad]` and
//! `w [rad/s]` on one unlabeled "value" axis made the traces unreadable,
//! so enabled signals are grouped by unit: one plot per unit, stacked
//! vertically, y-axis labeled with the unit. The x-axes are linked (same
//! `t` range, shared cursor) through an `egui_plot` link group so panning
//! or zooming one plot pans them all. Units are resolved from the lowered
//! IR's [`aluda_ir::SignalInfo`] (name match); recorder-only traces that
//! never appear as model signals fall back to a static map (`v` → `m/s`,
//! `omega` → `rad/s`), and unknowns land in an "other" group.
//!
//! DISPLAY decimation only (SIM-09): each trace is min-max bucketed down
//! to about 2x the plot's pixel width before being handed to `egui_plot`,
//! so the 15,001-sample full-rate traces are never fed raw every frame.
//! Metrics and digests are always computed upstream from the full-rate
//! recorder data; nothing decimated ever flows back.

use eframe::egui;
use egui_plot::{Legend, Line, Plot, PlotPoints};

use crate::decimate::min_max_decimate;
use crate::state::AppState;

/// Static units for recorder-only traces that have no model signal (the
/// controller's internal commanded values, recorded held).
fn fallback_unit(name: &str) -> Option<&'static str> {
    match name {
        "v" => Some("m/s"),
        "omega" => Some("rad/s"),
        _ => None,
    }
}

/// Unit group for a trace name: the lowered IR's signal unit when the name
/// matches a model signal, else the static fallback, else `"other"`.
fn unit_for(state: &AppState, name: &str) -> String {
    if let Some(ir) = &state.ir
        && let Some(sig) = ir.signals.iter().find(|s| s.name == name)
        && let Some(unit) = &sig.unit
    {
        return unit.clone();
    }
    fallback_unit(name).unwrap_or("other").to_owned()
}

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

    // Group enabled signals by unit, preserving recorder trace order both
    // for the groups (first-seen unit order) and within each group. Empty
    // groups never arise: a group exists only because a trace landed in it.
    let mut groups: Vec<(String, Vec<String>)> = Vec::new();
    for name in &names {
        if !state.enabled_signals.iter().any(|s| s == name) {
            continue;
        }
        let unit = unit_for(state, name);
        if let Some((_, members)) = groups.iter_mut().find(|(u, _)| *u == unit) {
            members.push(name.clone());
        } else {
            groups.push((unit, vec![name.clone()]));
        }
    }
    if groups.is_empty() {
        ui.label("no signals enabled");
        return;
    }

    // Display decimation budget: ~2 samples per plot pixel.
    let max_points = (ui.available_width().max(64.0) as usize) * 2;

    let Some(run) = state.result_for(&selected) else {
        return;
    };

    // One plot per unit group, stacked vertically; x-axes linked (bounds
    // and cursor) so all groups always show the same t range.
    let n_groups = groups.len();
    let heading_h = ui.text_style_height(&egui::TextStyle::Body) + ui.spacing().item_spacing.y;
    let plot_h = (ui.available_height() / n_groups as f32 - heading_h).max(64.0);
    let x_link = egui::Id::unique("scope_x_link");

    for (unit, members) in &groups {
        ui.strong(format!("[{unit}]"));
        let mut lines = Vec::new();
        for name in members {
            if let Some(trace) = run.recorder.trace(name) {
                let points = min_max_decimate(trace, max_points);
                lines.push(Line::new(name.clone(), PlotPoints::from(points)));
            }
        }
        Plot::new(("scope_plot", unit))
            .legend(Legend::default())
            .height(plot_h)
            .x_axis_label("t [s]")
            .y_axis_label(unit)
            .link_axis(x_link, [true, false])
            .link_cursor(x_link, [true, false])
            .show(ui, |plot_ui| {
                for line in lines {
                    plot_ui.line(line);
                }
            });
    }
}
