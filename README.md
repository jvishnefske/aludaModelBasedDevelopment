# Aluda: Model-Based Development for Robotics and Control Systems

**Define your system in TOML. Simulate it deterministically. Build and deploy wasm payloads through a SIL/HIL spine.**

Aluda is a model-based development (MBD) environment implemented as a Rust workspace. Engineers describe components, signals, and state machines in a TOML system model, run them through a deterministic simulation kernel, and lower them to reproducible wasm payloads that execute on the middleware runtime — verified lock-step in software-in-the-loop (SIL) and on real nodes in hardware-in-the-loop (HIL).

## Quick Start

```bash
# Enter the dev shell (pinned Rust toolchain, wasm32 target, trunk)
nix develop

# Run the full test suite (includes the requirement-traceability guard)
make test            # = nix develop -c cargo test --workspace

# Lint with warnings denied
make lint            # = nix develop -c cargo clippy --workspace --all-targets -- -D warnings

# Run the CLI
nix develop -c cargo run -p aluda-cli -- --help

# Build the wasm targets (sim kernel + egui app)
make wasm
```

The workspace depends on a sibling checkout of [`middleware`](https://github.com/jvishnefske/middleware) at `../middleware` (path dependencies; compatibility contract in `docs/middleware-pin.md`).

## Key Features

- **TOML System Models**: Components, ports, connections, and state machines defined declaratively (`models/robot.toml`, `models/thermostat.toml`) with spanned diagnostics on parse. Params and ports take an optional `unit = "m/s^2"` — units are schema data (propagated onto signals for plot labeling, with a warning when connected ports disagree), and params also accept a compact `params = { kv = 0.8 }` table alongside the verbose array-of-tables form (which remains the one that carries units)
- **Deterministic Simulation**: Fixed-step kernel with bit-identical reruns, validated against normative spec goldens (`golden/`)
- **Parameter Sweeps / Monte-Carlo**: `aluda sweep` runs every cell of a declared `[[sweeps]]` batch — a cartesian grid over parameter axes, or seeded Monte-Carlo draws reproducible from the recorded seed — and prints a per-cell table with a worst-case summary; the app runs the same sweeps into a cell results grid
- **State Machines via `state-table`**: Thermostat reference machine executed through the middleware crate's dispatch semantics (parity record in `docs/python-parity.md`)
- **Reproducible wasm Payloads**: Model lowering and codegen produce bit-reproducible wasm images for the middleware runtime
- **SIL/HIL Spine**: Lock-step software-in-the-loop comparison against the reference kernel, and signed deploy/HIL evidence on a posix-node
- **Requirement Traceability**: Every requirement in `design-rust.md` names a test; a CI guard fails if the test does not exist

## What's next: Phase 2, the fleet rung

Milestones M0–M6 are complete — the ladder runs from a deterministic
simulation (rung C1) through lock-step SIL (C3) to a signed deploy and a
wall-clock verdict on a local node (C5). Phase 2 extends it to
authenticated remote nodes and into the browser:

| | |
| --- | --- |
| **M7** | `aluda deploy` to a *remote* node through a mutual-TLS mesh router, with a C6 verdict and evidence record |
| **M8** | `aluda-app` in the browser, generating the payload in-page and deploying over Web Serial with a non-extractable WebCrypto key |
| **M9** | the browser to a remote node over an authenticated mesh endpoint, with live telemetry beside the sim trace |
| **M10** | a fleet view, or a PIL rung — decided with evidence |

`docs/fleet-rung.md` is the architecture record: the trust model (three
keys doing three different jobs), what is local and what is remote, the
failure modes, and the decisions already taken. `TODO.md` tracks status;
`design-rust.md` holds the planned requirement lines.

## Architecture

```
TOML Model --> aluda-model --> aluda-ir --> aluda-sim (reference kernel)
                                  |
                             aluda-lower --> wasm payload --> aluda-sil (lock-step)
                                                                 |
                                                            aluda-hil (posix-node)
```

## Project Structure

```
aluda/
├── crates/
│   ├── aluda-model/     # TOML system model parser + state machines
│   ├── aluda-ir/        # Intermediate representation
│   ├── aluda-sim/       # Deterministic simulation kernel (native + wasm32)
│   ├── aluda-lower/     # Model lowering to payload programs
│   ├── aluda-codegen-wasm/  # Reproducible wasm payload generation
│   ├── aluda-robot-core/    # Shared robot controller core
│   ├── aluda-sil/       # Lock-step software-in-the-loop harness
│   ├── aluda-hil/       # Hardware-in-the-loop on posix-node
│   ├── aluda-app/       # egui editor/scenario app (trunk wasm build)
│   └── aluda-cli/       # aluda CLI + traceability guard
├── models/              # System models (robot.toml, thermostat.toml)
├── golden/              # Golden simulation outputs
├── docs/                # middleware pin, fleet rung, Python parity, spec review
├── .claude/workflows/   # Agent workflows (see below)
└── design-rust.md       # Requirement -> test traceability
```

## Agent workflows

`.claude/workflows/` holds the repo's multi-agent workflows, invoked by name
from Claude Code (`Workflow({name: "..."})`). They encode the conventions a
fresh agent would otherwise have to rediscover — `nix develop -c` for every
cargo invocation, never editing a golden to make a test pass, and the
sequencing the shared `target/` dir forces.

Note that `cargo fmt` is now a merge gate (the `Format` job), so the tree is
kept rustfmt-clean; the workflow files still carry the older "never run cargo
fmt" rule and need updating. Always scope it to the ten members with `-p`
(`make fmt`): `cargo fmt --all` follows the `../middleware` path dependencies
and rewrites that sibling checkout.

| Workflow | Use |
| --- | --- |
| `aluda-feature` | One increment end to end: scout verified anchors → implement → adversarially verify (mutation-testing the new tests) → sync `design-rust.md` traceability. Pass `args` = a description of the increment and its exit gate. Never commits. |
| `aluda-gate` | Read-only pre-push sweep: tests, clippy, wasm32, trunk, CLI smoke and the HIL rig in the one order they can safely run, plus a concurrent docs/traceability/hygiene audit, reported as a pass/fail table. |

## Requirements

- Nix (flakes enabled) — provides the pinned Rust 1.95.0 toolchain, wasm32 target, and trunk
- A sibling checkout of `middleware` at `../middleware`

## License

MIT License - See [LICENSE](LICENSE) for details.
