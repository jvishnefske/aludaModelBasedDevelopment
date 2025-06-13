from pathlib import Path
from typing import List, Type, Any, Dict
from jinja2 import Environment, FileSystemLoader

from aluda.models.component import Component, StateMachineDef, TelemetryChannel, Command, Event, Channel, Argument
from aluda.transformer import python_code_to_cpp_ast
from aluda.transformer.cpp_ast_pydantic import FunctionDecl, TranslationUnit # Import specific AST types
from aluda.codegen.cpp_printer import CppPrinter


class ComponentGenerator:
    def __init__(self, output_base_dir: str, template_dir: str):
        self.output_base_dir = Path(output_base_dir)
        self.template_env = Environment(
            loader=FileSystemLoader(template_dir), trim_blocks=True, lstrip_blocks=True
        )
        # Load specific templates
        self.component_hpp_template = self.template_env.get_template("component.hpp.j2")
        self.component_cpp_template = self.template_env.get_template("component.cpp.j2")
        self.cmake_lists_template = self.template_env.get_template("CMakeLists.txt.j2")
        self.component_test_template = self.template_env.get_template("component_test.cpp.j2")
        self.tests_cmake_template = self.template_env.get_template("tests/CMakeLists.txt.j2") # New template
        self.cpp_printer = CppPrinter() # Initialize CppPrinter

    def generate_component(
        self, component: Component, project_name: str = "AludaProject"
    ):
        """
        Generates C++ header and source files for a single component.
        """
        component_dir = self.output_base_dir / component.name
        component_dir.mkdir(parents=True, exist_ok=True)

        # 1. Transform python_logic to C++ AST and extract function declarations
        transformed_python_logic_asts: Dict[str, TranslationUnit] = {}
        python_logic_fndecls: Dict[str, FunctionDecl] = {} # Store FunctionDecl objects
        for block_name, python_code in component.python_logic.items():
            try:
                cpp_ast = python_code_to_cpp_ast(python_code)
                transformed_python_logic_asts[block_name] = cpp_ast

                # Extract function declarations from the transformed AST
                for decl in cpp_ast.declarations:
                    if isinstance(decl, FunctionDecl):
                        python_logic_fndecls[decl.name] = decl
            except Exception as e:
                print(f"Error processing python_logic block '{block_name}' for component '{component.name}': {e}")
                # Optionally, re-raise or handle more gracefully

        # 2. Generate C++ Component Header (.hpp)
        hpp_content = self.component_hpp_template.render(
            component=component,
            python_logic_functions=python_logic_fndecls, # Pass FunctionDecl objects
            printer=self.cpp_printer # Pass printer instance
        )
        (component_dir / f"{component.name}.hpp").write_text(hpp_content)
        print(f"  Generated {component.name}.hpp")

        # 3. Generate C++ Component Source (.cpp)
        cpp_content = self.component_cpp_template.render(
            component=component,
            transformed_python_logic=transformed_python_logic_asts, # Pass full ASTs
            python_logic_functions=python_logic_fndecls, # Pass FunctionDecl objects for context
            printer=self.cpp_printer # Pass printer instance
        )
        (component_dir / f"{component.name}.cpp").write_text(cpp_content)
        print(f"  Generated {component.name}.cpp")

        # 4. Generate C++ GTest file
        test_content = self.component_test_template.render(
            component=component,
            python_logic_functions=python_logic_fndecls, # For testing generated logic methods
            printer=self.cpp_printer # Pass printer instance
        )
        (component_dir / f"{component.name}Test.cpp").write_text(test_content)
        print(f"  Generated {component.name}Test.cpp")

        # 5. Generate CMakeLists.txt for the component
        # This is now handled by the top-level CMakeLists.txt and tests/CMakeLists.txt
        # No individual component CMakeLists.txt needed anymore.

    def generate_top_level_cmake(
        self, components: List[Component], project_name: str, output_dir: str
    ):
        """
        Generates the top-level CMakeLists.txt for the entire project.
        """
        cmake_content = self.cmake_lists_template.render(
            project_name=project_name,
            components=components
        )
        (Path(output_dir) / "CMakeLists.txt").write_text(cmake_content)
        print(f"Generated top-level CMakeLists.txt in {output_dir}")

        # Generate CMakeLists.txt for the tests subdirectory
        tests_cmake_dir = Path(output_dir) / "tests"
        tests_cmake_dir.mkdir(parents=True, exist_ok=True) # Ensure tests directory exists
        tests_cmake_content = self.tests_cmake_template.render(components=components)
        (tests_cmake_dir / "CMakeLists.txt").write_text(tests_cmake_content)
        print(f"Generated tests/CMakeLists.txt in {output_dir}/tests")


    def generate_all(
        self, components: List[Component], project_name: str = "AludaProject"
    ):
        """
        Generates all C++ files and CMake infrastructure for the given components.
        """
        # Generate individual component files and their tests
        for component in components:
            self.generate_component(component, project_name)

        # Generate top-level CMakeLists.txt and tests/CMakeLists.txt
        self.generate_top_level_cmake(components, project_name, str(self.output_base_dir))

        print("\nAll C++ code generation complete!")
