# Aluda System Requirements

This document outlines the key functional and non-functional requirements for the Aluda code generation system, derived from user stories and design considerations.

## Functional Requirements (FR)

### FR-001: Custom Message Definition
The system SHALL allow users to define custom message types using Pydantic models in Python.

### FR-002: C++ Message Generation
The system SHALL generate C++ struct definitions for all user-defined custom message types.

### FR-003: Component Definition
The system SHALL allow users to define software components, including their interfaces (channels, commands, events), telemetry, and thread settings, using a TOML configuration file.

### FR-004: Python Logic Embedding
The system SHALL support embedding Python code blocks (`python_logic`) directly within component definitions in the TOML configuration.

### FR-005: Python Logic Transpilation
The system SHALL transpile Python functions defined within `python_logic` blocks into C++ member functions of the corresponding generated component class.

### FR-006: C++ Component Code Generation
The system SHALL generate C++ header (`.hpp`) and source (`.cpp`) files for each defined component.

### FR-007: CMake Project Generation
The system SHALL generate `CMakeLists.txt` files for the overall C++ project and for each component, enabling a standard CMake build process.

### FR-008: Google Test Generation
The system SHALL generate Google Test (GTest) unit tests for each component, verifying basic functionality and interfaces.

### FR-009: Generated Code Compilation
The generated C++ project SHALL compile successfully using CMake and a C++20 compatible compiler.

### FR-010: Generated Test Execution
The generated Google Test unit tests SHALL execute and pass without errors.

## Non-Functional Requirements (NFR)

### NFR-001: Code Readability and Maintainability
The generated C++ code SHALL be readable, follow common C++ coding standards, and be maintainable by a C++ developer.

### NFR-002: Automation and Repeatability
The entire code generation process, from model definition to buildable C++ project, SHALL be fully automated and repeatable.

### NFR-003: Low-Jitter Code Generation
The generated C++ code SHALL be designed to enable low-jitter execution on embedded targets by minimizing dynamic memory allocations, avoiding unbounded loops, and favoring fixed-size data structures in performance-critical paths.

## Rust Rewrite Requirements

The requirements above cover the original Python/C++ generator, which
coexists with the Rust rewrite until parity (milestone M6; see TODO.md
for milestone status — M0 through M5 complete). The Rust track's
requirements are maintained as test-backed traceability lines in
`design-rust.md`: every `AL-<AREA>-<NN>` requirement names the test that
demonstrates it, and the CI guard `trace_every_requirement_has_a_test`
fails if any named test does not exist. The simulation method and golden
results are normative in the use-case spec v0.3; the middleware ABI
contract the payloads build against is recorded in
`docs/middleware-pin.md`. With M5 the determinism-ladder spine spans
sim (rung C1) → SIL (rung C3, in-process bit-identity) → HIL (rung C5,
wall-clock on a posix-node within the §7.5 tolerances), all driven from
one scenario source and one golden file (`golden/robot.toml`).
