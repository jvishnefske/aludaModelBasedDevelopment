# Middleware ABI pin

aluda payloads run inside [`jvishnefske/middleware`](https://github.com/jvishnefske/middleware)
(checked out as a sibling directory, `../middleware`). **We pin the
contract, not a commit**: the workspace builds against whatever
`../middleware` checkout is present (CI tracks its `main`), and this file
records the ABI surface aluda is written against. If the constants below
change upstream, that is a contract break and must be handled per the
upgrade policy — a stale commit hash alone is not.

## Pinned contract (ABI 10)

From `../middleware/src/wasm_abi.rs`:

| Constant | Value | Where |
| --- | --- | --- |
| `ABI_VERSION` | `10` | `src/wasm_abi.rs:217` |
| `MAX_MESSAGE` | `512` bytes | `src/wasm_abi.rs:233` |
| `FUEL_PER_CALL` | `1_000_000` | `src/wasm_abi.rs:241` |
| `MIN_TICK_MS` | `10` | `src/wasm_abi.rs:244` |

The ABI is append-only by design: each revision is a superset of the
previous one, and the runtime checks imports by name and signature, so a
payload built for revision `n` loads on firmware implementing `>= n`.
aluda emits against revision 10 (which added the `manifest` import).

## Build-dependency policy

- **Build (payload-side) deps are limited to** `wire-core` and
  `state-table` — both `no_std + alloc`, suitable for code that ends up
  inside a payload or its toolchain.
- **`wasm-host` and `payload-sim` are dev/SIL-side only**: they host and
  simulate payloads for acceptance testing and must never be linked into
  payload-producing code paths.

## Upgrade policy

A middleware ABI bump (any change to `ABI_VERSION` or the constants
above) requires:

1. Regenerating all aluda payloads against the new ABI.
2. Re-running the full SIL/HIL acceptance spine (see `design-rust.md`,
   areas `AL-SIL-*` / `AL-HIL-*`) before any deployment.

## Snapshot at time of writing

- Date: 2026-11-30
- `git -C ../middleware rev-parse --short HEAD` → `7c085b7`
- `wire-core` version: `26.11.25` (path dep, compiles cleanly from this
  workspace as `cargo check -p aluda-lower`)

This hash is informational — a record of what was on disk when this
contract was written down — not a pin.

## Spec alignment

Use-case spec v0.3 §7.1 ("What the target is, and the contract it is pinned to", RL-007) now states this same contract normatively — ABI 10 (append-only), `mw.channels` v1 (16 channels, names 1–24 of `a-z0-9_`), 512-byte messages, 1M fuel per call, 10 ms minimum tick — plus the upgrade policy and the clarification that TGT-10's "ABI 5" refers to the `serve` import's introduction revision, not a separate protocol.

## What the payload pipeline consumes (M2a)

The shared-core payload generator (`aluda_lower::payload_gen` +
`aluda-codegen-wasm`) builds against these middleware surfaces:

- **mw-payload SDK ABI**: generated crates depend on the payload SDK at
  `../middleware/payloads/sdk` and export the ABI-10 entry points; the
  runtime's name-and-signature import check is what makes the append-only
  guarantee usable.
- **`mw.channels` v1**: each image declares three channels — `pose` (in,
  24 bytes), `goal` (in, 16 bytes), `wheels` (out, 16 bytes), all
  `DataKind::Bytes` — bound at load time to the keys `robot/pose`,
  `robot/goal`, `robot/wheels`.
- **`Binding` bytes**: `aluda-codegen-wasm` encodes a
  `middleware::loader::binding::Binding` (channel → key map plus the
  image's SHA-256) as `binding.bin`; the same bytes drive the in-process
  `wasm_host::Payload::instantiate_bound` in SIL tests and `mwctl bind`
  on hardware.
- **Reproducibility wrapper**: builds reuse the upstream
  `../middleware/payloads` release recipe (opt-level `z`, lto, abort,
  strip, fixed memory layout, `--remap-path-prefix`) with the vendored
  multi-root `scripts/rustc-stable-metadata.sh` as `RUSTC_WRAPPER`, so
  the emitted `payload.wasm` is byte-identical across checkout paths;
  `manifest.json` records the provenance (artifact SHA-256s, `rustc
  -Vv`, baked parameter bit patterns, pinned `libm`).
