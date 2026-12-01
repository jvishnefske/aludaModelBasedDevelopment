//! Issues pane: all parse/lower diagnostics as a table.
//!
//! Columns: severity, stable code, span (byte range plus computed
//! `line:col` from the current source) and message. Clicking a span link
//! stores a jump target the Editor pane honors on its next frame (see the
//! Editor module docs for the scrolling limitation).

use eframe::egui;

use crate::state::{AppState, line_col};

pub fn ui(state: &mut AppState, ui: &mut egui::Ui) {
    if state.diags.is_empty() {
        ui.label("no issues");
        return;
    }

    let mut jump: Option<usize> = None;
    egui::ScrollArea::both()
        .id_salt("issues_scroll")
        .show(ui, |ui| {
            egui::Grid::new("issues_grid")
                .striped(true)
                .num_columns(4)
                .show(ui, |ui| {
                    ui.strong("severity");
                    ui.strong("code");
                    ui.strong("span");
                    ui.strong("message");
                    ui.end_row();

                    for diag in &state.diags {
                        match diag.severity {
                            aluda_model::Severity::Error => {
                                ui.colored_label(egui::Color32::LIGHT_RED, "error");
                            }
                            aluda_model::Severity::Warning => {
                                ui.colored_label(egui::Color32::YELLOW, "warning");
                            }
                        }
                        ui.monospace(&diag.code);
                        match &diag.span {
                            Some(span) => {
                                let (line, col) = line_col(&state.source, span.start);
                                let text =
                                    format!("{}..{} ({line}:{col})", span.start, span.end);
                                if ui.link(text).clicked() {
                                    jump = Some(span.start);
                                }
                            }
                            None => {
                                ui.label("-");
                            }
                        }
                        ui.label(&diag.msg);
                        ui.end_row();
                    }
                });
        });

    if jump.is_some() {
        state.jump_to = jump;
    }
}
