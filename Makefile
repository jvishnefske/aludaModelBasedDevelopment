# Aluda Model-Based Development - Makefile
# Rust workspace targets (see design-rust.md); cargo runs inside the nix dev shell.

.PHONY: all test coverage fmt fmt-check lint wasm clean help

# The eleven workspace members, named one by one. `cargo fmt --all` follows
# the ../middleware path dependencies and would rewrite that sibling
# checkout, so formatting is always scoped with -p.
MEMBERS := -p aluda-model -p aluda-ir -p aluda-robot-core -p aluda-sim \
           -p aluda-lower -p aluda-payload-image -p aluda-codegen-wasm \
           -p aluda-sil -p aluda-hil -p aluda-app -p aluda-cli

# Line-coverage floor, kept in step with the CI Coverage job. A ratchet:
# raise it as coverage improves, never lower it to get green.
#
# 82 since M8 (measured 82.43%, up from 79.74%). Note the C6 mesh tests
# need a container runtime: with one, coverage is 79.74%; without one they
# skip and it falls to about 76%, so `make coverage` on a machine with no
# docker fails the floor. That is the honest reading -- the uncovered lines
# really are uncovered there -- and CI's runners always have a daemon.
COVERAGE_FLOOR := 82

# Everything CI gates, in the order it can safely run (one target dir).
all: fmt-check lint test

# Run the full Rust test suite (includes the traceability guard).
test:
	nix develop -c cargo test --workspace

# Line coverage, gated on the same floor as CI. ../middleware is a path
# dependency with its own coverage gate in its own CI, so its tree is not
# part of this number.
# CARGO_PROFILE_DEV_DEBUG=line-tables-only, as CI sets: coverage maps
# counters to lines, so full DWARF is dead weight. Measured: 12 GB of
# instrumented artifacts become 4.8 GB, with the same 82.4% line figure.
coverage:
	CARGO_PROFILE_DEV_DEBUG=line-tables-only nix develop -c cargo llvm-cov --workspace --no-report
	nix develop -c cargo llvm-cov report --summary-only \
		--ignore-filename-regex '/middleware/' --fail-under-lines $(COVERAGE_FLOOR)

# Format the members in place.
fmt:
	nix develop -c cargo fmt $(MEMBERS)

# The CI Format gate.
fmt-check:
	nix develop -c cargo fmt --check $(MEMBERS)

# Clippy with warnings denied.
lint:
	nix develop -c cargo clippy --workspace --all-targets -- -D warnings

# Build the wasm32 targets: sim kernel and the egui app.
wasm:
	nix develop -c cargo build --target wasm32-unknown-unknown -p aluda-sim -p aluda-app

# Clean build artifacts
clean:
	nix develop -c cargo clean
	rm -rf crates/aluda-app/dist

# Help target
help:
	@echo "Aluda Model-Based Development - Available targets:"
	@echo ""
	@echo "  make test      - Run cargo test across the workspace"
	@echo "  make coverage  - Line coverage, gated on the floor CI uses"
	@echo "  make fmt       - Format the workspace members"
	@echo "  make fmt-check - The CI Format gate"
	@echo "  make lint      - Run cargo clippy with warnings denied"
	@echo "  make wasm      - Build wasm32 targets (aluda-sim, aluda-app)"
	@echo "  make clean     - Remove build artifacts"
	@echo "  make all       - Run fmt-check, lint and test (default)"
	@echo "  make help      - Show this help message"
