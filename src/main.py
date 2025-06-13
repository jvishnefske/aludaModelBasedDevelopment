import os
import shutil
import sys
from pathlib import Path
import inspect
from typing import List, Type, Any
from enum import Enum

# Add the project root to the sys.path to allow importing aluda modules
project_root = Path(__file__).parent.parent.parent # Corrected to point to the root of the 'aluda' project
sys.path.insert(0, str(project_root))

from aluda.parser.system_parser import parse_system_model
from aluda.codegen.component_generator import ComponentGenerator
from aluda.codegen.message_generator import MessageGenerator
from pydantic import BaseModel # Corrected import for BaseModel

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

# Import Component models for type hinting
from aluda.models.component import Component


OUTPUT_BASE_DIR = project_root / "generated_code"
TEMPLATES_DIR = project_root / "src" / "aluda" / "codegen" / "templates"
SYSTEM_MODEL_PATH = project_root / "aluda_system_model.toml"
ALUDA_SERIALIZATION_HPP_PATH = project_root / "src" / "aluda" / "codegen" / "AludaSerialization.hpp"
ALUDA_CBOR_SUPPORT_HPP_PATH = project_root / "src" / "aluda" / "codegen" / "AludaCborSupport.hpp"


def main():
    print("Starting Aluda code generation...")

    # Clear previous generated code for a clean run
    if OUTPUT_BASE_DIR.exists():
        print(f"Clearing existing generated code directory: {OUTPUT_BASE_DIR}")
        shutil.rmtree(OUTPUT_BASE_DIR)
    OUTPUT_BASE_DIR.mkdir(parents=True, exist_ok=True)

    # Copy AludaSerialization.hpp and AludaCborSupport.hpp to the generated_code directory
    print(f"Copying support headers to {OUTPUT_BASE_DIR}...")
    shutil.copy(ALUDA_SERIALIZATION_HPP_PATH, OUTPUT_BASE_DIR / ALUDA_SERIALIZATION_HPP_PATH.name)
    shutil.copy(ALUDA_CBOR_SUPPORT_HPP_PATH, OUTPUT_BASE_DIR / ALUDA_CBOR_SUPPORT_HPP_PATH.name)


    # 1. Generate Messages (Structs and Enums)
    print("Generating Aluda messages (C++ structs and enums)...")
    message_generator = MessageGenerator(str(OUTPUT_BASE_DIR))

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

    message_generator.generate_all_messages(all_user_defined_types, str(OUTPUT_BASE_DIR))
    print(f"Aluda messages generated to {OUTPUT_BASE_DIR}/AludaMessages.hpp and .cpp")

    # 2. Parse System Model
    print(f"Parsing system model from: {SYSTEM_MODEL_PATH}")
    try:
        components: List[Component] = parse_system_model(str(SYSTEM_MODEL_PATH))
        print(f"Successfully parsed {len(components)} components.")
    except Exception as e:
        print(f"Error parsing system model: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

    # 3. Generate Components and CMake
    print("Generating C++ components and CMake build system...")
    component_generator = ComponentGenerator(str(OUTPUT_BASE_DIR), str(TEMPLATES_DIR))
    component_generator.generate_all(components, project_name="AludaSystem")
    print(f"C++ components and CMake generated to {OUTPUT_BASE_DIR}/")

    print("\n--- Code Generation Overview ---")
    print(f"Generated code is in: {OUTPUT_BASE_DIR}")
    print(
        f"To build (from your project root directory where `generated_code` is located):"
    )
    print(
        f"  cd {OUTPUT_BASE_DIR}"
    )
    print(
        f"  (Ensure googletest submodule is cloned at the project root level, NOT in generated_code dir)"
    )
    print(f"  cmake -S . -B build")
    print(f"  cmake --build build -j$(nproc)")
    print(f"  ctest --test-dir build --output-on_failure")

    print("Aluda code generation complete!")

if __name__ == "__main__":
    main()
