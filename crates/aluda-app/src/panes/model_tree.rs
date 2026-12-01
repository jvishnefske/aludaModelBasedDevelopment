//! ModelTree pane: the lowered IR as a selectable tree.
//!
//! One collapsing header per block (in the IR's stable topological order),
//! containing the signals the block drives and the block's parameters.
//! Clicking a row remembers a selection id (`block:…`, `signal:…`,
//! `param:…`) in [`AppState::selected_node`]. When lowering failed the
//! pane shows a note instead and points at the Issues pane.

use eframe::egui;

use crate::state::AppState;

pub fn ui(state: &mut AppState, ui: &mut egui::Ui) {
    let Some(ir) = &state.ir else {
        ui.label("model has errors - fix the source in the Editor (see Issues)");
        return;
    };

    // The IR is borrowed from `state` while rows render, so clicks are
    // collected locally and applied after the borrow ends.
    let mut clicked: Option<String> = None;
    let selected = state.selected_node.clone();
    let is_sel = |id: &str| selected.as_deref() == Some(id);

    egui::ScrollArea::both()
        .id_salt("model_tree_scroll")
        .show(ui, |ui| {
            for block in &ir.blocks {
                let block_id = format!("block:{}", block.name);
                let header = format!("{} ({})", block.name, block.kind);
                egui::CollapsingHeader::new(header)
                    .id_salt(("model_tree_block", block.id.0))
                    .default_open(true)
                    .show(ui, |ui| {
                        for sig in ir.signals.iter().filter(|s| s.source.0 == block.id) {
                            let sig_id = format!("signal:{}", sig.name);
                            let label = format!(
                                "signal {} ({} -> {} sink(s))",
                                sig.name,
                                sig.source.1,
                                sig.sinks.len()
                            );
                            if ui.selectable_label(is_sel(&sig_id), label).clicked() {
                                clicked = Some(sig_id);
                            }
                        }
                        let prefix = format!("{}.", block.name);
                        for (path, value) in
                            ir.params.iter().filter(|(p, _)| p.starts_with(&prefix))
                        {
                            let param_id = format!("param:{path}");
                            let label = format!("{path} = {value}");
                            if ui.selectable_label(is_sel(&param_id), label).clicked() {
                                clicked = Some(param_id);
                            }
                        }
                        if ui
                            .selectable_label(is_sel(&block_id), "(select block)")
                            .clicked()
                        {
                            clicked = Some(block_id);
                        }
                    });
            }
            let model_params: Vec<_> = ir
                .params
                .iter()
                .filter(|(p, _)| p.starts_with("model."))
                .collect();
            if !model_params.is_empty() {
                egui::CollapsingHeader::new("model params")
                    .id_salt("model_tree_model_params")
                    .default_open(true)
                    .show(ui, |ui| {
                        for (path, value) in model_params {
                            let param_id = format!("param:{path}");
                            let label = format!("{path} = {value}");
                            if ui.selectable_label(is_sel(&param_id), label).clicked() {
                                clicked = Some(param_id);
                            }
                        }
                    });
            }
        });

    if clicked.is_some() {
        state.selected_node = clicked;
    }
}
