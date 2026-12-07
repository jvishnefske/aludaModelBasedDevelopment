//! `aluda-pil` — run rung C4 against a target's physical model.
//!
//! # Why this is its own binary
//!
//! Not a subcommand of `aluda`. The interpreter under `wasm-host` is
//! chosen at **build** time and wasmi wins when both backends are
//! enabled, so a binary that could run both rungs would run C3 twice. The
//! rung is a property of the binary, and so the binary is the rung. The
//! same reasoning makes `crates/aluda-pil` its own cargo workspace
//! (`docs/fleet-rung.md` §12.5).
//!
//! # Usage
//!
//! ```text
//! aluda-pil                      # every scenario, every micro target
//! aluda-pil --target rp2040       # one target
//! aluda-pil --scenario tc1_nominal
//! aluda-pil --list                # the shipped physical models
//! ```
//!
//! Exit status is FAILURE when a run diverges, blows the fuel budget, or
//! does not fit the target it was judged against. An **unknown** row — a
//! characteristic nobody has measured — is printed as `unknown` with what
//! would resolve it, and does not make the run a pass or a failure. It is
//! the one thing a PIL run cannot answer without the board.
//!
//! The reference images are not built here (`aluda_pil::images_root`):
//! run `cargo run -p aluda -- build -o target/aluda-payloads` in the
//! parent workspace first, or set `ALUDA_SIL_WASM`.

use std::process::ExitCode;

use aluda_rung::physical::{Interpreter, PhysicalModel, RowStatus, load, shipped};
use aluda_sim::robot::reference_scenarios;

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut target: Option<String> = None;
    let mut scenario: Option<String> = None;
    let mut list = false;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--list" => list = true,
            "--target" | "--scenario" => {
                let Some(value) = args.get(i + 1) else {
                    eprintln!("error: {} needs a value", args[i]);
                    return ExitCode::FAILURE;
                };
                if args[i] == "--target" {
                    target = Some(value.clone());
                } else {
                    scenario = Some(value.clone());
                }
                i += 1;
            }
            "-h" | "--help" => {
                println!(
                    "aluda-pil — rung C4 (processor in the loop, wasm-micro)\n\n\
                     \x20 --target <name>      one physical model (models/targets/<name>.toml)\n\
                     \x20 --scenario <name>    one reference scenario\n\
                     \x20 --list               the shipped physical models\n"
                );
                return ExitCode::SUCCESS;
            }
            other => {
                eprintln!("error: unknown argument {other:?} (try --help)");
                return ExitCode::FAILURE;
            }
        }
        i += 1;
    }

    if list {
        return cmd_list();
    }
    cmd_run(target.as_deref(), scenario.as_deref())
}

fn cmd_list() -> ExitCode {
    let names = match shipped() {
        Ok(n) => n,
        Err(e) => {
            eprintln!("error: {e}");
            return ExitCode::FAILURE;
        }
    };
    println!("{:<14} {:<8} {}", "target", "interp", "provenance");
    for name in names {
        match load(&name) {
            Ok(m) => println!(
                "{:<14} {:<8} {}",
                m.name,
                m.interpreter.to_string(),
                m.provenance.source()
            ),
            Err(e) => {
                eprintln!("error: {e}");
                return ExitCode::FAILURE;
            }
        }
    }
    ExitCode::SUCCESS
}

/// The targets to judge against: the named one, or every shipped model
/// this build can honestly speak for (the `micro` ones).
fn targets(named: Option<&str>) -> Result<Vec<PhysicalModel>, String> {
    match named {
        Some(name) => load(name).map(|m| vec![m]).map_err(|e| e.to_string()),
        None => {
            let names = shipped().map_err(|e| e.to_string())?;
            let mut models = Vec::new();
            for name in names {
                let m = load(&name).map_err(|e| e.to_string())?;
                if m.interpreter == Interpreter::Micro {
                    models.push(m);
                }
            }
            Ok(models)
        }
    }
}

fn cmd_run(target: Option<&str>, scenario: Option<&str>) -> ExitCode {
    let images = match aluda_pil::images_root() {
        Ok(root) => root,
        Err(e) => {
            eprintln!(
                "error: rung C4 needs the reference payload images: {e}\n\
                 build them with `cargo run -p aluda -- build -o target/aluda-payloads` in the \
                 parent workspace, or point ALUDA_SIL_WASM at an `aluda build -o` root"
            );
            return ExitCode::FAILURE;
        }
    };
    let models = match targets(target) {
        Ok(m) if m.is_empty() => {
            eprintln!("error: no physical model to judge against");
            return ExitCode::FAILURE;
        }
        Ok(m) => m,
        Err(e) => {
            eprintln!("error: {e}");
            return ExitCode::FAILURE;
        }
    };
    let scenarios: Vec<_> = reference_scenarios()
        .into_iter()
        .filter(|s| scenario.is_none_or(|name| s.name == name))
        .collect();
    if scenarios.is_empty() {
        eprintln!("error: no reference scenario named {scenario:?}");
        return ExitCode::FAILURE;
    }

    println!(
        "rung {} — the payload in the loop on the `{}` interpreter, plant simulated",
        aluda_pil::RUNG,
        aluda_pil::BACKEND
    );

    let mut ok = true;
    let mut unknowns = 0usize;
    for model in &models {
        println!("\n=== {} ({})", model.name, model.provenance.source());
        if !model.golden_applies() {
            println!(
                "    note: this model overlays the plant, so golden/robot.toml is not its \
                 baseline"
            );
        }
        for s in &scenarios {
            let dir = match aluda_rung::image_dir_for(&images, s) {
                Ok(d) => d,
                Err(e) => {
                    eprintln!("error: {}: {e}", s.name);
                    ok = false;
                    continue;
                }
            };
            match aluda_pil::run_scenario_pil_for(s, &dir, model) {
                Ok(run) => {
                    println!(
                        "  {:<18} fuel max_call {:>7}  total {:>10}  {}",
                        s.name,
                        run.run.fuel.max_call,
                        run.run.fuel.total,
                        if run.pass() { "fits" } else { "DOES NOT FIT" }
                    );
                    for row in &run.verdict.rows {
                        let status = match &row.status {
                            RowStatus::Pass => "pass".to_string(),
                            RowStatus::Fail => "FAIL".to_string(),
                            RowStatus::NotApplicable => "n/a".to_string(),
                            RowStatus::Unknown(_) => "unknown".to_string(),
                        };
                        println!(
                            "      {:<20} {:>12} / {:<12} {status}",
                            row.name, row.measured, row.limit
                        );
                    }
                    for row in run.verdict.unknowns() {
                        unknowns += 1;
                        if let RowStatus::Unknown(why) = &row.status {
                            println!("      {} is unknown: {why}", row.name);
                        }
                    }
                    ok &= run.pass();
                }
                Err(e) => {
                    eprintln!("  {:<18} FAILED: {e}", s.name);
                    ok = false;
                }
            }
        }
    }

    if unknowns > 0 {
        println!(
            "\n{unknowns} row(s) could not be computed and are reported as unknown, not as a \
             pass: see models/targets/README.md"
        );
    }
    if ok {
        println!("overall: PASS");
        ExitCode::SUCCESS
    } else {
        println!("overall: FAIL");
        ExitCode::FAILURE
    }
}
