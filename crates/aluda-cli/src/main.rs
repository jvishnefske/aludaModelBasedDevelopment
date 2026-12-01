//! `aluda` — model-based development CLI.
//!
//! Subcommands: `check` (parse a model and report diagnostics), `sim`
//! (run one robot reference scenario), `batch` (run all reference
//! scenarios with a determinism self-check; `--sil` runs them through
//! the `aluda-sil` harness with the real payload.wasm in the loop),
//! `build` (generate and build the three reference wasm payload images
//! with `aluda-codegen-wasm`).

use std::process::ExitCode;

use clap::{Parser, Subcommand};

#[derive(Parser)]
#[command(name = "aluda", version, about = "aluda model-based development")]
struct Cli {
    #[command(subcommand)]
    cmd: Cmd,
}

#[derive(Subcommand)]
enum Cmd {
    /// Parse a model file and print diagnostics.
    Check {
        /// Path to the model file (TOML).
        model: std::path::PathBuf,
    },
    /// Run one robot reference scenario and print its report.
    Sim {
        /// Scenario name (see `aluda batch` for the full list).
        #[arg(long)]
        scenario: String,
    },
    /// Run every reference scenario and print a metric table.
    Batch {
        /// Run through the SIL harness: the built payload.wasm images in
        /// the loop (rung C3 bit-checked per tick), with a fuel column.
        #[arg(long)]
        sil: bool,
    },
    /// Build the three reference wasm payload images (default, wmax4,
    /// kw1), each with payload.wasm, binding.bin and manifest.json.
    Build {
        /// Output directory (one subdirectory per parameter set).
        #[arg(short, long, default_value = "target/aluda-payloads")]
        output: std::path::PathBuf,
    },
}

fn main() -> ExitCode {
    match Cli::parse().cmd {
        Cmd::Check { model } => cmd_check(&model),
        Cmd::Sim { scenario } => cmd_sim(&scenario),
        Cmd::Batch { sil: false } => cmd_batch(),
        Cmd::Batch { sil: true } => cmd_batch_sil(),
        Cmd::Build { output } => cmd_build(&output),
    }
}

fn cmd_check(path: &std::path::Path) -> ExitCode {
    let src = match std::fs::read_to_string(path) {
        Ok(src) => src,
        Err(err) => {
            eprintln!("error: cannot read {}: {err}", path.display());
            return ExitCode::FAILURE;
        }
    };
    // `parse_with_diags`, not `parse`: the convenience wrapper drops
    // warning-only diagnostics, and `check` must surface every diagnostic
    // (PDR 2a -- "ok" must mean no findings, not merely no errors).
    let (_model, diags) = aluda_model::parse_with_diags(&src);
    if diags.is_empty() {
        println!("{}: ok", path.display());
        ExitCode::SUCCESS
    } else {
        let mut errors = 0usize;
        let mut warnings = 0usize;
        for diag in &diags {
            let severity = match diag.severity {
                aluda_model::Severity::Error => {
                    errors += 1;
                    "error"
                }
                aluda_model::Severity::Warning => {
                    warnings += 1;
                    "warning"
                }
            };
            match &diag.span {
                Some(span) => println!(
                    "{severity}[{}] bytes {}..{}: {}",
                    diag.code, span.start, span.end, diag.msg
                ),
                None => println!("{severity}[{}]: {}", diag.code, diag.msg),
            }
        }
        println!(
            "{}: {errors} error(s), {warnings} warning(s)",
            path.display()
        );
        if errors > 0 {
            ExitCode::FAILURE
        } else {
            ExitCode::SUCCESS
        }
    }
}

fn print_report(report: &aluda_sim::RunReport) {
    let within = report
        .time_to_within_2cm_s
        .map_or_else(|| "never".to_owned(), |t| format!("{t:.3}"));
    println!("scenario             : {}", report.scenario);
    println!("final_error_m        : {:.6}", report.final_error_m);
    println!("time_to_within_2cm_s : {within}");
    println!("path_length_m        : {:.6}", report.path_length_m);
    println!("n_lim                : {}", report.n_lim);
    println!("wheel_limit_time_s   : {:.6}", report.wheel_limit_time_s);
    println!("final_heading_rad    : {:.6}", report.final_heading_rad);
    println!("min_distance_m       : {:.6}", report.min_distance_m);
    println!("digest               : {:#018x}", report.digest);
}

fn cmd_sim(name: &str) -> ExitCode {
    let scenarios = aluda_sim::robot::reference_scenarios();
    let Some(scenario) = scenarios.iter().find(|s| s.name == name) else {
        eprintln!("error: no reference scenario named {name:?}; available:");
        for s in &scenarios {
            eprintln!("  {}", s.name);
        }
        return ExitCode::FAILURE;
    };
    let (report, _recorder) = aluda_sim::robot::run_scenario(scenario);
    print_report(&report);
    ExitCode::SUCCESS
}

