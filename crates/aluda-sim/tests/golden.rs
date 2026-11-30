//! Golden-data acceptance tests for the differential-drive reference model
//! (spec TC-1..TC-4), plus determinism and recorder-contract tests.

#![allow(clippy::unwrap_used, clippy::expect_used, clippy::panic)]

use aluda_sim::robot::{reference_scenarios, run_scenario};
use aluda_sim::{RunReport, Scenario};

const GOLDEN: &str = include_str!("../../../golden/robot.toml");
const TOL: f64 = 1e-9;

fn scenario(name: &str) -> Scenario {
    reference_scenarios()
        .into_iter()
        .find(|s| s.name == name)
        .unwrap()
}

fn golden_table(name: &str) -> toml::Table {
    let root: toml::Table = GOLDEN.parse().unwrap();
    root.get(name)
        .and_then(|v| v.as_table())
        .cloned()
        .unwrap_or_else(|| panic!("golden table {name} missing"))
}

fn assert_matches_golden(name: &str) -> RunReport {
    let (report, _rec) = run_scenario(&scenario(name));
    let g = golden_table(name);
    let num = |key: &str| -> f64 {
        g.get(key)
            .and_then(toml::Value::as_float)
            .unwrap_or_else(|| panic!("golden {name}.{key} missing"))
    };
    assert!((report.final_error_m - num("final_error_m")).abs() <= TOL);
    assert!((report.path_length_m - num("path_length_m")).abs() <= TOL);
    assert!((report.wheel_limit_time_s - num("wheel_limit_time_s")).abs() <= TOL);
    assert!((report.final_heading_rad - num("final_heading_rad")).abs() <= TOL);
    match g.get("time_to_within_2cm_s").and_then(toml::Value::as_float) {
        Some(gt) => {
            let t = report.time_to_within_2cm_s.unwrap();
            assert!((t - gt).abs() <= TOL);
        }
        None => assert!(report.time_to_within_2cm_s.is_none()),
    }
    let gd = g
        .get("digest")
        .and_then(toml::Value::as_str)
        .map(|s| u64::from_str_radix(s.trim_start_matches("0x"), 16).unwrap())
        .unwrap();
    assert_eq!(report.digest, gd, "digest mismatch for {name}");
    report
}

#[test]
fn tc1_matches_golden() {
    assert_matches_golden("tc1_nominal");
}

#[test]
fn tc2_matches_golden() {
    assert_matches_golden("tc2_goal_behind");
}

#[test]
fn tc3_matches_golden() {
    assert_matches_golden("tc3_weak_motors");
}

#[test]
fn tc4_matches_golden() {
    assert_matches_golden("tc4_low_turn_gain");
}

#[test]
fn tc3_wmax4_fails_to_converge() {
    let (report, _) = run_scenario(&scenario("tc3_weak_motors"));
    assert!(report.final_error_m > 0.3);
    assert!(report.time_to_within_2cm_s.is_none());
    assert!(report.wheel_limit_time_s >= 14.0);
}

#[test]
fn determinism_two_runs_bitexact() {
    let s = scenario("tc1_nominal");
    let (r1, rec1) = run_scenario(&s);
    let (r2, rec2) = run_scenario(&s);
    assert_eq!(r1.digest, r2.digest);
    assert_eq!(rec1.digest(), rec2.digest());
    assert_eq!(r1, r2);
}

#[test]
fn override_does_not_persist_across_runs() {
    let fresh_tc1 = run_scenario(&scenario("tc1_nominal")).0;
    let _tc3 = run_scenario(&scenario("tc3_weak_motors")).0;
    let tc1_after = run_scenario(&scenario("tc1_nominal")).0;
    assert_eq!(tc1_after, fresh_tc1);
}

#[test]
fn recorder_preserves_source_signal_names() {
    let (_, rec) = run_scenario(&scenario("tc1_nominal"));
    assert_eq!(rec.names(), vec!["x", "y", "theta", "wL_cmd", "wR_cmd", "rho"]);
}

/// Regenerate golden/robot.toml: prints the TOML to stdout.
/// Run with: cargo test -p aluda-sim golden_regen -- --ignored --nocapture
#[test]
#[ignore]
fn golden_regen() {
    println!("# Provisional golden data for the diff-drive reference model (TC-1..TC-4).");
    println!("# RK4 plant dt=1ms, ZOH controller 10ms, independent wheel clamp (RL-015),");
    println!("# angle wrap into (-pi, pi], all math via libm. Digest: FNV-1a over f64 bits.");
    for s in reference_scenarios() {
        let (r, _) = run_scenario(&s);
        println!();
        println!("[{}]", s.name);
        println!("final_error_m = {:?}", r.final_error_m);
        match r.time_to_within_2cm_s {
            Some(t) => println!("time_to_within_2cm_s = {t:?}"),
            None => println!("# time_to_within_2cm_s: none (never converged)"),
        }
        println!("path_length_m = {:?}", r.path_length_m);
        println!("wheel_limit_time_s = {:?}", r.wheel_limit_time_s);
        println!("final_heading_rad = {:?}", r.final_heading_rad);
        println!("digest = \"0x{:016x}\"", r.digest);
    }
}
