# Aluda: Model-Based Development for Robotics & Control Systems

**Bridging Python Model Simulation with High-Performance Embedded Code Generation.**

---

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

## 📦 Getting Started

### Prerequisites

*   Python 3.9+
*   [Poetry](https://python-poetry.org/docs/#installation) (Python package and dependency manager)
*   `cmake` (version 3.19+)
*   `git` (for cloning and submodules)
*   A C++ compiler (e.g., g++ or clang++) supporting C++17.

### 1. Clone the Repository

```bash
git clone https://github.com/jvishnefske/aluda.git # Replace with your actual repo
cd aluda
```

### 2. Initialize Google Test Submodule

Aluda's C++ test generation relies on Google Test, which is included as a git submodule.

```bash
git submodule update --init --recursive
```

### 3. Install Python Dependencies with Poetry

```bash
poetry install
```
This command will create a virtual environment (if one doesn't exist) and install all project dependencies as specified in `pyproject.toml`.

### 4. Activate the Poetry Shell (Optional but Recommended)

To work within the project's virtual environment, you can activate a Poetry shell:

```bash
poetry shell
```
If you don't activate the shell, you'll need to prefix Python commands with `poetry run` (e.g., `poetry run python src/main.py`).

## 🚀 Usage

### 1. Define Your System Model

Your system components, their interfaces, and embedded logic are defined in a TOML file (e.g., `aluda_system_model.toml`) and Python `user_messages.py`.

*   **`aluda_system_model.toml`**: Describes component structure, channels, commands, events, telemetry, and declarative state machines. It also points to Python code snippets (as strings) for `python_logic`.
*   **`src/aluda/models/user_messages.py`**: Defines custom data structures (messages) that components exchange, using Pydantic `BaseModel`s. These are POD-like and automatically converted to C++ structs.

### 2. Generate C++ Code

Once your Python models are defined, Aluda can generate the C++ project:

```bash
poetry run python src/main.py
```

This command will:
*   Parse your TOML system model.
*   Transpile `python_logic` blocks into C++ Abstract Syntax Trees (ASTs) and then into C++ code.
*   Generate C++ `.hpp`, `.cpp` files for your components and messages.
*   Create `CMakeLists.txt` files for the entire project.

The generated code will be located in the `generated_code/` directory at the project root.

### 3. Build and Test the Generated C++ Project

Navigate to the generated code directory and use CMake to build and run tests:

```bash
cd generated_code/
cmake -S . -B build # Configure the build system
cmake --build build -j$(nproc) # Build using all available processor cores
ctest --test-dir build --output-on-failure # Run generated C++ unit tests
```

### 4. Run Aluda's Own Python Tests

To ensure Aluda's own functionality (parser, transformer, code generator) is working correctly:

```bash
poetry run pytest tests/
```

## 📂 Project Structure (High-Level)

```
aluda/
├── src/
│   ├── aluda/
│   │   ├── models/           # Pydantic definitions for Component, Channel, Command, etc.
│   │   │   └── user_messages.py  # User-defined message schemas
│   │   ├── parser/           # TOML parser for system models
│   │   ├── transformer/      # Python AST to C++ AST transpiler (core logic)
│   │   ├── codegen/          # C++ code generation (Jinja2 templates, C++ printer)
│   │   │   └── templates/    # Jinja2 templates for C++ components, CMake, etc.
│   │   └── simulator/        # Future: Python component runtime & channel management
│   ├── main.py               # Main entry point for code generation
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
