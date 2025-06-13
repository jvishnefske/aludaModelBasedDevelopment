import os
import pytest
import subprocess
from pathlib import Path

from aluda.parser.system_parser import parse_system_model
from aluda.codegen.component_generator import ComponentGenerator


@pytest.fixture(scope="module")
def aluda_system_model_path():
    """Provides the path to the system model TOML file."""
    return os.path.join(
        os.path.dirname(__file__), "..", "aluda_system_model.toml"
    )


@pytest.fixture(scope="module")
def generated_code_dir(tmp_path_factory):
    """Creates a temporary directory for generated code."""
    return tmp_path_factory.mktemp("generated_aluda_code")


@pytest.fixture(scope="module")
def run_code_generation(aluda_system_model_path, generated_code_dir):
    """Parses the model and runs code generation."""
    components = parse_system_model(aluda_system_model_path)
    template_dir = os.path.abspath(
        os.path.join(
            os.path.dirname(__file__), "..", "src", "aluda", "codegen", "templates"
        )
    )

    generator = ComponentGenerator(
        output_base_dir=str(generated_code_dir), template_dir=template_dir
    )
    generator.generate_all(components, project_name="AludaSystem")
    return generated_code_dir


@pytest.fixture(scope="module")
def compile_generated_code(run_code_generation):
    """Attempts to compile the generated C++ code."""
    output_dir = run_code_generation
    build_dir = output_dir / "build"

    print(f"\nAttempting to configure CMake in {output_dir}...")
    cmake_configure_cmd = ["cmake", "-S", str(output_dir), "-B", str(build_dir)]

    try:
        subprocess.run(
            cmake_configure_cmd,
            check=True,
            capture_output=True,
            text=True,
            env=os.environ,
        )
        print("CMake configure successful.")
    except subprocess.CalledProcessError as e:
        print(f"CMake configure failed. Return code: {e.returncode}")
        print("--- CMake Configure STDOUT ---")
        print(e.stdout)
        print("--- CMake Configure STDERR ---")
        print(e.stderr)
        pytest.fail(f"CMake configuration failed. See detailed logs above.")

    print(f"\nAttempting to build generated code in {build_dir}...")
    cmake_build_cmd = ["cmake", "--build", str(build_dir), "-j", str(os.cpu_count() or 1)]
    try:
        subprocess.run(
            cmake_build_cmd,
            check=True,
            capture_output=True,
            text=True,
            env=os.environ,
        )
        print("CMake build successful.")
    except subprocess.CalledProcessError as e:
        print(f"CMake build failed. Return code: {e.returncode}")
        print("--- CMake Build STDOUT ---")
        print(e.stdout)
        print("--- CMake Build STDERR ---")
        print(e.stderr)
        pytest.fail(f"CMake build failed. See detailed logs above.")

    return build_dir


def test_code_generation_produces_files(run_code_generation):
    """Verify that expected files are created."""
    output_dir = run_code_generation

    # Check top-level CMakeLists.txt
    assert (output_dir / "CMakeLists.txt").exists()

    # Check AludaMessage headers (now a single AludaMessages.hpp)
    assert (output_dir / "dependencies" / "AludaMessages.hpp").exists()
    assert (output_dir / "dependencies" / "AludaMessages.cpp").exists()
    assert (output_dir / "dependencies" / "AludaSerialization.hpp").exists()
    assert (output_dir / "dependencies" / "AludaCborSupport.hpp").exists()


    # Check component directories and files
    thermostat_dir = output_dir / "Thermostat"
    assert thermostat_dir.is_dir()
    assert (thermostat_dir / "Thermostat.hpp").exists()
    assert (thermostat_dir / "Thermostat.cpp").exists()
    assert (thermostat_dir / "ThermostatTest.cpp").exists()

    rk45_solver_dir = output_dir / "RK45Solver"
    assert rk45_solver_dir.is_dir()
    assert (rk45_solver_dir / "RK45Solver.hpp").exists()
    assert (rk45_solver_dir / "RK45Solver.cpp").exists()
    assert (rk45_solver_dir / "RK45SolverTest.cpp").exists()

    # Check tests CMakeLists.txt
    assert (output_dir / "tests" / "CMakeLists.txt").exists()


def test_generated_code_compiles(compile_generated_code):
    """Verify that the generated C++ code compiles successfully."""
    # The fixture `compile_generated_code` already attempts compilation.
    # If it reaches here, it means compilation was successful (no pytest.fail was called).
    assert True


def test_generated_unit_tests_pass(compile_generated_code):
    """Verify that the generated C++ unit tests pass."""
    build_dir = compile_generated_code
    print(f"\nRunning generated C++ tests in {build_dir}...")
    cmake_test_cmd = ["ctest", "--test-dir", str(build_dir), "--output-on-failure"]
    try:
        subprocess.run(
            cmake_test_cmd,
            check=True,
            capture_output=True,
            text=True,
            env=os.environ,
        )
        print("Generated C++ unit tests passed.")
    except subprocess.CalledProcessError as e:
        print(f"Generated C++ unit tests failed. Return code: {e.returncode}")
        print("--- CTest STDOUT ---")
        print(e.stdout)
        print("--- CTest STDERR ---")
        print(e.stderr)
        pytest.fail(f"Generated C++ unit tests failed. See detailed logs above.")

