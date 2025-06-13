# Aluda Project Backlog

This document outlines the current Minimum Viable Product (MVP) tasks and future backlog items for the Aluda Model-Based Development environment.

---

## 🎯 MVP Tasks (Must Have for Initial Release)

These items are crucial for a functional end-to-end demonstration of Aluda's core promise.

### 1. Message System & Serialization
*   **Robust C++ Serialization/Deserialization:**
    *   [x] Implement proper binary serialization/Deserialization for `AludaMessage` types in `AludaSerialization.hpp/.cpp`. This typically involves fixed-size fields, length-prefixing for strings, and handling arrays/vectors.
    *   [x] Ensure all standard `int32_t`, `float`, `bool`, `std::string`, `std::vector` types are correctly handled.
    *   [x] Implement serialization/deserialization for generated `enum class` types.
*   **C++ `enum class` Enhancement:**
    *   Improve the `to_string` and `from_string` helpers for C++ enums to be more generic and potentially use `std::string_view` for efficiency.
    *   [x] Pydantic Enum to C++ Enum Translation: Ensure `ThermostatMode` (str Enum) correctly maps to C++ `enum class` with string mapping.

### 2. Generated C++ Component Enhancements
*   **Component Boilerplate:**
    *   [ ] Refine constructor and initialization (`init()`) in generated C++ using the `Component` model data.
    *   [ ] Automate member variable declaration for state, telemetry variables.
*   **Command Logic:**
    *   [ ] Implement placeholder `_cmdHandler` methods for all defined commands.
    *   [ ] Connect the `cmdHandler` implementations to the component's internal logic where appropriate (e.g., calling state machine dispatcher).
*   **Event Handling:**
    *   [ ] Implement `emit_EventName` methods for all events.
    *   [x] Ensure these methods call a central logging mechanism (e.g., `std::cout` for MVP) and properly format arguments.
*   **Telemetry Updates:**
    *   [ ] Implement `updateTelemetry_ChannelName` methods.
    *   [ ] Ensure these methods update the internal telemetry member and (for MVP) print to `std::cout` or a simple buffer for `ON_CHANGE` / `PERIODIC` updates.
*   **Channel Communication:**
    *   [ ] Implement generic `send` methods for output channels using `std::function`.
    *   [ ] Implement generic `recv` methods for input channels as virtual functions, or as `std::function` callbacks set by topology.
    *   [ ] Current `Thermostat.cpp` and `RK45Solver.cpp` contain hardcoded logic; abstract this to be more generic based on component's channels.
*   **`this->` context for `python_logic`:**
    *   [ ] Crucially, modify `PythonToCppTransformer` and `CppPrinter` to ensure `python_logic` generated code accesses component members (e.g., `self.current_temperature` in Python becomes `this->m_current_temperature` in C++). This might require passing the component instance as a hidden parameter or generating member functions. For MVP, we pass relevant `m_sm_context` members as function arguments.
*   **Structured Bindings/Tuple Unpacking:**
    *   [ ] Refine `python_to_cpp.py` for tuple return type translation and `std::get<N>()` usage. For `auto [a, b] = func()` in C++17, this needs structured bindings or `std::tie`. Current implementation uses `std::get<N>()` which is good.

### 3. State Machine Generation & Testing
*   **Full `StateMachineDef` Translation:**
    *   [ ] Implement a robust C++ state machine (SM) dispatcher based on the declarative `StateMachineDef` (states, transitions, entry/exit/actions/conditions). The current `executeStateMachineTransition` is a good conceptual start but needs to be generalized.
    *   [ ] Ensure all actions and conditions refer to transpilied `python_logic` methods.
*   **Automated GTest for State Machines:**
    *   [ ] Enhance `component_test.cpp.j2` to generate comprehensive GTests for the state machine.
    *   [ ] This should cover all possible transitions from every state given every relevant event.
    *   [ ] Use Google Mock to verify that `entry_action`, `exit_action`, `action`, and `condition` methods generated from `python_logic` are called correctly.
    *   [ ] Aim for 100% line coverage of generated state machine logic.

### 4. Python `python_logic` Transformer Improvements
*   **Expand Supported Python Syntax:**
    *   [ ] More robust support for list, dict literals (beyond simple current implementation if needed).
    *   [ ] Support for simple class methods and attribute access on complex data structures (if used within logic blocks).
    *   [ ] Handle `print()` calls for various argument types correctly (convert to `std::cout << ...`).
    *   [ ] Expand `_infer_type_from_python_literal` to handle more cases of literal types or type hints.
*   **Error Reporting:**
    *   [ ] Provide clear error messages when `python_logic` uses unsupported Python syntax or features.

### 5. CMake Build System Refinements
*   **`CppGenerated` Integration:**
    *   [ ] Ensure the generated C++ files from `python_logic` are properly added to the component's library targets in CMake.
