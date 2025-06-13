from pathlib import Path
from typing import List, Dict, Type, Any
from jinja2 import Environment, FileSystemLoader

from aluda.models.component import Component
from aluda.models import ALUDA_MESSAGE_MODELS
from aluda.transformer import (
    python_code_to_cpp_ast,
    FunctionDecl,
)  # Added FunctionDecl for C++
from aluda.transformer.cpp_ast_pydantic import Loop  # Added Loop import for Jinja2 template
from aluda.codegen.cpp_printer import CppPrinter
from aluda.codegen.message_generator import MessageGenerator


class ComponentGenerator:
    def __init__(self, output_base_dir: str, template_dir: str):
        self.output_base_dir = Path(output_base_dir)
        self.template_env = Environment(
            loader=FileSystemLoader(template_dir), trim_blocks=True, lstrip_blocks=True
        )
        self.cpp_printer = CppPrinter()  # Initialize CppPrinter here

    def generate_component(
        self, component: Component, project_name: str = "AludaProject"
    ):
        """
        Generates C++ code and CMakeLists.txt for a single AludaComponent.
        """
        comp_output_dir = self.output_base_dir / component.name
        comp_output_dir.mkdir(parents=True, exist_ok=True)
        (comp_output_dir / "AludaMessages").mkdir(
            exist_ok=True
        )  # Directory for message headers, though they're in global
        (comp_output_dir / "CppGenerated").mkdir(
            exist_ok=True
        )  # Directory for generated C++ logic
        (comp_output_dir / "CppGenerated" / component.name).mkdir(
            exist_ok=True
        )  # Component-specific dir within CppGenerated

        # 1. Transform python_logic to C++ AST and store raw Python code
        transformed_python_logic_asts = {}
        raw_python_logic_map = {}
        python_logic_fndecls = {}  # To pass function signatures to header template
        for block_name, python_code in component.python_logic.items():
            try:
                cpp_ast = python_code_to_cpp_ast(python_code)
                transformed_python_logic_asts[block_name] = cpp_ast
                raw_python_logic_map[block_name] = python_code

                # Extract function declarations from the transformed AST
                # Assuming each python_logic block should primarily contain one main function
                # named after the block_name for now.
                for decl in cpp_ast.declarations:
                    if (
                        isinstance(decl, FunctionDecl) and decl.name == block_name
                    ):  # Assumes function name == block_name
                        python_logic_fndecls[block_name] = (
                            decl  # Store the FunctionDecl for header template
                        )
                        break
                    # If helper functions are generated, they will be part of the same Compilation Unit (CppGenerated/component/block_name.cpp)
            except Exception as e:
                print(f"Error processing python_logic block '{block_name}': {e}")

        # Collect all unique message types used by this component's channels, commands, events, telemetry
        # This list informs which AludaMessages/*.hpp headers to include.
        current_component_message_types = set()
        for channel in component.channels:
            current_component_message_types.add(channel.message_type)
        for cmd in component.commands:
            for arg in cmd.args:
                current_component_message_types.add(
                    arg.arg_type
                )  # This might include primitives now
        for event in component.events:
            for arg in event.args:
                current_component_message_types.add(arg.arg_type)
        for tlm in component.telemetry:
            current_component_message_types.add(tlm.data_type)

        # Filter out built-in types from AludaMessageModels for inclusion in C++ `Aluda/AludaMessages` folder.
        # We only need to include user-defined ones from AludaMessages folder.
        filtered_message_types_for_includes = []
        for msg_type_str in current_component_message_types:
            # Simple heuristic: if it's not a primitive (int, float, bool, string), assume it's a custom message type
            # And check if its explicitly part of our known ALUDA_MESSAGE_MODELS
            if msg_type_str not in [
                "int",
                "float",
                "double",
                "bool",
                "string",
                "std::string",
            ] and any(msg_type_str == model.__name__ for model in ALUDA_MESSAGE_MODELS):
                filtered_message_types_for_includes.append(msg_type_str)

        # 2. Generate C++ Component Header (.hpp)
        header_template = self.template_env.get_template("component.hpp.j2")
        header_content = header_template.render(
            component=component,
            project_name=project_name,
            all_message_types=filtered_message_types_for_includes,  # Pass filtered list for includes
            python_logic_functions=python_logic_fndecls,  # Used to declare methods in header
        )
        with open(comp_output_dir / f"{component.name}.hpp", "w") as f:
            f.write(header_content)
        print(f"  Generated {component.name}.hpp")

        # 3. Generate C++ Component Source (.cpp)
        cpp_template = self.template_env.get_template("component.cpp.j2")
        cpp_content = cpp_template.render(
            component=component,
            project_name=project_name,
            transformed_python_logic=transformed_python_logic_asts,
            python_logic_raw=raw_python_logic_map,
            all_message_types=filtered_message_types_for_includes,  # Pass filtered list for includes
            printer=self.cpp_printer,  # Pass printer instance to template context
            isinstance=isinstance,  # Add isinstance to template globals
            Loop=Loop,  # Add Loop class to template globals for isinstance checks
        )
        with open(comp_output_dir / f"{component.name}.cpp", "w") as f:
            f.write(cpp_content)
        print(f"  Generated {component.name}.cpp")

        # 4. Generate C++ for transformed python_logic blocks
        for block_name, cpp_ast_for_block in transformed_python_logic_asts.items():
            block_header_path = (
                comp_output_dir / "CppGenerated" / component.name / f"{block_name}.hpp"
            )
            block_cpp_path = (
                comp_output_dir / "CppGenerated" / component.name / f"{block_name}.cpp"
            )

            # Simple header (or can embed directly if part of component.hpp)
            with open(block_header_path, "w") as f:
                f.write(
                    f"#ifndef CppGenerated_{component.name}_{block_name.upper()}_HPP\n"
                )
                f.write(
                    f"#define CppGenerated_{component.name}_{block_name.upper()}_HPP\n"
                )
                # Include necessary headers identified by transformer (e.g., <string>, <vector>)
                # Note: AludaMessages includes would be handled by component.hpp usually.
                for inc in cpp_ast_for_block.includes:
                    f.write(self.cpp_printer.visit_IncludeDirective(inc) + "\n")

                # Forward declare the relevant generated functions (as member functions if namespaced by component)
                if component.namespace:
                    f.write(f"namespace {component.namespace} {{\n")
                for decl in cpp_ast_for_block.declarations:
                    # Modify FunctionDecl to be a member of the component class
                    if isinstance(decl, FunctionDecl):
                        # The function signature becomes `return_type Component::function_name(params)` if it's a member function
                        # For generated python_logic, it's simpler to make them static or free functions for now, and the
                        # component.cpp will call them. Or they can be made member functions directly.
                        # For this MVP, let's assume they are free functions that get linked.
                        # The call in component.cpp will handle `this->func_name` if needed.
                        f.write(
                            f"{self.cpp_printer.visit_FunctionDecl(decl)};\n"
                        )  # Just declaration

                if component.namespace:
                    f.write(f"}} // namespace {component.namespace}\n")
                f.write(
                    f"#endif // CppGenerated_{component.name}_{block_name.upper()}_HPP\n"
                )

            # The actual implementation (body of code)
            with open(block_cpp_path, "w") as f:
                f.write(f'#include "{block_name}.hpp"\n')
                # Include specific headers again if needed (e.g., AludaMessages if they were used directly in the block)
                for inc in cpp_ast_for_block.includes:
                    # Avoid re-including if it's in the .hpp or already imported by the component.cpp
                    # This logic could be more sophisticated.
                    if ".hpp" not in inc.filename:  # Simple filter.
                        f.write(self.cpp_printer.visit_IncludeDirective(inc) + "\n")

                f.write("\n")
                if component.namespace:
                    f.write(f"namespace {component.namespace} {{\n")
                for decl in cpp_ast_for_block.declarations:
                    # The full definition including body
                    f.write(self.cpp_printer.generate_code(decl) + "\n")
                if component.namespace:
                    f.write(f"}} // namespace {component.namespace}\n")
            print(
                f"  Generated C++ for python_logic block '{block_name}': {block_header_path}, {block_cpp_path}"
            )

        # 5. Generate C++ GTest file
        test_template = self.template_env.get_template("component_test.cpp.j2")
        test_content = test_template.render(
            component=component,
            project_name=project_name,
            all_message_types=filtered_message_types_for_includes,  # Pass filtered list for includes
            python_logic_functions=python_logic_fndecls,  # For testing generated logic methods
        )
        with open(comp_output_dir / f"{component.name}Test.cpp", "w") as f:
            f.write(test_content)
        print(f"  Generated {component.name}Test.cpp")

        # 6. Generate CMakeLists.txt for the component
        cmake_template = self.template_env.get_template("cmake_component.txt.j2")
        cmake_content = cmake_template.render(
            component=component,
            project_name=project_name,
            transformed_python_logic=transformed_python_logic_asts,
        )
        with open(comp_output_dir / "CMakeLists.txt", "w") as f:
            f.write(cmake_content)
        print(f"  Generated CMakeLists.txt for {component.name}")

    def generate_top_level_cmake(
        self, components: List[Component], project_name: str, output_dir: str
    ):
        """Generates the top-level CMakeLists.txt to include all components."""
        top_cmake_path = Path(output_dir) / "CMakeLists.txt"
        top_cmake_template = self.template_env.get_template("cmake_main.txt.j2")

        main_cmake_content = top_cmake_template.render(
            project_name=project_name, components=components
        )
        with open(top_cmake_path, "w") as f:
            f.write(main_cmake_content)
        print(f"Generated top-level CMakeLists.txt at {top_cmake_path}")

    def generate_all(
        self, components: List[Component], project_name: str = "AludaProject"
    ):
        """Generates all C++ components and main CMakeLists.txt."""

        # First, generate AludaMessage headers in their dedicated directory
        messages_output_dir = self.output_base_dir / "AludaMessages"
        messages_output_dir.mkdir(parents=True, exist_ok=True)
        MessageGenerator().generate_all_messages(
            ALUDA_MESSAGE_MODELS, str(messages_output_dir)
        )

        # Then, generate each component
        for component in components:
            self.generate_component(component, project_name)

        # Copy AludaSerialization.hpp into AludaMessages directory
        import shutil
        import os

        current_dir = os.path.dirname(os.path.abspath(__file__))
        serialization_header_src = os.path.join(current_dir, "AludaSerialization.hpp")
        serialization_header_dst = self.output_base_dir / "AludaMessages" / "AludaSerialization.hpp"
        if os.path.exists(serialization_header_src):
            shutil.copyfile(serialization_header_src, serialization_header_dst)
        else:
            print(f"Warning: AludaSerialization.hpp not found at {serialization_header_src}")

        # Finally, generate the top-level CMakeLists.txt
        self.generate_top_level_cmake(
            components, project_name, str(self.output_base_dir)
        )

        print("\nAll C++ code generation complete!")
