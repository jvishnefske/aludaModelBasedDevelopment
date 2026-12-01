# Aluda Model-Based Development - Makefile
# Rust workspace targets (see design-rust.md); cargo runs inside the nix dev shell.

.PHONY: all test coverage lint wasm clean help

# Default target
all: lint test

# Run the full Rust test suite (includes the traceability guard).
test:
	nix develop -c cargo test --workspace

# Coverage lane: no Rust coverage tooling is wired yet, so this runs the
# test suite. Swap in cargo-llvm-cov here once it is added to the flake.
coverage:
	nix develop -c cargo test --workspace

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
	@echo "  make coverage  - Run the test suite (coverage tooling not wired yet)"
	@echo "  make lint      - Run cargo clippy with warnings denied"
	@echo "  make wasm      - Build wasm32 targets (aluda-sim, aluda-app)"
	@echo "  make clean     - Remove build artifacts"
	@echo "  make all       - Run lint and test (default)"
	@echo "  make help      - Show this help message"
