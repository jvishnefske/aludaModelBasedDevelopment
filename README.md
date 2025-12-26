# Aluda: Model-Based Development for Robotics and Control Systems

**Define your system in Python. Simulate it. Generate production-ready C++ code.**

Aluda is a model-based development (MBD) environment that lets engineers prototype control systems, state machines, and numerical algorithms in Python, then automatically generate optimized, testable C++ code for embedded targets. It features thermostat logic examples and RK45 numerical solver implementations for continuous system simulation.

## Quick Start

```bash
# Install dependencies
pip install -e .

# Run tests
pytest tests/

# Generate C++ from a system model
python -m aluda generate aluda_system_model.toml --output-dir generated_code
```

## Key Features

- **Python-centric Modeling**: Define components using Pydantic models with type-safe interfaces
- **Python-to-C++ Transpilation**: Embed Python logic blocks that automatically convert to C++
- **Thermostat State Machine**: Reference implementation demonstrating hysteresis-based HVAC control
- **RK45 Numerical Solver**: ODE integration for continuous system dynamics simulation
- **Automated Code Generation**: Complete CMake projects with Google Test unit tests
- **MISRA-compliant Output**: Generated C++ designed for safety-critical embedded systems

## Architecture

```
Python Models (Pydantic) --> Python AST --> C++ AST --> Generated C++ Code
         |                                                      |
    Simulation                                              CMake Build
    & Testing                                              & GTest Suite
```

## Project Structure

```
aluda/
├── src/aluda/           # Core library
│   ├── models/          # Pydantic component definitions
│   ├── parser/          # TOML system model parser
│   ├── transformer/     # Python-to-C++ AST transpiler
│   └── codegen/         # C++ code generation templates
├── tests/               # Pytest test suite
├── thermostat_logic.py  # Thermostat state machine logic
├── rk45_solver_logic.py # Numerical ODE solver
└── aluda_system_model.toml  # Example system definition
```

## Requirements

- Python 3.9+
- CMake 3.19+ (for building generated C++)
- C++17 compatible compiler

## License

MIT License - See [LICENSE](LICENSE) for details.
