//! egui_kittest UI tests for the aluda editor (native only; driven through
//! accesskit queries, no wgpu snapshot rendering).

#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

use aluda_app::AludaApp;
use aluda_model::Severity;
use eframe::egui;
use egui_kittest::Harness;
use egui_kittest::kittest::Queryable as _;

/// Harness over the full production UI ([`AludaApp::show`]).
///
/// The accessibility completeness check is disabled: panes contain
/// intentionally unnamed widgets (the plot, grid filler labels); the tests
/// only need the query tree, which is built regardless.
fn harness(app: AludaApp) -> Harness<'static, AludaApp> {
    Harness::builder()
        .with_size(egui::Vec2::new(1400.0, 900.0))
        .with_accessibility_check(false)
        .build_ui_state(|ui, app: &mut AludaApp| app.show(ui), app)
}

#[test]
fn app_loads_robot_model() {
    let mut h = harness(AludaApp::default());
    h.run_ok();

    let state = &h.state().state;
    assert!(state.model.is_some(), "default model must parse");
    assert!(state.ir.is_some(), "default model must lower");
    assert!(
        !state.diags.iter().any(|d| d.severity == Severity::Error),
        "default model must have no error diags: {:?}",
        state.diags
    );

    // The ModelTree pane shows the robot blocks as `name (kind)` headers.
    h.get_by_label_contains("plant (plant)");
    h.get_by_label_contains("controller (controller)");
}

/// A model whose only defect is a connection into a port that does not
/// exist: `parse_with_diags` emits a spanned `dangling-connection` error.
const DANGLING_SRC: &str = r#"schema_version = 1
name = "broken_model"

[[components]]
name = "a"
kind = "plant"
outputs = [{ name = "out" }]

[[components]]
name = "b"
kind = "controller"
inputs = [{ name = "inp" }]

[[connections]]
from = "a.out"
to = "b.nope"
"#;

#[test]
fn issues_panel_shows_diag() {
    let mut h = harness(AludaApp::with_source(DANGLING_SRC.to_owned()));
    h.run_ok();

    let span_text = {
        let state = &h.state().state;
        let diag = state
            .diags
            .iter()
            .find(|d| d.code == "dangling-connection")
            .expect("dangling-connection diag must be reported");
        let span = diag.span.clone().expect("the diag must carry a span");
        format!("{}..{}", span.start, span.end)
    };

    // The Issues pane lists the code and the span (byte range + line:col).
    h.get_by_label_contains("dangling-connection");
    h.get_by_label_contains(&span_text);
}

#[test]
fn scenarios_run_tc1() {
    let mut h = harness(AludaApp::default());
    h.run_ok();

    // The Scenarios pane is tabbed behind the ModelTree; bring it up.
    h.get_by_label("Scenarios").click();
    h.run_ok();

    // Rows render in `reference_scenarios()` order, so the first Run
    // button belongs to tc1_nominal ("Run All" has a different label and
    // is not matched by the exact-label query).
    let run_buttons = h.get_all_by_label("Run");
    let tc1_run = run_buttons.into_iter().next().expect("a Run button");
    tc1_run.click();

    // The run executes on a background thread; pump frames (bounded) until
    // its result lands in the app state.
    let mut done = false;
    for _ in 0..500 {
        h.run_ok();
        if h.state().state.result_for("tc1_nominal").is_some() {
            done = true;
            break;
        }
        std::thread::sleep(std::time::Duration::from_millis(10));
    }
    assert!(done, "tc1_nominal did not finish within the pump budget");

    // And the Scenarios pane now shows the run's metrics, straight from
    // the full-rate recorder digest.
    let digest_text = {
        let result = h.state().state.result_for("tc1_nominal").unwrap();
        format!("{:016x}", result.report.digest)
    };
    h.run_ok();
    h.get_by_label_contains(&digest_text);
}
