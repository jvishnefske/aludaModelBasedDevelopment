# aluda rust rewrite — design traceability

Requirement → test traceability for the Rust rewrite, in the middleware
style: every requirement line names the test that demonstrates it, and
the CI guard `trace_every_requirement_has_a_test`
(`crates/aluda-cli/tests/traceability.rs`) parses this file and fails if
any named test does not exist as a `fn` under `crates/*/src` or
`crates/*/tests`. This replaces the Python repo's `assert True`
ISO-26262 placeholder with a real check.

Line grammar (checked by the guard):

```
- [ ] AL-<AREA>-<NN> <description> — <test_name>
```

Areas: MOD (model), IR, SIM (simulation), LWR (lowering), GEN (codegen),
APP (editor app), SIL / HIL (acceptance spine), FLT (fleet / remote
deploy), WEB (browser app and browser deploy), TRC (traceability).

A requirement only takes the checkbox grammar above once the test it
names exists — the guard checks `- [ ]` lines as strictly as `- [x]`
ones, so a planned requirement written that way fails CI. Phase 2's
planned requirements therefore live in their own section below, in a
deliberately different grammar, and move up into `## Requirements` with
`- [x]` and the em-dash separator as each milestone lands. The guard
`planned_requirements_do_not_use_the_checkbox_grammar` keeps the two
sections from being confused.

## Requirements

- [x] AL-MOD-01 robot model parses clean — robot_model_parses_clean
- [x] AL-MOD-02 unknown keys produce spanned warnings — unknown_key_yields_spanned_warning
- [x] AL-MOD-03 dangling connections rejected — dangling_connection_is_error
- [x] AL-IR-01 signal names preserved through lowering — recorder_name_table_preserves_source_signal_names
- [x] AL-SIM-01 TC-1 nominal matches golden — tc1_matches_golden
- [x] AL-SIM-02 TC-2 goal-behind matches golden — tc2_matches_golden
- [x] AL-SIM-03 two runs bit-identical — determinism_two_runs_bitexact
- [x] AL-SIM-04 TC-3 weak motors fails per §4.3 v0.3 verdict — tc3_wmax4_fails_to_converge
- [x] AL-SIM-05 TC-4 low gain matches golden — tc4_matches_golden
- [x] AL-SIM-06 overrides are transient per run — override_does_not_persist_across_runs
- [x] AL-TRC-01 every requirement has a named test — trace_every_requirement_has_a_test
- [x] AL-SIM-07 rung G against normative spec goldens — rung_g_matches_spec_goldens
- [x] AL-MOD-04 identifier contract warning — uppercase_signal_name_warns
- [x] AL-GEN-01 payload bit-equals host controller via wasm-host load — payload_builds_and_loads
- [x] AL-GEN-02 payload mw.channels section correct — payload_mw_channels_section
- [x] AL-GEN-03 payload double build is reproducible — payload_build_is_reproducible
- [x] AL-SIL-01 payload equals reference bit-identically per tick, rung C3 — sil_tc1_payload_equals_reference
- [x] AL-SIL-02 TC-1 nominal matches golden through SIL — sil_tc1_matches_golden
- [x] AL-SIL-03 TC-2 goal-behind matches golden through SIL — sil_tc2_matches_golden
- [x] AL-SIL-04 TC-3 weak motors fails identically through SIL — sil_tc3_fails_identically
- [x] AL-SIL-05 TC-4 low gain matches golden through SIL — sil_tc4_matches_golden
- [x] AL-SIL-06 fuel within RL-019 per-call budget — sil_fuel_within_budget
- [x] AL-APP-01 app loads the robot model on startup — app_loads_robot_model
- [x] AL-APP-02 issues pane shows spanned diagnostics — issues_panel_shows_diag
- [x] AL-APP-03 scenarios pane runs TC-1 with visible metrics — scenarios_run_tc1
- [x] AL-HIL-01 TC-1 within §7.5 C5 tolerances on a posix-node — hil_tc1_within_hil_tolerance
- [x] AL-HIL-02 evidence record carries the HIL-12 required fields — hil_tc1_within_hil_tolerance
- [x] AL-MOD-05 thermostat model parses clean and lowers to an issue-free state table — thermostat_model_parses_clean
- [x] AL-MOD-06 state-table check issues mirror as spanned SM diags — sm_check_issue_mirrors_to_diag
- [x] AL-TRC-02 thermostat dispatch matches the Python reference tables — thermostat_sm_matches_reference_dispatch
- [x] AL-MOD-07 param and port units parse as optional schema data — param_unit_parses_and_survives
- [x] AL-MOD-08 compact params form equals the verbose form — compact_params_equivalent_to_verbose
- [x] AL-MOD-09 mixed param forms in one component are a spanned error — mixed_param_forms_is_spanned_error
- [x] AL-MOD-10 connection endpoints with differing units warn — connection_unit_mismatch_warns
- [x] AL-MOD-11 connections with absent units stay silent — connection_without_units_is_silent
- [x] AL-IR-02 signal units propagate from the source port — signal_unit_propagates_from_port
- [x] AL-APP-04 scenario verdicts shown, tc3 as spec-expected failure — scenarios_show_verdicts
- [x] AL-APP-05 status bar scopes model vs run-verdict summaries — status_bar_reports_run_results
- [x] AL-APP-06 scope groups traces into per-unit labeled plots — scope_groups_by_unit
- [x] AL-APP-07 scenario row click selects that run in the scope — clicking_scenario_row_selects_scope_run
- [x] AL-SIM-08 grid sweep covers the cartesian product in pinned order — sweep_grid_covers_cartesian_product
- [x] AL-SIM-09 grid sweep is deterministic across batch runs — sweep_grid_is_deterministic
- [x] AL-SIM-10 Monte-Carlo sweep reproduces from its recorded seed — monte_carlo_is_seed_reproducible
- [x] AL-SIM-11 sweep LCG pinned to the HIL-08 reference constants — lcg_matches_reference_sequence
- [x] AL-APP-08 sweeps section runs a batch and lists its cells — sweep_runs_and_lists_cells
- [x] AL-TRC-03 planned requirements stay out of the checkbox grammar — planned_requirements_do_not_use_the_checkbox_grammar

