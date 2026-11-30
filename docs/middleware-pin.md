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