*   **Library Paths:**
    *   [ ] Streamline the inclusion and linking of `AludaMessages` and `AludaSerialization` libraries.
*   **Compiler Flags:**
    *   [ ] Add recommended C++ compiler flags for embedded systems:
        *   `--std=c++17` (or newer)
        *   `-Wall -Wextra -Werror` (robust warnings)
        *   `-fno-exceptions -fno-rtti` (for low-resource/real-time environments)
        *   Link-Time Optimization (LTO) flags for release builds.
*   **Link Type:**
    *   [ ] Ensure all generated C++ links against the `AludaRuntime` (and GTest) statically.

### 6. Basic Python Simulation Framework
*   **`AludaComponent` Python Base Class:**
    *   [ ] Create a base Python class that mirrors the C++ component interface (channels, commands, events, telemetry) to allow Python-based simulation.
*   **In-Memory Channel Transport:**
    *   [ ] Implement a simple in-memory message passing system between Python `AludaComponent` instances for simulation.
*   **`AludaSimulator`:**
    *   [ ] Develop a basic event loop/time stepper for the Python simulator.
*   **Python Model `UserMessage` Validation:**
    *   [ ] Integration of the Pydantic schema validation for messages within the Python simulation environment.

## 🚀 Future Backlog (Longer Term Goals)

These are potential features for future releases, prioritized as Aluda matures.

*   **CBOR Channel Support (Modeling & Preparation):**
    *   [x] Define C++ `CBOR_Handler` structure to model CBOR parsing callbacks.
    *   [x] Update `Channel` model to include `cbor_channel` as a valid transport type.
    *   [ ] Implement actual CBOR serialization/deserialization logic for channels.
    *   [ ] Generate C++ code for CBOR-based channel communication.
*   **Advanced Channel Transports:**
    *   [ ] TCP/UDP socket-based communication for HIL/SIL/PIL (Hardware/Software/Processor-in-the-Loop).
    *   [ ] Serial port communication.
    *   [ ] Support for other transport mechanisms (e.g., shared memory, message queues).
*   **Real-time & Faster-than-Realtime Simulation:**
    *   [ ] Integration with a real-time clock for high-fidelity HIL.
    *   [ ] Mechanisms to run simulations signficantly faster than wall-clock time for rapid regression testing and analysis.
*   **Rust Code Generation:**
    *   [ ] Develop a `PythonToRustTransformer` and Rust code generator module.
    *   [ ] Create Rust-specific Jinja2 templates and Cargo.toml generation.
*   **Web UI (FastAPI):**
    *   [ ] Develop a FastAPI-based web interface to manage models, trigger generation, and visualize simulation results.
*   **Graphical Modeling Tools Integration:**
    *   [ ] Explore integration with external tools (e.g., PlantUML, specific FSM design tools) for visual representations of models.

### High-Assurance & Safety Features
*   [ ] **Formal Verification:** Integrate tools for formal verification of state machine properties (e.g., reachability, liveness, safety constraints).
*   [ ] **Detailed Error Handling Strategies:** Define and generate robust error handling mechanisms (e.g., safe states, error codes, fault containment, graceful degradation) for various failure modes (invalid input, resource exhaustion, communication failures).
*   [ ] **Enhanced Resource Management (Low-Jitter):** Implement mechanisms to enforce minimal dynamic memory allocations, fixed-size buffers, and bounded loop iterations in generated C++ code, crucial for real-time and safety-critical applications.
*   [ ] **Coding Standard Enforcement & Static Analysis:** Automate integration of static analysis tools (e.g., Clang-Tidy, cppcheck) within the CMake build to enforce coding standards (e.g., MISRA C++) on generated C++ code.
*   [ ] **Tool Qualification Support:** Generate documentation or artifacts (e.g., detailed design documents for the generator, comprehensive test reports for the generator's output) to support user efforts in tool qualification for safety standards.
*   [ ] **Runtime Monitoring & Diagnostics:** Generate C++ code with built-in runtime checks, assertions, and configurable diagnostic outputs to aid in system monitoring and fault detection.

*   **Cross-Compilation Support:**
    *   [ ] Templates and toolchain integration for specific microcontroller targets (e.g., ARM Cortex-M).
*   **Performance Optimization Tools:**
    *   [ ] Automatic generation of profiling hooks in C++ code.
    *   [ ] Integration with performance analysis tools.
*   **Code Quality Tools:**
    *   [ ] Automate running static analysis tools (e.g., Clang-Tidy, cppcheck) on generated C++ code within CMake.
    *   [ ] Integration with continuous integration (CI) pipelines.
*   **Distributed Systems Support:**
    *   [ ] Mechanisms for deploying components across multiple processes or networked machines.
*   **Aluda CLI:**
    *   [ ] A comprehensive command-line interface for common Aluda workflows.
