//! Deploy pane: produce the payload image in the page, say exactly what
//! is about to be signed, and hand it to the browser to sign and upload.
//!
//! Top to bottom the pane answers four questions, in the order a user
//! needs them answered:
//!
//! 1. **Can this browser deploy at all?** Web Serial and JSPI are Chrome
//!    and Edge desktop only. When they are absent the pane says so in
//!    plain words and offers no deploy action (AL-WEB-07,
//!    `unsupported_browser_is_reported`) — it is a limitation of the
//!    browser, not a failure of the app, and the message says what still
//!    works.
//! 2. **What would be deployed?** The resolved controller parameters
//!    ([`crate::deploy::resolved_params`], the simulator's own
//!    resolution), and a Generate action that patches them into the
//!    template with [`aluda_payload_image::patch`] — the same function
//!    the native build driver calls, so the bytes are the bytes
//!    (AL-WEB-03). The pane then shows the image size, its SHA-256, the
//!    parameter-block offset, the `binding.bin` size and the three
//!    channel→key mappings.
//! 3. **Where did the template come from?** Its origin and its SHA-256,
//!    so what is about to be signed is attributable.
//! 4. **Deploy.** One action, then progress and a single final result.
//!
//! Generation is offered on *every* browser, including one that cannot
//! deploy: patching an image is pure computation and useful on its own
//! (the bytes can be flashed from the desktop with `aluda deploy`). Only
//! the signing-and-upload action depends on the browser.
//!
//! Refusals from [`aluda_payload_image::ImageError`] are shown verbatim.
//! They are instructions ("this is not an aluda payload template: …
//! rebuild the template with `aluda build --template`"), and a paraphrase
//! would drop the instruction.

use eframe::egui;

use crate::deploy::{self, Capabilities, TemplateState};
use crate::state::AppState;

/// Amber for a limitation that is not an error — same colour the
/// Scenarios pane uses for its "expected fail (pass)" verdict.
const AMBER: egui::Color32 = egui::Color32::from_rgb(0xff, 0xbf, 0x47);

/// What a click asked for, applied after the render borrow ends.
enum Action {
    Generate,
    Deploy,
    Scenario(Option<String>),
}

pub fn ui(state: &mut AppState, ui: &mut egui::Ui) {
    let params = deploy::resolved_params(state);
    let caps = state.deploy.backend.capabilities();
    // Scenario names come from the parsed model (as the Scenarios pane's
    // sweeps section takes them), so the picker offers what the model
    // actually declares.
    let scenarios: Vec<String> = state
        .model
        .as_ref()
        .map(|m| m.scenarios.iter().map(|s| s.name.clone()).collect())
        .unwrap_or_default();

    let mut action: Option<Action> = None;
    egui::ScrollArea::both()
        .id_salt("deploy_scroll")
        .show(ui, |ui| {
            // `&mut`: the Device section owns the passphrase field.
            let deploy = &mut state.deploy;
            browser_support(ui, caps);
            ui.separator();
            parameters(
                ui,
                &params,
                deploy.scenario.as_deref(),
                &scenarios,
                &mut action,
            );
            ui.separator();
            payload(ui, deploy, &mut action);
            ui.separator();
            template(ui, deploy);
            ui.separator();
            device(ui, deploy, caps, &mut action);
        });

    match action {
        Some(Action::Generate) => state.deploy.generate(params),
        Some(Action::Deploy) => state.deploy.deploy(),
        Some(Action::Scenario(name)) => {
            // The payload belongs to the parameters it was patched to;
            // changing them must not leave a stale image on screen.
            state.deploy.scenario = name;
            state.deploy.generated = None;
            state.deploy.gen_error = None;
        }
        None => {}
    }
}