fn cmd_batch() -> ExitCode {
    let scenarios = aluda_sim::robot::reference_scenarios();
    if scenarios.is_empty() {
        eprintln!("error: no reference scenarios registered");
        return ExitCode::FAILURE;
    }
    println!(
        "{:<24} {:>14} {:>10} {:>12} {:>6} {:>8} {:>12} {:>12} {:>18} {:>5}",
        "scenario",
        "final_err_m",
        "t_2cm_s",
        "path_m",
        "n_lim",
        "wlim_s",
        "heading",
        "min_dist",
        "digest",
        "det"
    );
    let mut nondeterministic = 0usize;
    for scenario in &scenarios {
        let (report, _) = aluda_sim::robot::run_scenario(scenario);
        // Cheap determinism self-check: a second run must reproduce the digest.
        let (rerun, _) = aluda_sim::robot::run_scenario(scenario);
        let deterministic = rerun.digest == report.digest;
        if !deterministic {
            nondeterministic += 1;
        }
        let within = report
            .time_to_within_2cm_s
            .map_or_else(|| "never".to_owned(), |t| format!("{t:.3}"));
        println!(
            "{:<24} {:>14.6} {:>10} {:>12.6} {:>6} {:>8.2} {:>12.6} {:>12.6} {:#018x} {:>5}",
            report.scenario,
            report.final_error_m,
            within,
            report.path_length_m,
            report.n_lim,
            report.wheel_limit_time_s,
            report.final_heading_rad,
            report.min_distance_m,
            report.digest,
            if deterministic { "ok" } else { "FAIL" }
        );
    }
    if nondeterministic > 0 {
        eprintln!("error: {nondeterministic} scenario(s) produced differing digests on re-run");
        return ExitCode::FAILURE;
    }
    ExitCode::SUCCESS
}

/// `aluda batch --sil`: the same table as `batch`, but every scenario
/// runs through `aluda_sil::run_scenario_sil` with the matching payload
/// image in the loop, plus a fuel column (`max_call`, RL-019) and the
/// same determinism re-run check. Images come from `ALUDA_SIL_WASM` or
/// are built into `target/aluda-payloads`.
fn cmd_batch_sil() -> ExitCode {
    let root = match aluda_sil::ensure_images(std::path::Path::new("target/aluda-payloads")) {
        Ok(root) => root,
        Err(err) => {
            eprintln!("error: {err}");
            return ExitCode::FAILURE;
        }
    };
    let scenarios = aluda_sim::robot::reference_scenarios();
    println!(
        "{:<24} {:>14} {:>10} {:>12} {:>6} {:>8} {:>12} {:>12} {:>18} {:>9} {:>5}",
        "scenario",
        "final_err_m",
        "t_2cm_s",
        "path_m",
        "n_lim",
        "wlim_s",
        "heading",
        "min_dist",
        "digest",
        "fuel_max",
        "det"
    );
    let mut nondeterministic = 0usize;
    for scenario in &scenarios {
        let run = |label: &str| -> Option<aluda_sil::SilRun> {
            let dir = match aluda_sil::image_dir_for(&root, scenario) {
                Ok(dir) => dir,
                Err(err) => {
                    eprintln!("error: {}: {err}", scenario.name);
                    return None;
                }
            };
            match aluda_sil::run_scenario_sil(scenario, &dir) {
                Ok(run) => Some(run),
                Err(err) => {
                    eprintln!("error: {} ({label}): {err}", scenario.name);
                    None
                }
            }
        };
        let Some(run1) = run("first run") else {
            return ExitCode::FAILURE;
        };
        // Determinism self-check: a second SIL run must reproduce the digest.
        let Some(rerun) = run("re-run") else {
            return ExitCode::FAILURE;
        };
        let deterministic = rerun.report.digest == run1.report.digest;
        if !deterministic {
            nondeterministic += 1;
        }
        let report = &run1.report;
        let within = report
            .time_to_within_2cm_s
            .map_or_else(|| "never".to_owned(), |t| format!("{t:.3}"));
        println!(
            "{:<24} {:>14.6} {:>10} {:>12.6} {:>6} {:>8.2} {:>12.6} {:>12.6} {:#018x} {:>9} {:>5}",
            report.scenario,
            report.final_error_m,
            within,
            report.path_length_m,
            report.n_lim,
            report.wheel_limit_time_s,
            report.final_heading_rad,
            report.min_distance_m,
            report.digest,
            run1.fuel.max_call,
            if deterministic { "ok" } else { "FAIL" }
        );
    }
    if nondeterministic > 0 {
        eprintln!("error: {nondeterministic} scenario(s) produced differing digests on re-run");
        return ExitCode::FAILURE;
    }
    ExitCode::SUCCESS
}

fn cmd_build(output: &std::path::Path) -> ExitCode {
    match aluda_codegen_wasm::build_all(output) {
        Ok(sets) => {
            for set in &sets {
                println!(
                    "{:<8} sha256={} size={} bytes -> {}",
                    set.name,
                    set.wasm_sha256,
                    set.wasm_size,
                    set.wasm.display()
                );
            }
            ExitCode::SUCCESS
        }
        Err(err) => {
            eprintln!("error: {err}");
            ExitCode::FAILURE
        }
    }
}
