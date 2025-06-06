import os
import shutil
import sys
from aluda.parser import parse_system_model
from aluda.models import (
    Component,
    ALUDA_MESSAGE_MODELS,
)  # Correctly import ALUDA_MESSAGE_MODELS
from aluda.transformer import (
    python_code_to_cpp_ast,
)  # Keep for direct testing/debugging
from aluda.codegen.cpp_printer import CppPrinter  # Keep for direct testing/debugging
from aluda.codegen.component_generator import ComponentGenerator  # The new generator
from aluda.codegen.message_generator import (
    MessageGenerator,
)  # For direct message generation demo


def main():
    toml_file_path = os.path.join(
        os.path.dirname(__file__), "..", "aluda_system_model.toml"
    )
    print(f"Attempting to parse system model from: {toml_file_path}")

    try:
        components: list[Component] = parse_system_model(toml_file_path)
        print(f"\nSuccessfully parsed {len(components)} components:")

        # --- Generate C++ Code ---
        # Clear previous generated code for a clean run
        output_dir = os.path.join(os.path.dirname(__file__), "..", "generated_code")
        if os.path.exists(output_dir):
            print(f"Clearing existing generated code directory: {output_dir}")
            shutil.rmtree(output_dir)
        os.makedirs(output_dir, exist_ok=True)

        template_dir = os.path.join(
            os.path.dirname(__file__), "aluda", "codegen", "templates"
        )

        print(f"\n--- Starting C++ Code Generation to: {output_dir} ---")
        generator = ComponentGenerator(
            output_base_dir=output_dir, template_dir=template_dir
        )
        generator.generate_all(components, project_name="AludaSystem")

        print("\n--- Code Generation Overview ---")
        print(f"Generated code is in: {output_dir}")
        print(
            f"To build (from your project root directory where `generated_code` is located):"
        )
        print(
            f"  cd {output_dir}"
        )  # This is where the top-level CMakeLists.txt is generated
        print(
            f"  (Ensure googletest submodule is cloned at the project root level, NOT in generated_code dir)"
        )
        print(f"  cmake -S . -B build")
        print(f"  cmake --build build -j$(nproc)")  # Use all available cores
        print(f"  ctest --test-dir build --output-on-failure")  # To run tests via CTest

    except Exception as e:
        print(f"Failed to process system model or generate code: {e}")
        import traceback

        traceback.print_exc()  # Print full traceback for debugging
        sys.exit(1)  # Exit with an error code


if __name__ == "__main__":
    main()