## Planned (Phase 2 — the fleet rung)

Not yet demonstrated. Each line names the test that will demonstrate it;
when that test exists and passes, the line moves into `## Requirements`
above as `- [x] AL-… — <test_name>`. Milestones are in `TODO.md`,
architecture and trust model in `docs/fleet-rung.md`.

### M7 — remote deploy, rung C6

* AL-FLT-01 `aluda deploy` reaches a remote node through an mTLS mesh router and reports its ABI and node id → planned test `fleet_remote_node_answers_through_the_router`
* AL-FLT-02 a signed payload uploads and starts on a remote node over the mesh → planned test `fleet_c6_uploads_and_starts_remotely`
* AL-FLT-03 TC-1 closes the loop on a remote node within the C6 tolerances → planned test `fleet_c6_tc1_within_c6_tolerance`
* AL-FLT-04 the C6 tolerance profile widens timing and keeps trajectory, and differs from C5 only there → planned test `c6_tolerances_widen_timing_only`
* AL-FLT-05 the C6 evidence record carries node id, payload digest, router endpoint and the presented operator CN, labelled as tool-asserted → planned test `c6_evidence_record_fields`
* AL-FLT-06 credentials from the wrong CA are refused with a diagnosable error → planned test `fleet_wrong_ca_is_refused`
* AL-FLT-07 a certificate CN the router ACL does not list is reported as denied, not as offline → planned test `fleet_unenrolled_operator_is_denied`
* AL-FLT-08 an absent node fails with a clear timeout naming the node id → planned test `fleet_offline_node_reports_clearly`
* AL-FLT-09 a credentials dir missing `ca`, `cert` or `key` is reported before any connection attempt → planned test `fleet_incomplete_credentials_are_caught_early`
* AL-FLT-10 a `mwctl` built without the zenoh feature is detected before a target is called reachable → planned test `fleet_requires_a_zenoh_capable_mwctl`
* AL-FLT-11 the remote rig's node id is discovered, never defaulted → planned test `fleet_node_id_is_not_defaulted`

### M8 — browser app, Web Serial deploy

* AL-WEB-01 payload source generation runs without a filesystem or a subprocess → planned test `payload_source_generation_is_pure`
* AL-WEB-02 the payload pipeline's pure half builds for wasm32-unknown-unknown → planned test `payload_gen_builds_for_wasm32`
* AL-WEB-03 a browser-generated payload is byte-identical to the native build of the same model → planned test `browser_payload_matches_native_build`
* AL-WEB-04 an ECDSA P-256 signature over the commit message verifies against middleware's pinned-key path → planned test `p256_commit_signature_verifies`
* AL-WEB-05 the signing key is non-extractable and the store refuses an extractable one → planned test `signing_key_is_non_extractable`
* AL-WEB-06 a CSR built from the in-page key carries the compressed public point and the `tool-` CN → planned test `browser_csr_is_well_formed`
* AL-WEB-07 the app reports the browser's lack of Web Serial or JSPI as an unsupported-browser message, not a failure → planned test `unsupported_browser_is_reported`

### M9 — the browser to a remote node

Blocked on a transport decision: no browser↔mesh path exists in
middleware today (`docs/fleet-rung.md` §5.3). Requirement lines are
written when that design lands, not before — a planned test name for an
undesigned subsystem would be a guess.
