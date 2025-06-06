import pytest
import os
import shutil
import subprocess

from aluda.parser import parse_system_model
from aluda.codegen.component_generator import ComponentGenerator
from aluda.models import Component, ALUDA_MESSAGE_MODELS


# --- Fixtures ---


@pytest.fixture(scope="module")
def aluda_system_model_path():
    """Provides path to the aluda_system_model.toml."""
    # Assume aluda_system_model.toml is directly at the project root for testing
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    return os.path.join(repo_root, "aluda_system_model.toml")


@pytest.fixture(scope="module")
def generated_code_dir(tmp_path_factory):
    """
    Creates a temporary directory for generated C++ code and cleans it up.
    Attempts to set up googletest submodule.
    """
    temp_dir = tmp_path_factory.mktemp("generated_aluda_code")
    print(f"\nGenerated code will be in: {temp_dir}")

    yield temp_dir
    # tmp_path_factory handles cleanup, no need for shutil.rmtree here.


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

    # Path to the real googletest submodule at the project root
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    googletest_real_path = os.path.join(repo_root, "googletest")

    if not os.path.exists(googletest_real_path):
        pytest.fail(
            f"googletest submodule not found at {googletest_real_path}. Please initialize it."
        )

    print(f"\nAttempting to configure CMake in {output_dir}...")
    cmake_configure_cmd = ["cmake", "-S", str(output_dir), "-B", str(build_dir)]
    # Set the GOOGLETEST_DIR as a CMake cache variable
    cmake_configure_cmd.append(
        f"-DGOOGLETEST_DIR={googletest_real_path}"
    )  # Explicitly pass a CMake variable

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
        print(f"CMake configure failed:\nSTDOUT:\n{e.stdout}\nSTDERR:\n{e.stderr}")
        pytest.fail(f"CMake configuration failed: {e.returncode}")

    print(f"Attempting to build generated code in {build_dir}...")
    cmake_build_cmd = [
        "cmake",
        "--build",
        str(build_dir),
        "-j",
    ]  # Use -j for parallel build
    try:
        subprocess.run(
            cmake_build_cmd, check=True, capture_output=True, text=True, env=os.environ
        )
        print("CMake build successful.")
    except subprocess.CalledProcessError as e:
        print(f"CMake build failed:\nSTDOUT:\n{e.stdout}\nSTDERR:\n{e.stderr}")
        pytest.fail(f"CMake build failed: {e.returncode}")

    return build_dir


# --- Tests ---


def test_code_generation_produces_files(run_code_generation):
    """Verify that expected files are created."""
    output_dir = run_code_generation

    # Check top-level CMakeLists.txt
    assert (output_dir / "CMakeLists.txt").exists()

    # Check AludaMessage headers
    assert (output_dir / "AludaMessages" / "VectorState.hpp").exists()
    assert (output_dir / "AludaMessages" / "ThermostatMode.hpp").exists()
    assert (output_dir / "AludaMessages" / "ThermostatMode.cpp").exists()
    assert (
        output_dir / "AludaMessages" / "AludaSerialization.hpp"
    ).exists()  # Copied explicitly by CMake

    # Check RK45Solver component files
    rk45_dir = output_dir / "RK45Solver"
    assert (rk45_dir / "CMakeLists.txt").exists()
    assert (rk45_dir / "RK45Solver.hpp").exists()
    assert (rk45_dir / "RK45Solver.cpp").exists()
    assert (rk45_dir / "RK45SolverTest.cpp").exists()
    assert (
        rk45_dir / "CppGenerated" / "RK45Solver" / "rk45_step_function.hpp"
    ).exists()
    assert (
        rk44_dir / "CppGenerated" / "RK45Solver" / "rk45_step_function.cpp"
    ).exists()

    # Check Thermostat component files
    thermostat_dir = output_dir / "Thermostat"
    assert (thermostat_dir / "CMakeLists.txt").exists()
    assert (thermostat_dir / "Thermostat.hpp").exists()
    assert (thermostat_dir / "Thermostat.cpp").exists()
    assert (thermostat_dir / "ThermostatTest.cpp").exists()
    assert (
        thermostat_dir / "CppGenerated" / "Thermostat" / "turn_off_all_valves.hpp"
    ).exists()  # For all other python_logic blocks
    assert (
        thermostat_dir
        / "CppGenerated"
        / "Thermostat"
        / "handle_thermostat_event_internal.cpp"
    ).exists()  # And others


def test_generated_code_compiles(compile_generated_code):
    """Verify that the generated C++ code can be compiled."""
    # This test passes if compile_generated_code fixture runs without error
    print(f"Generated code successfully compiled in {compile_generated_code}")
    # You might want to check for the existence of specific executables, e.g.,
    # assert (compile_generated_code / "RK45SolverTest").exists() # This is simplified
    # The actual executable paths depend on CMake's build type and naming conventions.
    # For now, success of subprocess.run is enough for a basic compile test.


def test_generated_unit_tests_pass(compile_generated_code):
    """Attempts to run the generated C++ unit tests."""
    build_dir = compile_generated_code

    print(f"Running CTest for generated project in {build_dir}...")
    ctest_cmd = ["ctest", "--test-dir", str(build_dir), "--output-on-failure"]
    try:
        result = subprocess.run(
            ctest_cmd, check=True, capture_output=True, text=True, env=os.environ
        )
        print("CTest successful.")
        print(result.stdout)
    except subprocess.CalledProcessError as e:
        print(f"CTest failed:\nSTDOUT:\n{e.stdout}\nSTDERR:\n{e.stderr}")
        pytest.fail(f"CTest failed: {e.returncode}")
