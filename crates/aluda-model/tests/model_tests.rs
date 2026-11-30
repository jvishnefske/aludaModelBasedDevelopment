#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

use aluda_model::{parse, parse_with_diags, Severity};

const ROBOT: &str = include_str!("../../../models/robot.toml");

#[test]
fn robot_model_parses_clean() {
    let (model, diags) = parse_with_diags(ROBOT);
    assert!(diags.is_empty(), "expected zero diags, got: {diags:#?}");
    let m = model.expect("robot model must parse");
    assert_eq!(m.schema_version, 1);
    assert_eq!(m.name, "diffdrive_go_to_goal");
    assert_eq!(m.components.len(), 2);
    assert_eq!(m.components[0].name, "plant");
    assert_eq!(m.components[0].kind, "plant");
    assert_eq!(m.components[1].name, "controller");
    assert_eq!(m.connections.len(), 5);
    assert_eq!(m.scenarios.len(), 4);
    assert_eq!(m.scenarios[0].name, "tc1_nominal");
    assert!((m.scenarios[0].t_end_s - 15.0).abs() < f64::EPSILON);
    // Goal is a scenario INPUT (RL-011): set for TC-2 only.
    assert_eq!(m.scenarios[0].goal, None);
    assert_eq!(m.scenarios[1].goal, Some((-1.5, -1.0)));
    // All ports log by default.
    assert!(m.components.iter().all(|c| c
        .inputs
        .iter()
        .chain(c.outputs.iter())
        .all(|p| p.log)));
    assert!(parse(ROBOT).is_ok());
}

#[test]
fn unknown_key_yields_spanned_warning() {
    let src = "schema_version = 1\nname = \"m\"\nbogus_key = 3\n";
    let (model, diags) = parse_with_diags(src);
    assert!(model.is_some(), "warnings alone must not fail the parse");
    let w = diags
        .iter()
        .find(|d| d.code == "unknown-key")
        .expect("expected an unknown-key diag");
    assert_eq!(w.severity, Severity::Warning);
    let span = w.span.clone().expect("unknown-key diag must carry a span");
    assert!(
        src[span.clone()].contains("bogus_key"),
        "span {span:?} should cover the unknown key, got {:?}",
        &src[span.clone()]
    );
    // parse() still succeeds: Err iff any Error-severity diag.
    assert!(parse(src).is_ok());
}

#[test]
fn missing_required_key_yields_spanned_error() {
    // Component missing its required `kind`.
    let src = "schema_version = 1\nname = \"m\"\n\n[[components]]\nname = \"plant\"\n";
    let diags = parse(src).expect_err("missing key must be an error");
    let e = diags
        .iter()
        .find(|d| d.code == "missing-key")
        .expect("expected a missing-key diag");
    assert_eq!(e.severity, Severity::Error);
    assert!(e.span.is_some(), "missing-key diag must carry a span");
    assert!(e.msg.contains("kind"), "msg should name the key: {}", e.msg);
}

#[test]
fn dangling_connection_is_error() {
    let src = r#"
schema_version = 1
name = "m"

[[components]]
name = "a"
kind = "plant"
outputs = [{ name = "o" }]

[[components]]
name = "b"
kind = "controller"
inputs = [{ name = "i" }]

[[connections]]
from = "a.nope"
to = "b.i"

[[connections]]
from = "a.o"
to = "ghost.i"
"#;
    let diags = parse(src).expect_err("dangling endpoints must be errors");
    let dangling: Vec<_> = diags
        .iter()
        .filter(|d| d.code == "dangling-connection")
        .collect();
    assert_eq!(dangling.len(), 2, "both bad endpoints reported: {diags:#?}");
    assert!(dangling.iter().all(|d| d.severity == Severity::Error));
    assert!(dangling.iter().all(|d| d.span.is_some()));
}

#[test]
fn duplicate_signal_name_is_error() {
    let src = r#"
schema_version = 1
name = "m"

[[components]]
name = "a"
kind = "plant"
outputs = [{ name = "o1" }, { name = "o2" }]

[[components]]
name = "b"
kind = "controller"
inputs = [{ name = "i1" }, { name = "i2" }]

[[connections]]
from = "a.o1"
to = "b.i1"
signal = "s"

[[connections]]
from = "a.o2"
to = "b.i2"
signal = "s"
"#;
    let diags = parse(src).expect_err("duplicate signal names must be errors");
    let e = diags
        .iter()
        .find(|d| d.code == "signal-collision")
        .expect("expected a signal-collision diag");
    assert_eq!(e.severity, Severity::Error);
}

#[test]
fn type_error_yields_spanned_error() {
    let src = "schema_version = 1\nname = 42\n";
    let diags = parse(src).expect_err("type error must fail");
    let e = diags
        .iter()
        .find(|d| d.code == "type-error")
        .expect("expected a type-error diag");
    assert!(e.span.is_some());
    let span = e.span.clone().unwrap();
    assert!(src[span].contains("42"));
}

#[test]
fn all_diags_are_collected_not_first_only() {
    // One unknown key (warning), one missing name (error), one bad version (error).
    let src = "schema_version = 7\nmystery = true\n";
    let diags = parse(src).expect_err("errors present");
    assert!(diags.iter().any(|d| d.code == "schema-version"));
    assert!(diags.iter().any(|d| d.code == "missing-key"));
    assert!(diags.iter().any(|d| d.code == "unknown-key"));
}

#[test]
fn uppercase_signal_name_warns() {
    // SIG-09 (RL-010): channel-bound identifiers must match [a-z0-9_]{1,24};
    // other identifiers should. The parser warns (the must/error case lands
    // with lowering, M2).
    let src = r#"
schema_version = 1
name = "m"

[[components]]
name = "plant"
kind = "plant"
params = [{ name = "Kv", value = 0.8 }]
outputs = [{ name = "wL_cmd" }]

[[components]]
name = "ctl"
kind = "controller"
inputs = [{ name = "i1" }]

[[connections]]
from = "plant.wL_cmd"
to = "ctl.i1"
signal = "Speed"
"#;
    let (model, diags) = parse_with_diags(src);
    assert!(model.is_some(), "identifier warnings alone must not fail the parse");
    let warns: Vec<_> = diags
        .iter()
        .filter(|d| d.code == "identifier-charset")
        .collect();
    assert!(
        warns.iter().all(|d| d.severity == Severity::Warning),
        "{warns:#?}"
    );
    // One each for the param `Kv`, the port `wL_cmd`, and the signal `Speed`.
    assert_eq!(warns.len(), 3, "{warns:#?}");
    assert!(warns.iter().any(|d| d.msg.contains("`Kv`")));
    assert!(warns.iter().any(|d| d.msg.contains("`wL_cmd`")));
    assert!(warns.iter().any(|d| d.msg.contains("`Speed`")));
    for w in &warns {
        assert!(w.span.is_some(), "identifier-charset diags carry spans");
    }
    // Clean lowercase names stay silent: the robot model has zero diags
    // (asserted in robot_model_parses_clean).
    assert!(parse(src).is_ok(), "warnings alone must not fail parse()");
}
