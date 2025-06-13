import os
import shutil
import sys
import inspect
import argparse
from pathlib import Path
from typing import List, Type, Any
from enum import Enum

# Add the project root to the sys.path to allow importing aluda modules
# This is crucial when running the script directly from the project root or a subdirectory.
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from aluda.parser.system_parser import parse_system_model
from aluda.codegen.component_generator import ComponentGenerator
from aluda.codegen.message_generator import MessageGenerator
from pydantic import BaseModel

# Import user_messages to discover types
# This import is necessary to get the actual Enum and BaseModel classes defined by the user
try:
    import aluda.models.user_messages as user_messages_module
    # Explicitly import types that might be used in the system model for type resolution
    from aluda.models.user_messages import (
        ThermostatMode,
        ThermostatSensorData,
        ThermostatControlCmd,
        ThermostatValveState,
        RK45Config,
        VectorState,
    )
except ImportError:
    user_messages_module = None
    print("Warning: Could not import aluda.models.user_messages. No custom messages or enums will be generated.")

# Import the API server function
from aluda.api.server import start_api_server


# Define paths relative to the project root
TEMPLATES_DIR = project_root / "src" / "aluda" / "codegen" / "templates"
ALUDA_SERIALIZATION_HPP_PATH = project_root / "src" / "aluda" / "codegen" / "AludaSerialization.hpp"
ALUDA_CBOR_SUPPORT_HPP_PATH = project_root / "src" / "aluda" / "codegen" / "AludaCborSupport.hpp"


def main_generate_code(
    system_model_path: Path,
    output_base_dir: Path,
    project_name: str = "AludaSystem"
):
    """
    Main function to orchestrate the Aluda code generation process.

    Args:
        system_model_path (Path): Path to the TOML system model file.
        output_base_dir (Path): Base directory where generated code will be placed.
        project_name (str): Name of the generated CMake project.
    """
    print("Starting Aluda code generation...")

    # Clear previous generated code for a clean run
    if output_base_dir.exists():
        print(f"Clearing existing generated code directory: {output_base_dir}")
        shutil.rmtree(output_base_dir)
    output_base_dir.mkdir(parents=True, exist_ok=True)

    # Define the dependencies output path
    dependencies_output_path = output_base_dir / "dependencies"
    dependencies_output_path.mkdir(parents=True, exist_ok=True) # Ensure it exists

    # Copy AludaSerialization.hpp and AludaCborSupport.hpp to the generated_code/dependencies directory
    print(f"Copying support headers to {dependencies_output_path}...")
    shutil.copy(ALUDA_SERIALIZATION_HPP_PATH, dependencies_output_path / ALUDA_SERIALIZATION_HPP_PATH.name)
    shutil.copy(ALUDA_CBOR_SUPPORT_HPP_PATH, dependencies_output_path / ALUDA_CBOR_SUPPORT_HPP_PATH.name)


    # 1. Generate Messages (Structs and Enums)
    print("Generating Aluda messages (C++ structs and enums)...")
    # The MessageGenerator will now place files in output_base_dir/dependencies
    message_generator = MessageGenerator(
        output_base_dir=str(output_base_dir), # This is the base, message_generator adds 'dependencies'
        template_dir=str(TEMPLATES_DIR) # <--- THIS MUST BE PRESENT
    )

    all_user_defined_types: List[Type[Any]] = []
    if user_messages_module:
        for name, obj in inspect.getmembers(user_messages_module):
            if inspect.isclass(obj):
                # Check if it's a Pydantic BaseModel (but not BaseModel itself)
                if issubclass(obj, BaseModel) and obj is not BaseModel:
                    all_user_defined_types.append(obj)
                # Check if it's an Enum (but not Enum itself)
                elif issubclass(obj, Enum) and obj is not Enum:
                    all_user_defined_types.append(obj)

    message_generator.generate_all_messages(all_user_defined_types, str(output_base_dir))
    print(f"Aluda messages generated to {output_base_dir}/dependencies/AludaMessages.hpp and .cpp")

    # 2. Parse System Model
    print(f"Parsing system model from: {system_model_path}")
    try:
        components = parse_system_model(str(system_model_path))
        print(f"Successfully parsed {len(components)} components.")
    except Exception as e:
        print(f"Error parsing system model: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

    # 3. Generate Components and CMake
    print("Generating C++ components and CMake build system...")
    component_generator = ComponentGenerator(str(output_base_dir), str(TEMPLATES_DIR))
    component_generator.generate_all(components, project_name=project_name)
    print(f"C++ components and CMake generated to {output_base_dir}/")

    print("\n--- Code Generation Overview ---")
    print(f"Generated code is in: {output_base_dir}")
    print(
        f"To build (from your project root directory where `generated_code` is located):"
    )
    print(
        f"  cd {output_base_dir}"
    )
    print(
        f"  (Ensure googletest submodule is cloned at the project root level, NOT in generated_code dir)"
    )
    print(f"  cmake -S . -B build")
    print(f"  cmake --build build -j$(nproc)")
    print(f"  ctest --test-dir build --output-on-failure")

    print("Aluda code generation complete!")


def run_cli():
    """
    Parses command-line arguments and calls the appropriate function
    (code generation or API server).
    This function serves as the primary CLI entry point.
    """
    parser = argparse.ArgumentParser(
        description="Aluda Model-Based Development Tool.",
        formatter_class=argparse.RawTextHelpFormatter # Preserves newlines in description
    )

    subparsers = parser.add_subparsers(dest="command", required=True, help="Available commands")

    # Subparser for code generation
    generate_parser = subparsers.add_parser(
        "generate",
        help="Generate C++ code from a TOML system model.",
        formatter_class=argparse.RawTextHelpFormatter
    )
    generate_parser.add_argument(
        "system_model_file",
        type=Path,
        help="Path to the TOML system model definition file (e.g., aluda_system_model.toml)."
    )
    generate_parser.add_argument(
        "--output-dir",
        type=Path,
        default=project_root / "generated_code",
        help="Directory where the generated C++ project will be placed.\n"
             "Defaults to 'generated_code/' relative to the project root."
    )
    generate_parser.add_argument(
        "--project-name",
        type=str,
        default="AludaSystem",
        help="Name of the generated CMake project.\n"
             "Defaults to 'AludaSystem'."
    )

    # Subparser for running the API server
    api_server_parser = subparsers.add_parser(
        "api-server",
        help="Run the Aluda API server.",
        formatter_class=argparse.RawTextHelpFormatter
    )
    api_server_parser.add_argument(
        "--host",
        type=str,
        default="127.0.0.1",
        help="Host address for the API server.\nDefaults to '127.0.0.1'."
    )
    api_server_parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port for the API server.\nDefaults to 8000."
    )

    args = parser.parse_args()

    if args.command == "generate":
        # Validate system_model_file exists for 'generate' command
        if not args.system_model_file.is_file():
            parser.error(f"System model file not found: {args.system_model_file}")
        main_generate_code(
            system_model_path=args.system_model_file,
            output_base_dir=args.output_dir,
            project_name=args.project_name
        )
    elif args.command == "api-server":
        start_api_server(host=args.host, port=args.port)


if __name__ == "__main__":
    run_cli()
