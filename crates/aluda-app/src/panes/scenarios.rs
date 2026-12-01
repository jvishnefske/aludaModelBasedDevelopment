//! Scenarios pane: the reference scenarios with Run buttons, verdicts and
//! metrics.
//!
//! Rows come from [`aluda_sim::robot::reference_scenarios`] (TC-1..TC-4).
//! Each row has a Run button; Run All enqueues the lot. Completed runs
//! show an explicit verdict (PDR 2a) judged by [`crate::verdict`]: green
//! "pass", amber "expected fail (pass)" for the spec-mandated TC-3
//! failure demonstration, red "fail" otherwise — plus a "saturated all
//! run" note when the wheel commands never left the limit. Clicking a
//! scenario's name selects its run in the Scope pane (PDR 3b).
//!
//! Metric columns show `final_error_m`, `time_to_within_2cm_s`, `n_lim`
//! and the full-rate recorder digest (always computed from the
//! undecimated traces — the Scope pane's display decimation never feeds
//! back into these numbers).

use eframe::egui;

use crate::state::AppState;
use crate::verdict::{Verdict, saturated_all_run, verdict};

/// Amber for the "expected fail (pass)" verdict: a pass, but notable.
const AMBER: egui::Color32 = egui::Color32::from_rgb(0xff, 0xbf, 0x47);

pub fn ui(state: &mut AppState, ui: &mut egui::Ui) {
    let scenarios = aluda_sim::robot::reference_scenarios();

    ui.horizontal(|ui| {
        if ui.button("Run All").clicked() {
            state.runner.enqueue(scenarios.clone(), ui.ctx());
        }
        if state.runner.in_flight() > 0 {
            ui.spinner();
            ui.label(format!("running - {} pending", state.runner.in_flight()));
        }
    });
    ui.separator();

    // Row clicks select the run in the Scope; collected locally because
    // the rows borrow `state` while rendering.
    let mut select: Option<String> = None;

    egui::ScrollArea::both()
        .id_salt("scenarios_scroll")
        .show(ui, |ui| {
            egui::Grid::new("scenarios_grid")
                .striped(true)
                .num_columns(7)
                .show(ui, |ui| {
                    ui.strong("scenario");
                    ui.strong("run");
                    ui.strong("verdict");
                    ui.strong("final_error [m]");
                    ui.strong("t_2cm [s]");
                    ui.strong("n_lim");
                    ui.strong("digest");
                    ui.end_row();

                    for s in &scenarios {
                        let is_selected = state.selected_run.as_deref() == Some(s.name.as_str());
                        if ui.selectable_label(is_selected, &s.name).clicked() {
                            select = Some(s.name.clone());
                        }
                        if ui.button("Run").clicked() {
                            state.runner.enqueue(vec![s.clone()], ui.ctx());
                        }
                        if let Some(r) = state.result_for(&s.name) {
                            let v = verdict(&r.report);
                            let color = match v {
                                Verdict::Pass => egui::Color32::LIGHT_GREEN,
                                Verdict::ExpectedFail => AMBER,
                                Verdict::Fail { .. } => egui::Color32::LIGHT_RED,
                            };
                            ui.horizontal(|ui| {
                                ui.colored_label(color, v.label());
                                if saturated_all_run(&r.report, s.t_end_s) {
                                    ui.weak("saturated all run");
                                }
                            });
                            ui.monospace(format!("{:.6}", r.report.final_error_m));
                            ui.monospace(match r.report.time_to_within_2cm_s {
                                Some(t) => format!("{t:.4}"),
                                None => "-".to_owned(),
                            });
                            ui.monospace(r.report.n_lim.to_string());
                            ui.monospace(format!("{:016x}", r.report.digest));
                        } else {
                            ui.label("-");
                            ui.label("-");
                            ui.label("-");
                            ui.label("-");
                            ui.label("-");
                        }
                        ui.end_row();
                    }
                });
        });

    if select.is_some() {
        state.selected_run = select;
    }
}
