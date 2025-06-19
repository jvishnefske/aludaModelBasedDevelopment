from pathlib import Path
from typing import List, Type, Any, Dict
from jinja2 import Environment, FileSystemLoader

from aluda.models.component import Component, StateMachineDef, TelemetryChannel, Command, Event, Channel, Argument
from aluda.transformer import python_code_to_cpp_ast
from aluda.transformer.cpp_ast_pydantic import (
    FunctionDecl, TranslationUnit, CppType, Parameter, CompoundStmt, ExprStmt,
    UnaryOp, Identifier, UnaryOpKind, StructDecl, Declaration, BinaryOp, BinaryOpKind, # Existing imports
    CallExpr, MemberExpr, Literal, # Added missing imports
    ForStmt, DeclStmt # Added for AST modification
)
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

    def _generate_state_machine_context_struct(self, component: Component) -> str:
        """Generates the C++ struct for the state machine context."""
        struct_name = f"{component.name}StateMachineContext"
        
        # Infer fields from usage in error logs for Thermostat
        # current_sensor_temperature (float), target_temperature (float),
        # current_thermostat_mode (ThermostatMode), current_state_name (std::string)
        
        fields = [
            Declaration(name="current_sensor_temperature", type=CppType(name="float")),
            Declaration(name="target_temperature", type=CppType(name="float")),
            Declaration(name="current_thermostat_mode", type=CppType(name="AludaMessages::ThermostatMode")),
            Declaration(name="current_state_name", type=CppType(name="std::string")),
        ]
        
        # Add fields for state machine parameters if they exist
        # Use getattr to safely access state_machine_def, as it might not exist on all components
        sm_def = getattr(component, 'state_machine_def', None)
        if sm_def and sm_def.parameters:
            for param in sm_def.parameters:
                cpp_type_name = ""
                if param.data_type == "float":
                    cpp_type_name = "float"
                elif param.data_type == "int":
                    cpp_type_name = "int32_t"
                elif param.data_type == "bool":
                    cpp_type_name = "bool"
                elif param.data_type == "string":
                    cpp_type_name = "std::string"
                else:
                    # For custom types, assume it's a message type
                    cpp_type_name = f"AludaMessages::{param.data_type}"
                
                fields.append(Declaration(name=param.name, type=CppType(name=cpp_type_name)))

        struct_decl = StructDecl(name=struct_name, fields=fields)
        return self.cpp_printer.generate_code(struct_decl)

    def _generate_telemetry_methods(self, component: Component) -> List[FunctionDecl]:
        """Generates FunctionDecl objects for telemetry update methods."""
        telemetry_methods = []
        for channel in component.telemetry:
            # Convert Python type to C++ type for the telemetry value
            cpp_type_name = ""
            if channel.data_type == "float":
                cpp_type_name = "float"
            elif channel.data_type == "int":
                cpp_type_name = "int32_t"
            elif channel.data_type == "bool":
                cpp_type_name = "bool"
            elif channel.data_type == "string":
                cpp_type_name = "std::string"
            else:
                # For custom types, assume it's a message type
                cpp_type_name = f"AludaMessages::{channel.data_type}"

            # Declaration for the HPP
            decl_func = FunctionDecl(
                name=f"updateTelemetry_{channel.name}",
                return_type=CppType(name="void"),
                parameters=[Parameter(name="value", type=CppType(name=cpp_type_name, is_const=True, is_reference=True))],
                is_static=False, # These are member functions
                is_inline=False, # Definitions will be in .cpp
                body=None # No body for declaration
            )
            telemetry_methods.append(decl_func)
        return telemetry_methods

    def _generate_dispatch_event_method(self, component: Component) -> FunctionDecl:
        """Generates FunctionDecl object for the state machine event dispatch method."""
        # Declaration for the HPP
        decl_func = FunctionDecl(
            name="dispatchStateMachineEvent",
            return_type=CppType(name="void"),
            parameters=[Parameter(name="event_name", type=CppType(name="std::string", is_const=True, is_reference=True))],
            is_static=False, # Member function
            is_inline=False, # Definition in .cpp
            body=None # No body for declaration
        )
        return decl_func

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
        
        # AST modification for RK45Solver to use std::size_t for loop counters
        if component.name == "RK45Solver":
            for block_name, ast_unit in transformed_python_logic_asts.items():
                for decl_idx, decl in enumerate(ast_unit.declarations):
                    if isinstance(decl, FunctionDecl) and decl.body:
                        # Helper function to traverse statements
                        def fix_for_loops_in_statements(statements: List[Any]):
                            for stmt_idx, stmt_item in enumerate(statements):
                                if isinstance(stmt_item, ForStmt):
                                    if hasattr(stmt_item, 'init_stmt') and stmt_item.init_stmt is not None and isinstance(stmt_item.init_stmt, DeclStmt):
                                        if stmt_item.init_stmt.declaration.type.name == "int32_t":
                                            # print(f"INFO: Modifying ForStmt loop variable type in {component.name}::{decl.name} from int32_t to std::size_t")
                                            # Replace the CppType object entirely for robustness
                                            stmt_item.init_stmt.declaration.type = CppType(name="std::size_t", is_const=False, is_reference=False, is_pointer=False)
                                # Recursively check compound statements if necessary (e.g., if/else bodies)
                                if hasattr(stmt_item, 'body') and isinstance(stmt_item.body, CompoundStmt):
                                    fix_for_loops_in_statements(stmt_item.body.body)
                                elif hasattr(stmt_item, 'else_body') and isinstance(stmt_item.else_body, CompoundStmt): # Handle else if/else
                                    fix_for_loops_in_statements(stmt_item.else_body.body)

                        fix_for_loops_in_statements(decl.body.body)
                        # Note: Pydantic models are mutable, so changes to `decl` are in-place within `ast_unit.declarations`

        # Generate state machine context struct
        sm_context_struct_str = self._generate_state_machine_context_struct(component)

        # Generate telemetry methods
        telemetry_method_decls = self._generate_telemetry_methods(component)
        
        # Generate dispatch event method
        dispatch_event_decl = self._generate_dispatch_event_method(component)

        # The python_logic_hpp_decls list is no longer needed here as the template
        # will use python_logic_fndecls and the printer directly.
        # python_logic_hpp_decls = []
        # for func_name, func_decl in python_logic_fndecls.items():
        #     python_logic_hpp_decls.append(self.cpp_printer.generate_function_declaration(func_decl, class_name=None))


        # 2. Generate C++ Component Header (.hpp)
        hpp_render_context = {
            "component": component,
            "python_logic_functions": python_logic_fndecls,
            "printer": self.cpp_printer,
            "sm_context_struct": sm_context_struct_str,
            "telemetry_method_decls": telemetry_method_decls,
            "dispatch_event_decl": dispatch_event_decl
        }
        # --- BEGIN ADDED DEBUG CODE ---
        print(f"DEBUG: HPP render context keys for {component.name}: {list(hpp_render_context.keys())}")
        if "python_logic_functions" not in hpp_render_context:
            print(f"CRITICAL DEBUG: 'python_logic_functions' key is MISSING before HPP render for {component.name}!")
        else:
            print(f"DEBUG: 'python_logic_functions' in HPP context for {component.name} is type: {type(hpp_render_context['python_logic_functions'])}")
            if isinstance(hpp_render_context['python_logic_functions'], dict):
                print(f"DEBUG: 'python_logic_functions' keys in HPP context for {component.name}: {list(hpp_render_context['python_logic_functions'].keys())}")
            else:
                print(f"DEBUG: 'python_logic_functions' in HPP context for {component.name} is NOT a dict.")
        # --- END ADDED DEBUG CODE ---

        hpp_content = self.component_hpp_template.render(**hpp_render_context)
        (component_dir / f"{component.name}.hpp").write_text(hpp_content)
        print(f"  Generated {component.name}.hpp")

        # 3. Generate C++ Component Source (.cpp)
        # Prepare (void) casts for unused parameters in python_logic functions
        python_logic_bodies_with_void_casts = {}
        for block_name, ast_unit in transformed_python_logic_asts.items():
            # Assuming each TranslationUnit for python_logic contains a single FunctionDecl
            func_decl = None
            for decl in ast_unit.declarations:
                if isinstance(decl, FunctionDecl):
                    func_decl = decl
                    break
            
            if func_decl and func_decl.body:
                void_casts = []
                for param in func_decl.parameters:
                    # Add void casts for all parameters to suppress warnings.
                    void_casts.append(ExprStmt(expr=UnaryOp(op=UnaryOpKind.VOID_CAST, operand=Identifier(name=param.name))))
                
                # Prepend void casts to the function body
                new_body_stmts = void_casts + func_decl.body.body
                func_decl.body = CompoundStmt(body=new_body_stmts)
            
            # Generate the full definition string, including class qualification for member functions
            # Ensure func_decl is not None before generating code
            if func_decl:
                python_logic_bodies_with_void_casts[block_name] = self.cpp_printer.generate_code(func_decl, class_name=component.name)
            else:
                # Handle case where a python_logic block might not produce a FunctionDecl (e.g., if it's just comments or non-function code)
                # This might not be an error, depending on expectations. For now, we can skip or log.
                print(f"Warning: No FunctionDecl found in python_logic block '{block_name}' for component '{component.name}'. Skipping body generation for this block.")
                python_logic_bodies_with_void_casts[block_name] = ""


        # Generate telemetry method definitions
        telemetry_method_defs = []
        for channel in component.telemetry:
            cpp_type_name = ""
            if channel.data_type == "float": cpp_type_name = "float"
            elif channel.data_type == "int": cpp_type_name = "int32_t"
            elif channel.data_type == "bool": cpp_type_name = "bool"
            elif channel.data_type == "string": cpp_type_name = "std::string"
            else: cpp_type_name = f"AludaMessages::{channel.data_type}"

            # Simple print statement for telemetry update
            body_stmts = [
                ExprStmt(expr=CallExpr(
                    callee=MemberExpr(object=Identifier(name="std"), member="cout"),
                    arguments=[
                        Literal(value=f'"Telemetry {channel.name}: "', literal_type="string"),
                        Identifier(name="value"),
                        MemberExpr(object=Identifier(name="std"), member="endl")
                    ]
                ))
            ]
            telemetry_method_defs.append(
                FunctionDecl(
                    name=f"updateTelemetry_{channel.name}",
                    return_type=CppType(name="void"),
                    parameters=[Parameter(name="value", type=CppType(name=cpp_type_name, is_const=True, is_reference=True))],
                    body=CompoundStmt(body=body_stmts),
                    is_static=False,
                    is_inline=False
                )
            )

        # Generate dispatch event method definition
        # NOTE: The CUSTOM_STATIC_SM_TRANSITIONS map is assumed to be a static member
        # of the component class. Its actual content is not derived from the model
        # and would need to be manually populated or derived from a more detailed SM definition.
        # The current AST transformer does not support iterating std::map by integer index.
        # This will likely still cause a compilation error related to map access.
        dispatch_event_def = FunctionDecl(
            name="dispatchStateMachineEvent",
            return_type=CppType(name="void"),
            parameters=[Parameter(name="event_name", type=CppType(name="std::string", is_const=True, is_reference=True))],
            body=CompoundStmt(body=[
                ExprStmt(expr=BinaryOp(
                    left=MemberExpr(object=MemberExpr(object=Identifier(name="this"), member="m_sm_context"), member="current_state_name"),
                    op=BinaryOpKind.ASSIGN,
                    right=CallExpr(
                        callee=MemberExpr(object=Identifier(name="this"), member="handle_thermostat_event_internal"),
                        arguments=[
                            Identifier(name="event_name"),
                            MemberExpr(object=MemberExpr(object=Identifier(name="this"), member="m_sm_context"), member="current_state_name"),
                            MemberExpr(object=MemberExpr(object=Identifier(name="this"), member="m_sm_context"), member="current_sensor_temperature"),
                            MemberExpr(object=MemberExpr(object=Identifier(name="this"), member="m_sm_context"), member="target_temperature"),
                            CallExpr(callee=Identifier(name="AludaMessages::to_string"), arguments=[MemberExpr(object=MemberExpr(object=Identifier(name="this"), member="m_sm_context"), member="current_thermostat_mode")]),
                            Identifier(name=f"{component.name}::CUSTOM_STATIC_SM_TRANSITIONS") # Refer to it as a static member
                        ]
                    )
                )),
                ExprStmt(expr=CallExpr(
                    callee=MemberExpr(object=Identifier(name="std"), member="cout"),
                    arguments=[
                        Literal(value='"State machine event: "', literal_type="string"),
                        Identifier(name="event_name"),
                        Literal(value='", new state: "', literal_type="string"),
                        MemberExpr(object=MemberExpr(object=Identifier(name="this"), member="m_sm_context"), member="current_state_name"),
                        MemberExpr(object=Identifier(name="std"), member="endl")
                    ]
                ))
            ]),
            is_static=False,
            is_inline=False
        )

        # Generate full definition strings for telemetry methods
        telemetry_method_def_strings = []
        for method_decl in telemetry_method_defs:
            telemetry_method_def_strings.append(self.cpp_printer.generate_code(method_decl, class_name=component.name))


        cpp_content = self.component_cpp_template.render(
            component=component,
            transformed_python_logic=transformed_python_logic_asts, # Pass full ASTs
            python_logic_functions=python_logic_fndecls, # Pass FunctionDecl objects for context
            python_logic_bodies_with_void_casts=python_logic_bodies_with_void_casts, # Pass generated bodies
            printer=self.cpp_printer, # Pass printer instance
            telemetry_method_defs=telemetry_method_def_strings, # Pass telemetry method definitions as strings
            dispatch_event_def=self.cpp_printer.generate_code(dispatch_event_def, class_name=component.name) # Pass dispatch event definition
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
