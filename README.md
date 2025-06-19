# Aluda: Model-Based Development for Robotics & Control Systems

**Bridging Python Model Simulation with High-Performance Embedded Code Generation.**

---

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)
[![Poetry](https://img.shields.io/badge/poetry-1.2+-blue.svg)](https://python-poetry.org/)

## 🚀 Introduction

Aluda is an ambitious Model-Based Development (MBD) environment designed to streamline the creation of high-assurance robotics and control software. With Aluda, engineers define their system components and behavioral logic (including complex math models and state machines) in Python, leveraging Python's ease of use for rapid prototyping and simulation. Once Python models are verified, Aluda automates the translation of these models into highly optimized, testable C++ code suitable for embedded systems, with future plans for Rust.

Aluda emphasizes a "simulation-first" approach, allowing rigorous testing and validation in a Python environment before committing to low-level code generation. It aims to produce robust, predictable, and maintainable embedded software.

## ✨ Key Features

*   **Python-centric Component Modeling:** Define software components (like sensors, actuators, controllers) using clear, Pydantic-based Python models.
*   **Channel-based Communication:** Components interact exclusively via typed communication channels carrying Plain Old Data (POD) messages, facilitating modularity and flexible deployment configurations.
*   **Declarative State Machines:** Define complex state machine behavior using structured configurations (states, transitions, actions, conditions), enabling automated verification and testing.
*   **Python "Logic Blocks" to C++ Transpilation:** Embed Python code snippets for mathematical algorithms or control logic directly within your component models. Aluda transpilies these blocks directly into C++ code.
*   **Automated C++ Code Generation:** Generate complete, buildable C++ projects, including:
    *   Component classes (`.hpp/.cpp`).
    *   POD message structs and basic serialization/deserialization.
    *   `CMakeLists.txt` files for easy compilation.
*   **Built-in Test Generation:** Automatically generate Google Test (GTest) unit tests for component interfaces and (future) comprehensive state machine coverage.
*   **High-Quality C++:** Generated C++ is designed for MISRA C++ conformance, low jitter, and testability.
*   **Local Build & Static Linking:** All generated code and necessary support libraries are built locally and statically linked by default.
*   **Extensible Architecture:** Designed for future expansion, including additional communication protocols (TCP, Serial), Hardware-in-the-Loop (HIL)/Software-in-the-Loop (SIL) simulation, and Rust code generation.

## 🏛️ Architecture and Design Principles

The Aluda system is structured into several interconnected layers, designed for clarity, extensibility, and robust code generation.

### Aluda Architecture Overview

*   **Modeling Layer (Python):** This is where system architects and engineers define their components and system behavior using Python. This layer utilizes formalized Python models (e.g., Pydantic-based) to capture the structure, interfaces, and discrete logic of the system.
*   **Simulation Layer (Python):** Python models can be directly executed and simulated within the Python environment. This allows for rapid iteration and verification of system requirements and behavioral correctness before committing to embedded code generation.
*   **Translation Layer (Python Model/Logic to Target Code):** This is the core of Aluda, responsible for transforming the Python models and embedded Python logic (e.g., for mathematical algorithms or state machine transitions) into C++ or Rust source code. This involves:
    *   **Python to Intermediate Representation (Python AST to C++ AST):** For embedded Python logic, the system parses Python code into its Abstract Syntax Tree (AST) and then transforms it into a C++-specific AST (or a generic Intermediate Representation, IR).
    *   **IR/C++ AST to Target Source Code:** The C++ AST is then rendered into C++ source files. A similar process would apply for future Rust generation.
*   **Code Generation Layer (Templates):** This layer uses template-based code generation to create the boilerplate, interfaces, and overall structure of the embedded project, integrating the translated logic.
*   **Target Environment Support:** The generated code is designed to run on various target hardware, including Linux-based systems and microcontrollers, with future expansion to complete Rust embedded projects.

### Detailed Design Breakdown

#### 1. Component Definition and Modeling (Python Pydantic Models)

Aluda's modeling layer defines the building blocks of the system using Python Pydantic models. These models capture the formal aspects of a component, including:

*   **Structure:** Component name, namespace, and potentially inheritance.
*   **Ports:** Ports are the primary communication mechanism. Aluda models directional ports (input/output), types (synchronous, asynchronous, guarded), and argument lists. The C++ generation leverages `std::function` for type erasure on ports for flexible, composable interfaces, adhering to the `std::function` based type erasure principle.
*   **Commands:** Definitions for user interaction with components, including opcode, mnemonic, arguments, and synchronization kind (sync, async, guarded), mapping directly to command concepts.
*   **Events:** Definitions for logging system activities, including ID, name, severity levels (DIAGNOSTIC, ACTIVITY_LO, etc.), arguments, and format strings for textual reconstruction.
*   **Telemetry Channels:** Definitions for monitoring current system state, including ID, name, data type, and update frequency (on-change or periodic).
*   **Parameters:** Definitions for non-volatile configurable values, including ID, name, data type, and default values.
*   **Behavioral Logic (`python_logic`):** This is a key differentiator. The Pydantic Component model includes a field (e.g., `python_logic: Dict[str, str]`) where users can embed Python code snippets representing the implementation logic of commands, state machine transitions, or mathematical computations. This Python code is the source for translation.

#### 2. Python Model Implementation and Simulation

Users develop their system models by creating instances of these Pydantic-defined components and defining their interconnections (topology). The `python_logic` within these models can then be directly executed and simulated in the Python environment using standard Python execution or specialized simulation frameworks. This allows for:

*   **Early Verification:** Testing complex algorithms or state machine behavior before any code generation occurs.
*   **Rapid Prototyping:** Quick validation of design choices and system requirements.
*   **Developer-Friendly Debugging:** Utilizing Python's rich debugging capabilities for model verification.

#### 3. Translation Process (Python to C++ / Rust)

The translation process is a two-stage approach for `python_logic` blocks:

*   **Stage 1: Python AST to C++ AST:** The `PythonToCppTransformer` parses the Python code snippets from the `python_logic` fields. It translates the Python AST into a corresponding C++ AST representation, using the `cpp_ast_pydantic.py` models for C++ constructs like `BinaryOp`, `FunctionDecl`, `IfStmt`, etc. This allows Aluda to capture the semantic intent of the Python code in a C++-native structure.
    *   Mathematical implementations and simple state machine logic (e.g., if/else conditions, loops, variable assignments) written in Python are directly translatable into C++ AST.
    *   More complex state machine definitions might require dedicated Python domain-specific languages (DSLs) that map cleanly to C++ state machine frameworks.
*   **Stage 2: C++ AST to C++ Source Code:** A C++ pretty-printer then takes the generated C++ AST and renders it into actual C++ header (`.hpp`) and source (`.cpp`) files. This ensures that the generated C++ code is syntactically correct and adheres to desired coding styles.

#### 4. Code Generation (Template-Based)

The structural aspects of the components (ports, command/event/telemetry definitions, boilerplate code) are generated using a template engine like Jinja2. These templates are responsible for:

*   Creating C++ class definitions (`.hpp` files) for each component, including member variables for telemetry channels and method signatures for commands, events, and port handlers.
*   Generating C++ source files (`.cpp` files) with method implementations, connecting the component logic to the Aluda/F'-like framework.
*   Generating `CMakeLists.txt` files to create self-contained, buildable C++ projects, optionally including unit testing frameworks like GTest. These CMake files handle dependency management and project structure.

#### 5. C++ Implementation Considerations

The generated C++ code incorporates leading-edge engineering practices:

*   **MISRA Compliance:** Adherence to MISRA C++ standards is a primary goal. This will likely involve toolchain integration for static analysis during the build process to enforce coding rules.
*   **Low Jitter:** Critical paths are designed to minimize execution time variability. This implies careful consideration of memory allocation (avoiding dynamic allocation in real-time sensitive areas), cache utilization, and predictable execution flow.
*   **External Polymorphism:** Components and framework elements are designed with external polymorphism where appropriate.
*   **`std::function` Based Type Erasure:** `std::function` is used for port and callback mechanisms to allow for flexible connections between components without tight coupling.
*   **Compile-Time Polymorphism:** Where applicable, `static_assert(std::is_invokable_v<...>)` is used to enforce interface contracts at compile time, promoting strong typing and early error detection.
*   **Testability, Composability, Maintainability, Verifiability:** The generated code is inherently modular, aiming for 100% line coverage through automatic generation of unit test stubs (Pytest for Python models, GTest for C++).
    *   **Testable Interfaces:** All component interfaces are designed to be testable, allowing for isolation and unit testing.
    *   **Composability:** The component-based architecture with well-defined ports ensures components can be easily composed into complex systems.
    *   **Maintainability:** Clear separation of concerns and adherence to coding standards enhance maintainability.
    *   **Verifiability:** The MBD approach inherently supports verification at different stages: model simulation, code generation, and generated code testing.

#### 6. Future Rust Generation

Aluda is designed with extensibility in mind. The translation pipeline, with its intermediate C++ AST (or a more abstract IR), provides a clear path for generating Rust code. A separate Rust AST definition and a Rust pretty-printer would be developed to convert the IR into idiomatic Rust, leveraging Rust's safety and performance features for embedded targets. The Python modeling layer would remain consistent, offering a unified modeling experience regardless of the target language.

By adopting this comprehensive approach, Aluda aims to be a cutting-edge MBD environment that provides robust tools for developing complex, verifiable, and highly optimized embedded robot software.

## 📦 Getting Started

### Prerequisites

*   Python 3.9+
*   [Poetry](https://python-poetry.org/docs/#installation) (Python package and dependency manager)
*   `cmake` (version 3.19+)
*   `git` (for cloning and submodules)
*   A C++ compiler (e.g., g++ or clang++) supporting C++17.

### 1. Clone the Repository ⬇️

```bash
git clone https://github.com/jvishnefske/aluda.git # Replace with your actual repo
cd aluda
```

### 2. Initialize Google Test Submodule ⚙️

Aluda's C++ test generation relies on Google Test, which is included as a git submodule.

```bash
git submodule update --init --recursive
```

### 3. Install Python Dependencies with Poetry 🐍

```bash
poetry install
```
This command will create a virtual environment (if one doesn't exist) and install all project dependencies as specified in `pyproject.toml`.

### 4. Activate the Poetry Shell (Optional but Recommended) 🐚

To work within the project's virtual environment, you can activate a Poetry shell:

```bash
poetry shell
```
If you don't activate the shell, you'll need to prefix Python commands with `poetry run` (e.g., `poetry run python src/main.py`).

## 🚀 Usage

Aluda provides a command-line interface (CLI) with subcommands for different operations.

### 1. Generate C++ Code 🛠️

Use the `generate` subcommand to create the C++ project from your system model:

```bash
poetry run python -m aluda generate <path/to/your/aluda_system_model.toml> [--output-dir <output_directory>] [--project-name <project_name>]
```

**Example:**
```bash
poetry run python -m aluda generate aluda_system_model.toml --output-dir generated_code --project-name MyRobotSystem
```

This command will:
*   Parse your TOML system model.
*   Transpile `python_logic` blocks into C++ Abstract Syntax Trees (ASTs) and then into C++ code.
*   Generate C++ `.hpp`, `.cpp` files for your components and messages.
*   Create `CMakeLists.txt` files for the entire project.

The generated code will be located in the `generated_code/` directory at the project root (or your specified `--output-dir`).

### 2. Run the API Server 🌐

Use the `api-server` subcommand to start the FastAPI application:

```bash
poetry run python -m aluda api-server [--host <host_address>] [--port <port_number>]
```

**Example:**
```bash
poetry run python -m aluda api-server --host 0.0.0.0 --port 8000
```

Once the server is running, you can access its documentation at `http://<host_address>:<port_number>/docs` (e.g., `http://127.0.0.1:8000/docs`).

### 3. Build and Test the Generated C++ Project 🏗️🧪

After generating the C++ code, navigate to the generated code directory and use CMake to build and run tests:

```bash
cd generated_code/
cmake -S . -B build # Configure the build system
cmake --build build -j$(nproc) # Build using all available processor cores
ctest --test-dir build --output-on-failure # Run generated C++ unit tests
```

### 4. Run Aluda's Own Python Tests ✅

To ensure Aluda's own functionality (parser, transformer, code generator) is working correctly:

```bash
poetry run pytest tests/
```

## 📂 Project Structure (High-Level)

```
aluda/
├── src/
│   ├── aluda/
│   │   ├── api/              # FastAPI application for API server
│   │   │   └── server.py
│   │   ├── models/           # Pydantic definitions for Component, Channel, Command, etc.
│   │   │   └── user_messages.py  # User-defined message schemas
│   │   ├── parser/           # TOML parser for system models
│   │   ├── transformer/      # Python AST to C++ AST transpiler (core logic)
│   │   ├── codegen/          # C++ code generation (Jinja2 templates, C++ printer)
│   │   │   └── templates/    # Jinja2 templates for C++ components, CMake, etc.
│   │   └── simulator/        # Future: Python component runtime & channel management
│   ├── main.py               # Main CLI entry point (orchestrates generate/api-server)
├── tests/                  # Pytest unit/integration tests for Aluda (the tool)
├── aluda_system_model.toml # Example system definition file
├── googletest/             # Git submodule for Google Test framework
├── generated_code/         # Directory where Aluda outputs generated C++ projects
├── pyproject.toml          # Poetry project metadata and dependencies
└── README.md               # You are here!
```

## 🤝 Contributing

Contributions are welcome! Please feel free to open issues or submit pull requests.

## 📄 License

This project is licensed under the MIT License. See the `LICENSE` file for details.