/// Section 1: what this browser can do (AL-WEB-07).
fn browser_support(ui: &mut egui::Ui, caps: Capabilities) {
    ui.strong("Browser support");
    ui.monospace(format!(
        "Web Serial: {} · JSPI: {} · secure context: {}",
        yes_no(caps.web_serial),
        yes_no(caps.jspi),
        yes_no(caps.secure_context),
    ));
    if caps.can_deploy() {
        // Deliberately not worded with the deploy button's own label: the
        // UI tests assert the *absence* of that label on an unsupported
        // browser, and a status line echoing it would mask the regression.
        ui.colored_label(
            egui::Color32::LIGHT_GREEN,
            "this browser can deploy over Web Serial",
        );
    } else {
        ui.colored_label(AMBER, deploy::unsupported_message(caps));
    }
}

/// Section 2a: the parameters the image would carry, and which scenario's
/// overrides they were resolved with.
fn parameters(
    ui: &mut egui::Ui,
    params: &aluda_robot_core::CtrlParams,
    selected: Option<&str>,
    scenarios: &[String],
    action: &mut Option<Action>,
) {
    ui.strong("Controller parameters");
    ui.horizontal_wrapped(|ui| {
        ui.label("overrides:");
        if ui
            .selectable_label(selected.is_none(), "(model only)")
            .clicked()
        {
            *action = Some(Action::Scenario(None));
        }
        for name in scenarios {
            if ui
                .selectable_label(selected == Some(name.as_str()), name)
                .clicked()
            {
                *action = Some(Action::Scenario(Some(name.clone())));
            }
        }
    });

    let values = aluda_payload_image::param_values(params);
    egui::Grid::new("deploy_params")
        .striped(true)
        .num_columns(2)
        .show(ui, |ui| {
            // PARAM_NAMES order is the parameter block's wire format, so
            // the pane lists them in exactly the order the image does.
            for (name, value) in aluda_payload_image::PARAM_NAMES.iter().zip(values) {
                ui.monospace(*name);
                ui.monospace(format!("{value}"));
                ui.end_row();
            }
        });
}

/// Section 2b: the Generate action and what it produced.
fn payload(ui: &mut egui::Ui, deploy: &deploy::DeployState, action: &mut Option<Action>) {
    ui.strong("Payload");
    match deploy.template.state() {
        TemplateState::Loading => {
            ui.horizontal(|ui| {
                ui.spinner();
                ui.label("loading the payload template");
            });
        }
        TemplateState::Failed(text) => {
            // Verbatim: an ImageError says what to rebuild.
            ui.colored_label(egui::Color32::LIGHT_RED, text);
            ui.weak("no payload can be produced without a template");
        }
        TemplateState::Ready(_) => {
            if ui.button("Generate payload").clicked() {
                *action = Some(Action::Generate);
            }
        }
    }

    if let Some(text) = &deploy.gen_error {
        ui.colored_label(egui::Color32::LIGHT_RED, text);
    }
    let Some(generated) = &deploy.generated else {
        return;
    };
    let offset = deploy.template.loaded().map_or(0, |t| t.offset);
    ui.monospace(format!("image: {} bytes", generated.image.len()));
    ui.monospace(format!("sha256: {}", deploy::hex(&generated.sha256)));
    ui.monospace(format!(
        "parameter block at offset {offset} ({} bytes)",
        aluda_payload_image::PARAM_BLOCK_LEN
    ));
    ui.monospace(format!("binding.bin: {} bytes", generated.binding.len()));
    for (channel, key) in aluda_payload_image::CHANNEL_KEYS {
        ui.monospace(format!("{channel} -> {key}"));
    }
}

/// Section 3: where the template came from, and its digest.
fn template(ui: &mut egui::Ui, deploy: &deploy::DeployState) {
    ui.strong("Template");
    match deploy.template.loaded() {
        Some(t) => {
            ui.monospace(format!("origin: {}", t.origin));
            ui.monospace(format!("template sha256: {}", deploy::hex(&t.sha256)));
            ui.monospace(format!(
                "parameter block located at offset {} of {} bytes",
                t.offset,
                t.bytes.len()
            ));
        }
        None => {
            ui.weak("no template loaded");
        }
    }
}

/// Section 4: the deploy action, its progress and its single result.
fn device(
    ui: &mut egui::Ui,
    deploy: &mut deploy::DeployState,
    caps: Capabilities,
    action: &mut Option<Action>,
) {
    ui.strong("Device");
    if !caps.can_deploy() {
        // No action at all on a browser that cannot deploy: offering a
        // button that can only fail is worse than offering none.
        ui.weak("deploying needs Web Serial (see Browser support above)");
        return;
    }
    if deploy.generated.is_none() {
        ui.weak("generate the payload first");
        return;
    }
    // The passphrase protects the encrypted backup of a key this browser
    // does not have yet; a key already in IndexedDB ignores it. Shown
    // rather than hidden because middleware refuses to create a key it
    // cannot back up: a non-extractable key cannot be escrowed later, so
    // losing it means a trip to the board with BOOT held.
    ui.horizontal(|ui| {
        ui.label("Backup passphrase");
        ui.add(
            egui::TextEdit::singleline(&mut deploy.passphrase)
                .password(true)
                .hint_text("first use only")
                .desired_width(140.0),
        );
    });
    ui.add_enabled_ui(!deploy.in_flight, |ui| {
        if ui.button("Sign and upload").clicked() {
            *action = Some(Action::Deploy);
        }
    });
    if let Some((done, total)) = deploy.progress {
        // `total` is the image length, so zero would mean an empty image;
        // guarded anyway because it arrives from JavaScript.
        let fraction = if total == 0 {
            0.0
        } else {
            done as f32 / total as f32
        };
        ui.add(
            egui::ProgressBar::new(fraction)
                .desired_width(220.0)
                .text(format!("{done}/{total} bytes")),
        );
    }
    for note in &deploy.notes {
        ui.weak(note);
    }
    match &deploy.result {
        Some(Ok(outcome)) => {
            ui.colored_label(egui::Color32::LIGHT_GREEN, "deployed");
            ui.monospace(describe_outcome(outcome));
        }
        Some(Err(text)) => {
            ui.colored_label(egui::Color32::LIGHT_RED, format!("deploy failed: {text}"));
        }
        None => {
            if deploy.in_flight {
                ui.horizontal(|ui| {
                    ui.spinner();
                    ui.label("deploying");
                });
            }
        }
    }
}

/// How a finished deploy is summarised.
///
/// Every field is optional: an unsigned upload (an unclaimed board, or
/// firmware predating `sys/trust`) has no version and no fingerprint, and
/// saying "unsigned" is the honest reading of that.
fn describe_outcome(outcome: &deploy::DeployOutcome) -> String {
    let mut parts = Vec::new();
    match outcome.version {
        Some(v) => parts.push(format!("signed version {v}")),
        None => parts.push("unsigned".to_owned()),
    }
    if let Some(fingerprint) = &outcome.fingerprint {
        parts.push(format!("key {fingerprint}"));
    }
    if let Some(node) = &outcome.node_id {
        parts.push(format!("node {node}"));
    }
    parts.join(" · ")
}

/// Capability flags read as words, not as `true`/`false`.
fn yes_no(flag: bool) -> &'static str {
    if flag { "yes" } else { "no" }
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

    use super::*;
    use crate::deploy::DeployOutcome;

    #[test]
    fn yes_no_reads_as_words() {
        assert_eq!(yes_no(true), "yes");
        assert_eq!(yes_no(false), "no");
    }

    #[test]
    fn an_outcome_names_the_version_the_key_and_the_node() {
        assert_eq!(
            describe_outcome(&DeployOutcome {
                version: Some(12),
                fingerprint: Some("0123456789abcdef".to_owned()),
                node_id: Some("00000000000000a1".to_owned()),
            }),
            "signed version 12 · key 0123456789abcdef · node 00000000000000a1"
        );
        // An unsigned upload says so rather than implying a signature.
        assert_eq!(describe_outcome(&DeployOutcome::default()), "unsigned");
        assert_eq!(
            describe_outcome(&DeployOutcome {
                version: None,
                fingerprint: None,
                node_id: Some("00000000000000a1".to_owned()),
            }),
            "unsigned · node 00000000000000a1"
        );
    }
}
