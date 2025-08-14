# src/aluda/transformer/python_to_cpp.py

import ast
import re
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional, Type, Any, Union, Dict, Set

from .cpp_ast_pydantic import (
    TranslationUnit,
    IncludeDirective,
    Declaration,
    FunctionDecl,
    Parameter,
    CompoundStmt,
    CppType,
    Stmt,
    ExprStmt,
    DeclStmt,
    IfStmt,
    ForStmt,
    WhileStmt,
    ReturnStmt,
    BreakStmt,
    ContinueStmt,
    Expr,
    Identifier,
    Literal,
    BinaryOp,
    UnaryOp,
    CallExpr,
    MemberExpr,
    InitializerList,
    TupleExpr,
    BinaryOpKind,
    UnaryOpKind,
)
from aluda.models import ALUDA_MESSAGE_MODELS


class CTypeResolver:
    """
    Enhanced C type resolver that handles typedefs, pointers, arrays,
    and preprocessor integration for robust type resolution.
    """
    
    def __init__(self):
        self.typedef_map: Dict[str, str] = {}
        self.primitive_types: Set[str] = {
            'char', 'signed char', 'unsigned char',
            'short', 'signed short', 'unsigned short', 'short int', 'signed short int', 'unsigned short int',
            'int', 'signed int', 'unsigned int', 'signed', 'unsigned',
            'long', 'signed long', 'unsigned long', 'long int', 'signed long int', 'unsigned long int',
            'long long', 'signed long long', 'unsigned long long', 'long long int', 'signed long long int', 'unsigned long long int',
            'float', 'double', 'long double',
            'bool', 'void',
            'int8_t', 'int16_t', 'int32_t', 'int64_t',
            'uint8_t', 'uint16_t', 'uint32_t', 'uint64_t',
            'size_t', 'ssize_t', 'ptrdiff_t'
        }
        self.standard_types: Set[str] = {
            'std::string', 'std::vector', 'std::map', 'std::unordered_map',
            'std::set', 'std::unordered_set', 'std::list', 'std::deque',
            'std::array', 'std::tuple', 'std::pair', 'std::function',
            'std::shared_ptr', 'std::unique_ptr', 'std::weak_ptr'
        }
        self._load_standard_typedefs()
    
    def _load_standard_typedefs(self):
        """Load common system typedefs that may appear in headers."""
        standard_typedefs = {
            '__int8_t': 'int8_t',
            '__int16_t': 'int16_t',
            '__int32_t': 'int32_t',
            '__int64_t': 'int64_t',
            '__uint8_t': 'uint8_t',
            '__uint16_t': 'uint16_t',
            '__uint32_t': 'uint32_t',
            '__uint64_t': 'uint64_t',
            '__size_t': 'size_t',
            'size_type': 'size_t',
            '__ssize_t': 'ssize_t'
        }
        self.typedef_map.update(standard_typedefs)
    
    def preprocess_and_parse_headers(self, header_paths: List[str], include_dirs: List[str] = None) -> bool:
        """
        Use C preprocessor to resolve includes and macros, then parse typedefs.
        
        Args:
            header_paths: List of header file paths to process
            include_dirs: List of additional include directories
            
        Returns:
            True if preprocessing succeeded, False otherwise
        """
        if not header_paths:
            return True
            
        include_dirs = include_dirs or []
        
        try:
            # Create a temporary file with all includes
            with tempfile.NamedTemporaryFile(mode='w', suffix='.h', delete=False) as temp_file:
                # Add include directories
                for inc_dir in include_dirs:
                    temp_file.write(f'// Include directory: {inc_dir}\n')
                
                # Include all requested headers
                for header_path in header_paths:
                    if Path(header_path).exists():
                        temp_file.write(f'#include "{header_path}"\n')
                    else:
                        # Try as system header
                        temp_file.write(f'#include <{header_path}>\n')
                
                temp_file_path = temp_file.name
            
            # Run C preprocessor
            cpp_cmd = ['cpp', '-dM']  # -dM dumps macro definitions
            for inc_dir in include_dirs:
                cpp_cmd.extend(['-I', inc_dir])
            cpp_cmd.append(temp_file_path)
            
            result = subprocess.run(cpp_cmd, capture_output=True, text=True)
            
            if result.returncode == 0:
                self._parse_preprocessor_output(result.stdout)
                return True
            else:
                print(f"Warning: C preprocessor failed: {result.stderr}")
                return False
                
        except Exception as e:
            print(f"Warning: Failed to preprocess headers: {e}")
            return False
        finally:
            # Clean up temp file
            try:
                Path(temp_file_path).unlink()
            except:
                pass
    
    def _parse_preprocessor_output(self, preprocessor_output: str):
        """Parse the output from cpp -dM to extract type definitions."""
        lines = preprocessor_output.split('\n')
        
        for line in lines:
            line = line.strip()
            if not line.startswith('#define'):
                continue
                
            # Parse #define TYPE_NAME actual_type
            parts = line[7:].strip().split(None, 2)  # Skip '#define'
            if len(parts) >= 2:
                macro_name = parts[0]
                macro_value = ' '.join(parts[1:])
                
                # Look for type-like macros
                if self._is_type_like_macro(macro_name, macro_value):
                    resolved_type = self._resolve_macro_type(macro_value)
                    if resolved_type:
                        self.typedef_map[macro_name] = resolved_type
    
    def _is_type_like_macro(self, name: str, value: str) -> bool:
        """Check if a macro definition looks like a type definition."""
        # Common patterns for type macros
        type_patterns = [
            r'.*_t$',  # Ends with _t
            r'.*_TYPE$',  # Ends with _TYPE  
            r'^__.*',  # Starts with __
            r'.*SIZE.*',  # Contains SIZE
        ]
        
        for pattern in type_patterns:
            if re.match(pattern, name, re.IGNORECASE):
                return True
                
        # Check if value looks like a type
        value_clean = value.strip()
        if (value_clean in self.primitive_types or 
            value_clean in self.standard_types or
            value_clean.startswith('std::') or
            re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*\s*\*?$', value_clean)):
            return True
            
        return False
    
    def _resolve_macro_type(self, macro_value: str) -> Optional[str]:
        """Resolve a macro value to a concrete type."""
        value = macro_value.strip()
        
        # Remove common macro artifacts
        value = re.sub(r'\s+', ' ', value)  # Normalize whitespace
        value = re.sub(r'\(\s*([^)]+)\s*\)', r'\1', value)  # Remove parentheses around simple types
        
        # Handle pointer types
        if value.endswith('*'):
            base_type = value[:-1].strip()
            resolved_base = self.resolve_type(base_type)
            return f"{resolved_base}*" if resolved_base else None
            
        # Handle array types
        array_match = re.match(r'^(.+)\[([^\]]*)\]$', value)
        if array_match:
            base_type = array_match.group(1).strip()
            array_size = array_match.group(2).strip()
            resolved_base = self.resolve_type(base_type)
            if resolved_base:
                return f"std::array<{resolved_base}, {array_size}>" if array_size else f"{resolved_base}[]"
        
        return value if self._is_valid_type(value) else None
    
    def _is_valid_type(self, type_str: str) -> bool:
        """Check if a string represents a valid C++ type."""
        type_str = type_str.strip()
        
        # Check primitive types
        if type_str in self.primitive_types:
            return True
            
        # Check standard library types
        if type_str in self.standard_types:
            return True
            
        # Check if it's a std:: type
        if type_str.startswith('std::'):
            return True
            
        # Check if it matches identifier pattern (for user-defined types)
        if re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*(::[a-zA-Z_][a-zA-Z0-9_]*)*\s*[*&]?$', type_str):
            return True
            
        return False
    
    def resolve_type(self, type_name: str) -> str:
        """
        Recursively resolve a type name through the typedef chain.
        
        Args:
            type_name: The type name to resolve
            
        Returns:
            The fully resolved type name
        """
        if not type_name:
            return type_name
            
        type_name = type_name.strip()
        
        # Handle pointer and reference types
        if type_name.endswith('*'):
            base_type = type_name[:-1].strip()
            resolved_base = self.resolve_type(base_type)
            return f"{resolved_base}*"
        elif type_name.endswith('&'):
            base_type = type_name[:-1].strip()
            resolved_base = self.resolve_type(base_type)
            return f"{resolved_base}&"
        
        # Handle const qualifiers
        if type_name.startswith('const '):
            base_type = type_name[6:].strip()
            resolved_base = self.resolve_type(base_type)
            return f"const {resolved_base}"
            
        # Handle template types (basic support)
        template_match = re.match(r'^([^<]+)<(.+)>$', type_name)
        if template_match:
            template_name = template_match.group(1).strip()
            template_args = template_match.group(2).strip()
            resolved_template = self.resolve_type(template_name)
            # For now, don't recursively resolve template arguments to avoid complexity
            return f"{resolved_template}<{template_args}>"
        
        # Look up in typedef map
        if type_name in self.typedef_map:
            resolved = self.typedef_map[type_name]
            # Recursively resolve in case of chained typedefs
            return self.resolve_type(resolved)
            
        # Return as-is if no resolution found
        return type_name
    
    def add_typedef(self, from_type: str, to_type: str):
        """Manually add a typedef mapping."""
        self.typedef_map[from_type] = to_type


class PythonToCppTransformer(ast.NodeVisitor):
    """
    Transformer class for converting Python AST to C++ AST.
    """

    def __init__(self, header_paths: List[str] = None, include_dirs: List[str] = None):
        self.includes = []
        self.declarations = []
        self._current_function_return_type: Optional[CppType] = None # Track return type
        self._current_scope_vars: set[str] = set()
        
        # Initialize enhanced type resolver
        self.type_resolver = CTypeResolver()
        
        # Preprocess headers if provided
        if header_paths:
            success = self.type_resolver.preprocess_and_parse_headers(header_paths, include_dirs)
            if success:
                print(f"Successfully preprocessed {len(header_paths)} header file(s)")
            else:
                print("Warning: Header preprocessing failed, falling back to basic type resolution")
    
    def add_type_mapping(self, from_type: str, to_type: str):
        """Add a custom type mapping."""
        self.type_resolver.add_typedef(from_type, to_type)

    def visit(self, node):
        """Visit a node and return the corresponding C++ AST node."""
        if node is None:
            return None

        method_name = f"visit_{node.__class__.__name__}"
        visitor = getattr(self, method_name, self.generic_visit)
        return visitor(node)

    def generic_visit(self, node):
        """Called if no explicit visitor function exists for a node."""
        if isinstance(node, ast.Pass):
            return None
        
        print(f"Warning: Unhandled Python AST node type: {type(node).__name__}. Skipping.")
        return None

    def visit_Module(self, node: ast.Module) -> TranslationUnit:
        """Visit a Python module and convert to C++ TranslationUnit."""
        self.includes = [
            IncludeDirective(filename="iostream", is_system_include=True),
            IncludeDirective(filename="string", is_system_include=True),
            IncludeDirective(filename="vector", is_system_include=True),
            IncludeDirective(filename="map", is_system_include=True),
            IncludeDirective(filename="tuple", is_system_include=True),
            IncludeDirective(filename="stdexcept", is_system_include=True),
        ]

        for stmt in node.body:
            result = self.visit(stmt)
            if result:
                if isinstance(result, (FunctionDecl, Declaration)):
                    self.declarations.append(result)
                elif isinstance(result, DeclStmt):
                    self.declarations.append(result.decl)
                elif isinstance(result, list): # Handle tuple unpacking returning a list of statements
                    for item in result:
                        if isinstance(item, DeclStmt):
                            self.declarations.append(item.decl)
                        else:
                            # If it's not a declaration, it's likely an expression statement
                            # For module level, we only care about declarations/function defs
                            pass


        return TranslationUnit(includes=self.includes, declarations=self.declarations)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> FunctionDecl:
        """Visit a Python function definition and convert to C++ function."""
        # Reset scope for each function
        original_scope_vars = self._current_scope_vars
        self._current_scope_vars = set()

        # Add parameters to current scope
        for arg in node.args.args:
            self._current_scope_vars.add(arg.arg)

        # Extract return type from annotation first
        return_type = CppType(name="void")  # Default
        if node.returns:
            return_type = self._extract_type_from_annotation(node.returns)
        
        # Store current function's return type for handling 'return' statements
        original_return_type = self._current_function_return_type
        self._current_function_return_type = return_type

        # Convert parameters with type annotations
        parameters = []
        for arg in node.args.args:
            param_type = CppType(name="auto")  # Default

            # Extract type annotation if present
            if arg.annotation:
                param_type = self._extract_type_from_annotation(arg.annotation)
            else:
                # Heuristic: if no type annotation, assume std::string for 'mode' or 'event_type'
                # and std::map for 'CUSTOM_STATIC_SM_TRANSITIONS'
                if arg.arg in ["current_mode", "event_type", "old_mode", "new_mode"]:
                    param_type = CppType(name="std::string")
                elif arg.arg == "CUSTOM_STATIC_SM_TRANSITIONS":
                    # This is a complex type, assuming std::map<std::string, std::map<std::string, std::string>>
                    # This specific type might need to be passed as a reference or const reference
                    param_type = CppType(name="const std::map<std::string, std::map<std::string, std::string>>&")

            parameters.append(Parameter(name=arg.arg, type=param_type))

        # Convert body
        body_stmts = []
        
        # Add (void)t; for _compute_derivatives to suppress unused parameter warning
        if node.name == "_compute_derivatives":
            # Assuming 't' is the first parameter
            if node.args.args and node.args.args[0].arg == "t":
                body_stmts.append(
                    ExprStmt(
                        expr=UnaryOp(
                            op=UnaryOpKind.VOID_CAST,
                            operand=Identifier(name="t")
                        )
                    )
                )

        for stmt in node.body:
            cpp_stmt = self.visit(stmt)
            if isinstance(cpp_stmt, list): # Handle cases where a visit returns multiple statements (e.g., tuple unpacking)
                body_stmts.extend(cpp_stmt)
            elif cpp_stmt:
                body_stmts.append(cpp_stmt)

        # If function is not void and has no explicit return, add a default return
        if return_type.name != "void" and not any(isinstance(s, ReturnStmt) for s in body_stmts):
            # Heuristic: return default-constructed value for common types
            if return_type.name == "std::string":
                body_stmts.append(ReturnStmt(value=Literal(value='""', literal_type="str")))
            elif return_type.name in ["int", "int32_t"]:
                body_stmts.append(ReturnStmt(value=Literal(value="0", literal_type="int")))
            elif return_type.name in ["float", "double"]:
                body_stmts.append(ReturnStmt(value=Literal(value="0.0f", literal_type="float")))
            elif return_type.name == "bool":
                body_stmts.append(ReturnStmt(value=Literal(value="false", literal_type="bool")))
            elif return_type.name == "std::vector":
                body_stmts.append(ReturnStmt(value=InitializerList(elements=[], context_type=return_type)))
            elif return_type.name == "std::tuple":
                value_args = []
                if return_type.template_args:
                    for arg_type in return_type.template_args:
                        if arg_type.name == "float":
                            value_args.append(Literal(value="0.0f", literal_type="float"))
                        elif arg_type.name == "std::vector":
                            value_args.append(InitializerList(elements=[], context_type=arg_type))
                        else:
                            value_args.append(Literal(value="{}", literal_type="raw_expr")) # Default construct
                body_stmts.append(ReturnStmt(value=CallExpr(callee=Identifier(name="std::make_tuple"), arguments=value_args)))
            elif return_type.name.startswith("AludaMessages::"):
                # For custom Aluda messages, default construct
                empty_list_args = [] # Added temporary variable for clarity
                body_stmts.append(ReturnStmt(value=CallExpr(callee=Identifier(name=return_type.name), arguments=empty_list_args)))
            else:
                # For other custom types, attempt default construction
                empty_list_args = [] # Added temporary variable for clarity
                body_stmts.append(ReturnStmt(value=CallExpr(callee=Identifier(name=return_type.name), arguments=empty_list_args)))


        body = CompoundStmt(body=body_stmts)

        # Restore original scope and return type
        self._current_scope_vars = original_scope_vars
        self._current_function_return_type = original_return_type

        # Mark specific functions as static
        is_static_func = False
        if node.name in ["_compute_derivatives", "run_rk45_step"]:
            is_static_func = True

        return FunctionDecl(
            name=node.name,
            return_type=return_type,
            parameters=parameters,
            body=body,
            is_static=is_static_func # Pass the static flag
        )

    def _extract_type_from_annotation(self, annotation) -> CppType:
        """Extract C++ type from Python type annotation with enhanced type resolution."""
        if isinstance(annotation, ast.Name):
            type_map = {
                "int": "int32_t",
                "float": "float",
                "str": "std::string",
                "bool": "bool",
                "ThermostatSensorData": "AludaMessages::ThermostatSensorData",
                "ThermostatValveState": "AludaMessages::ThermostatValveState",
                "RK45Config": "AludaMessages::RK45Config",
                "VectorState": "AludaMessages::VectorState",
                "ThermostatMode": "AludaMessages::ThermostatMode",
            }
            cpp_name = type_map.get(annotation.id, annotation.id)
            
            # Use enhanced type resolver to resolve the type
            resolved_name = self.type_resolver.resolve_type(cpp_name)
            return CppType(name=resolved_name)

        elif isinstance(annotation, ast.Subscript):
            if (
                isinstance(annotation.value, ast.Name)
                and annotation.value.id == "tuple"
            ):
                template_args = []
                if isinstance(annotation.slice, ast.Tuple):
                    for elt in annotation.slice.elts:
                        template_args.append(self._extract_type_from_annotation(elt))
                else:
                    template_args.append(
                        self._extract_type_from_annotation(annotation.slice)
                    )
                return CppType(name="std::tuple", template_args=template_args)

            elif (
                isinstance(annotation.value, ast.Name)
                and annotation.value.id == "list"
            ):
                template_args = []
                if isinstance(annotation.slice, ast.Name):
                    template_args.append(
                        self._extract_type_from_annotation(annotation.slice)
                    )
                elif isinstance(annotation.slice, ast.Subscript):
                    template_args.append(
                        self._extract_type_from_annotation(annotation.slice)
                    )
                
                if len(template_args) == 1:
                    return CppType(name="std::vector", template_args=template_args)

        return CppType(name="auto")

    def visit_Return(self, node: ast.Return) -> ReturnStmt:
        """Visit a Python return statement."""
        value = None
        if node.value:
            value = self.visit(node.value)
        elif self._current_function_return_type and self._current_function_return_type.name != "void":
            if self._current_function_return_type.name == "std::string":
                value = Literal(value='""', literal_type="str")
            elif self._current_function_return_type.name in ["int", "int32_t"]:
                value = Literal(value="0", literal_type="int")
            elif self._current_function_return_type.name in ["float", "double"]:
                value = Literal(value="0.0f", literal_type="float")
            elif self._current_function_return_type.name == "bool":
                value = Literal(value="false", literal_type="bool")
            elif self._current_function_return_type.name == "std::vector":
                value = InitializerList(elements=[], context_type=self._current_function_return_type)
            elif self._current_function_return_type.name == "std::tuple":
                value_args = []
                if self._current_function_return_type.template_args:
                    for arg_type in self._current_function_return_type.template_args:
                        if arg_type.name == "float":
                            value_args.append(Literal(value="0.0f", literal_type="float"))
                        elif arg_type.name == "std::vector":
                            value_args.append(InitializerList(elements=[], context_type=arg_type))
                        else:
                            value_args.append(Literal(value="{}", literal_type="raw_expr"))
                value = CallExpr(callee=Identifier(name="std::make_tuple"), arguments=value_args)
            elif self._current_function_return_type.name.startswith("AludaMessages::"):
                empty_list_args = [] # Added temporary variable for clarity
                value = CallExpr(callee=Identifier(name=self._current_function_return_type.name), arguments=empty_list_args)
            else:
                empty_list_args = [] # Added temporary variable for clarity
                value = CallExpr(callee=Identifier(name=self._current_function_return_type.name), arguments=empty_list_args)

        return ReturnStmt(value=value)

    def visit_Expr(self, node: ast.Expr) -> ExprStmt:
        """Visit a Python expression statement."""
        expr = self.visit(node.value)
        if expr:
            return ExprStmt(expr=expr)
        return None

    def visit_Assign(self, node: ast.Assign) -> Union[DeclStmt, List[Stmt], ExprStmt]:
        """Visit a Python assignment statement."""
        if len(node.targets) == 1 and isinstance(node.targets[0], ast.Tuple):
            temp_var_name = "aluda_temp_tuple_result"
            init_value = self.visit(node.value)
            temp_decl = Declaration(name=temp_var_name, type=CppType(name="auto"), init=init_value)
            
            statements: List[Stmt] = [DeclStmt(decl=temp_decl)]
            self._current_scope_vars.add(temp_var_name)

            for i, elt in enumerate(node.targets[0].elts):
                if isinstance(elt, ast.Name):
                    var_name = elt.id
                    unpacked_decl = Declaration(
                        name=var_name,
                        type=CppType(name="auto"),
                        init=CallExpr(
                            callee=Identifier(name=f"std::get<{i}>"),
                            arguments=[Identifier(name=temp_var_name)]
                        )
                    )
                    statements.append(DeclStmt(decl=unpacked_decl))
                    self._current_scope_vars.add(var_name)
                else:
                    print(f"Warning: Unsupported element in tuple unpacking: {type(elt).__name__}. Skipping.")
            return statements

        elif len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            var_name = node.targets[0].id
            init_value = self.visit(node.value)
            # Removed the `if init_value is None` block here, as visit_List will handle empty lists
            # and other visitors should return valid AST nodes or None if truly unhandled.

            if (
                isinstance(node.value, ast.BinOp)
                and isinstance(node.value.left, ast.Name)
                and node.value.left.id == var_name
            ):
                op_map_compound = {
                    ast.Add: BinaryOpKind.ADD_ASSIGN,
                    ast.Sub: BinaryOpKind.SUBTRACT_ASSIGN,
                    ast.Mult: BinaryOpKind.MULTIPLY_ASSIGN,
                    ast.Div: BinaryOpKind.DIVIDE_ASSIGN,
                    ast.Mod: BinaryOpKind.MODULO_ASSIGN,
                    ast.BitAnd: BinaryOpKind.BITWISE_AND_ASSIGN,
                    ast.BitOr: BinaryOpKind.BITWISE_OR_ASSIGN,
                    ast.BitXor: BinaryOpKind.BITWISE_XOR_ASSIGN,
                    ast.LShift: BinaryOpKind.LEFT_SHIFT_ASSIGN,
                    ast.RShift: BinaryOpKind.RIGHT_SHIFT_ASSIGN,
                }
                compound_op = op_map_compound.get(type(node.value.op))
                if compound_op:
                    return ExprStmt(
                        expr=BinaryOp(
                            op=compound_op,
                            left=Identifier(name=var_name),
                            right=self.visit(node.value.right),
                        )
                    )
            
            if var_name in self._current_scope_vars:
                return ExprStmt(
                    expr=BinaryOp(
                        op=BinaryOpKind.ASSIGN,
                        left=Identifier(name=var_name),
                        right=init_value
                    )
                )
            else:
                # Determine variable type for declaration based on literal type
                var_type = CppType(name="auto") # Default to auto
                if isinstance(init_value, InitializerList) and init_value.context_type:
                    var_type = init_value.context_type
                elif isinstance(init_value, CallExpr) and isinstance(init_value.callee, Identifier) and init_value.callee.name.startswith("AludaMessages::"):
                    # If it's a constructor call for an AludaMessage, use that type
                    var_type = CppType(name=init_value.callee.name)
                elif isinstance(init_value, Literal):
                    # Infer type from literal
                    if init_value.literal_type == "int":
                        var_type = CppType(name="int32_t")
                    elif init_value.literal_type == "float":
                        var_type = CppType(name="float")
                    elif init_value.literal_type == "str":
                        var_type = CppType(name="std::string")
                    elif init_value.literal_type == "bool":
                        var_type = CppType(name="bool")
                    elif init_value.literal_type == "nullptr_t":
                        var_type = CppType(name="decltype(nullptr)") # Or specific pointer type if known
                # For other cases, 'auto' is fine.

                decl = Declaration(name=var_name, type=var_type, init=init_value)
                self._current_scope_vars.add(var_name)
                return DeclStmt(decl=decl)
        return None

    def visit_AnnAssign(self, node: ast.AnnAssign) -> Union[DeclStmt, ExprStmt]:
        """Visit a Python annotated assignment statement (e.g., x: int = 5)."""
        if isinstance(node.target, ast.Name):
            var_name = node.target.id
            var_type = self._extract_type_from_annotation(node.annotation)
            init_value = self.visit(node.value) if node.value else None

            if var_name in self._current_scope_vars:
                # Re-assignment to an already declared variable
                return ExprStmt(
                    expr=BinaryOp(
                        op=BinaryOpKind.ASSIGN,
                        left=Identifier(name=var_name),
                        right=init_value
                    )
                )
            else:
                # New declaration
                decl = Declaration(name=var_name, type=var_type, init=init_value)
                self._current_scope_vars.add(var_name)
                return DeclStmt(decl=decl)
        else:
            print(f"Warning: Unhandled target type in AnnAssign: {type(node.target).__name__}. Skipping.")
            return None

    def visit_Name(self, node: ast.Name) -> Identifier:
        """Visit a Python name (identifier)."""
        return Identifier(name=node.id)

    def visit_Constant(self, node: ast.Constant) -> Literal:
        """Visit a Python constant (literal)."""
        if node.value is None:
            return Literal(value="nullptr", literal_type="nullptr_t")
        elif isinstance(node.value, bool):
            return Literal(value="true" if node.value else "false", literal_type="bool")
        elif isinstance(node.value, str):
            return Literal(value=f'"{node.value}"', literal_type="str")
        elif isinstance(node.value, int):
            return Literal(value=str(node.value), literal_type="int")
        elif isinstance(node.value, float):
            return Literal(value=f"{node.value}f", literal_type="float")
        else:
            value = str(node.value)
            literal_type = type(node.value).__name__
            return Literal(value=value, literal_type=literal_type)

    def visit_Num(self, node: ast.Num) -> Literal:
        """Visit a Python number (for older Python versions)."""
        value = str(node.n)
        literal_type = "int" if isinstance(node.n, int) else "float"
        if literal_type == "float":
            value += "f"
        return Literal(value=value, literal_type=literal_type)

    def visit_Str(self, node: ast.Str) -> Literal:
        """Visit a Python string (for older Python versions)."""
        return Literal(value=f'"{node.s}"', literal_type="str")

    def visit_JoinedStr(self, node: ast.JoinedStr) -> Expr:
        """Visit a Python f-string (JoinedStr)."""
        # Convert f-string to a series of concatenations
        if not node.values:
            return Literal(value='""', literal_type="str")

        # Start with the first part
        first_part = self.visit(node.values[0])
        if not first_part:
            first_part = Literal(value='""', literal_type="str") # Default if first part is unhandled

        current_expr = first_part

        for i in range(1, len(node.values)):
            part = node.values[i]
            next_expr = self.visit(part)
            if next_expr:
                current_expr = BinaryOp(op=BinaryOpKind.ADD, left=current_expr, right=next_expr)
            else:
                # If a part is unhandled, append an empty string or a placeholder
                current_expr = BinaryOp(op=BinaryOpKind.ADD, left=current_expr, right=Literal(value='""', literal_type="str"))
        return current_expr

    def visit_FormattedValue(self, node: ast.FormattedValue) -> Expr:
        """Visit a formatted value inside an f-string."""
        # For simplicity, just visit the value expression.
        # Format specifiers are ignored for now.
        return self.visit(node.value)

    def visit_NameConstant(self, node: ast.NameConstant) -> Literal:
        """Visit a Python name constant (for older Python versions)."""
        if node.value is None:
            return Literal(value="nullptr", literal_type="NoneType")
        elif isinstance(node.value, bool):
            return Literal(value="true" if node.value else "false", literal_type="bool")
        else:
            return Literal(
                value=str(node.value), literal_type=type(node.value).__name__
            )

    def visit_Attribute(self, node: ast.Attribute) -> MemberExpr:
        """Visit a Python attribute access (member access)."""
        obj = self.visit(node.value)
        if obj:
            # Special handling for 'self.member' -> 'this->m_member'
            if isinstance(obj, Identifier) and obj.name == "self":
                # Prepend 'm_' to member name for C++ member variables
                return MemberExpr(object=Identifier(name="this"), member=f"m_{node.attr}", is_arrow=True)
            # Handle list.append() -> vector.push_back()
            elif node.attr == "append":
                return MemberExpr(object=obj, member="push_back", is_arrow=False)
            # Handle list.size -> vector.size()
            elif node.attr == "size":
                # This should be a call to the size() method, but here we just return the member expr
                # The Call visitor will wrap this in a CallExpr
                return MemberExpr(object=obj, member="size", is_arrow=False)
            else:
                return MemberExpr(object=obj, member=node.attr, is_arrow=False)
        return None

    def visit_Subscript(self, node: ast.Subscript) -> MemberExpr:
        """Visit a Python subscript (e.g., list[index])."""
        obj = self.visit(node.value)
        index = self.visit(node.slice)
        if obj and index:
            return MemberExpr(object=obj, index=index, is_array_access=True)
        return None

    def visit_Tuple(self, node: ast.Tuple) -> TupleExpr:
        """Visit a Python tuple."""
        elements = []
        for elt in node.elts:
            cpp_elt = self.visit(elt)
            if cpp_elt:
                elements.append(cpp_elt)
        return TupleExpr(elements=elements)

    def visit_Call(self, node: ast.Call) -> Expr:
        """Visit a Python function call."""
        if isinstance(node.func, ast.Name):
            func_name = node.func.id

            if func_name == "print":
                result = Identifier(name="std::cout")

                for i, arg in enumerate(node.args):
                    cpp_arg = self.visit(arg)
                    if cpp_arg:
                        result = BinaryOp(
                            op=BinaryOpKind.LEFT_SHIFT, left=result, right=cpp_arg
                        )
                        if i < len(node.args) - 1:
                            result = BinaryOp(
                                op=BinaryOpKind.LEFT_SHIFT, left=result, right=Literal(value='" "', literal_type="str")
                            )

                result = BinaryOp(
                    op=BinaryOpKind.LEFT_SHIFT,
                    left=result,
                    right=Identifier(name="std::endl"),
                )
                return result
            
            elif func_name == "len": # Handle len() function
                if node.args:
                    obj = self.visit(node.args[0])
                    if obj:
                        # len(x) -> x.size()
                        return CallExpr(callee=MemberExpr(object=obj, member="size", is_arrow=False), arguments=[])
            
            elif func_name == "eval":
                if len(node.args) == 1 and isinstance(node.args[0], ast.Name):
                    print("Warning: `eval(some_string_var)` pattern is not directly transpilable. Skipping.")
                    return None
                elif len(node.args) == 1 and isinstance(node.args[0], ast.Call) and isinstance(node.args[0].func, ast.Name) and node.args[0].func.id == "find_state_by_name":
                    print("Warning: `eval(find_state_by_name(...))` pattern is not directly transpilable. Skipping.")
                    return None

        callee = self.visit(node.func)
        arguments = []
        for arg in node.args:
            cpp_arg = self.visit(arg)
            if cpp_arg:
                arguments.append(cpp_arg)
        for kw in node.keywords:
            cpp_kwarg = self.visit(kw.value)
            if cpp_kwarg:
                arguments.append(cpp_kwarg)

        if callee:
            if isinstance(callee, Identifier):
                original_callee_name = callee.name
                
                aluda_message_names = {model.__name__ for model in ALUDA_MESSAGE_MODELS}

                if original_callee_name in aluda_message_names:
                    callee.name = f"AludaMessages::{original_callee_name}"
                elif original_callee_name in ["to_string", "from_string"]:
                    callee.name = f"AludaMessages::{original_callee_name}"

            return CallExpr(callee=callee, arguments=arguments)
        return None

    def visit_BinOp(self, node: ast.BinOp) -> BinaryOp:
        """Visit a Python binary operation."""
        op_map = {
            ast.Add: BinaryOpKind.ADD,
            ast.Sub: BinaryOpKind.SUBTRACT,
            ast.Mult: BinaryOpKind.MULTIPLY,
            ast.Div: BinaryOpKind.DIVIDE,
            ast.Mod: BinaryOpKind.MODULO,
            ast.BitAnd: BinaryOpKind.BITWISE_AND,
            ast.BitOr: BinaryOpKind.BITWISE_OR,
            ast.BitXor: BinaryOpKind.BITWISE_XOR,
            ast.LShift: BinaryOpKind.LEFT_SHIFT,
            ast.RShift: BinaryOpKind.RIGHT_SHIFT,
        }

        op = op_map.get(type(node.op), BinaryOpKind.ADD)
        left = self.visit(node.left)
        right = self.visit(node.right)

        if left and right:
            return BinaryOp(op=op, left=left, right=right)
        return None

    def visit_Compare(self, node: ast.Compare) -> Expr:
        """Visit a Python comparison operation."""
        left = self.visit(node.left)

        if left is None:
            return None

        op_map = {
            ast.Eq: BinaryOpKind.EQUALITY,
            ast.NotEq: BinaryOpKind.INEQUALITY,
            ast.Lt: BinaryOpKind.LESS_THAN,
            ast.LtE: BinaryOpKind.LESS_EQUAL,
            ast.Gt: BinaryOpKind.GREATER_THAN,
            ast.GtE: BinaryOpKind.GREATER_EQUAL,
        }

        if len(node.ops) == 1 and len(node.comparators) == 1:
            op = op_map.get(type(node.ops[0]), BinaryOpKind.EQUALITY)
            right = self.visit(node.comparators[0])
            if right is None:
                return None
            return BinaryOp(op=op, left=left, right=right)

        result = None
        current_left = left

        for i, (op, comparator) in enumerate(zip(node.ops, node.comparators)):
            cpp_op = op_map.get(type(op), BinaryOpKind.EQUALITY)
            right = self.visit(comparator)
            if right is None:
                continue

            comparison = BinaryOp(op=cpp_op, left=current_left, right=right)

            if result is None:
                result = comparison
            else:
                result = BinaryOp(
                    op=BinaryOpKind.LOGICAL_AND, left=result, right=comparison
                )

            current_left = right

        return result

    def visit_BoolOp(self, node: ast.BoolOp) -> BinaryOp:
        """Visit a Python boolean operation (and, or)."""
        op_map = {
            ast.And: BinaryOpKind.LOGICAL_AND,
            ast.Or: BinaryOpKind.LOGICAL_OR,
        }

        cpp_op = op_map.get(type(node.op), BinaryOpKind.LOGICAL_AND)

        result = self.visit(node.values[0])
        for value in node.values[1:]:
            right = self.visit(value)
            if result and right:
                result = BinaryOp(op=cpp_op, left=result, right=right)

        return result

    def visit_UnaryOp(self, node: ast.UnaryOp) -> UnaryOp:
        """Visit a Python unary operation."""
        op_map = {
            ast.UAdd: UnaryOpKind.PLUS,
            ast.USub: UnaryOpKind.MINUS,
            ast.Not: UnaryOpKind.NOT,
            ast.Invert: UnaryOpKind.BITWISE_NOT,
        }

        op = op_map.get(type(node.op), UnaryOpKind.PLUS)
        operand = self.visit(node.operand)

        if operand:
            return UnaryOp(op=op, operand=operand)
        return None

    def visit_If(self, node: ast.If) -> IfStmt:
        """Visit a Python if statement."""
        condition = self.visit(node.test)
        if not condition:
            return None

        then_stmts = []
        for stmt in node.body:
            cpp_stmt = self.visit(stmt)
            if isinstance(cpp_stmt, list):
                then_stmts.extend(cpp_stmt)
            elif cpp_stmt:
                then_stmts.append(cpp_stmt)
        then_branch = CompoundStmt(body=then_stmts)

        else_branch = None
        if node.orelse:
            if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
                else_branch = self.visit(node.orelse[0])
            else:
                else_stmts = []
                for stmt in node.orelse:
                    cpp_stmt = self.visit(stmt)
                    if isinstance(cpp_stmt, list):
                        else_stmts.extend(cpp_stmt)
                    elif cpp_stmt:
                        else_stmts.append(cpp_stmt)
                else_branch = CompoundStmt(body=else_stmts)

        return IfStmt(
            condition=condition, then_branch=then_branch, else_branch=else_branch
        )

    def visit_For(self, node: ast.For) -> ForStmt:
        """Visit a Python for loop."""
        if (
            isinstance(node.iter, ast.Call)
            and isinstance(node.iter.func, ast.Name)
            and node.iter.func.id == "range"
        ):

            if isinstance(node.target, ast.Name):
                loop_var = node.target.id

                if len(node.iter.args) == 1:
                    start = Literal(value="0", literal_type="int")
                    end = self.visit(node.iter.args[0])
                    step = Literal(value="1", literal_type="int")
                elif len(node.iter.args) == 2:
                    start = self.visit(node.iter.args[0])
                    end = self.visit(node.iter.args[1])
                    step = Literal(value="1", literal_type="int")
                else:
                    start = self.visit(node.iter.args[0])
                    end = self.visit(node.iter.args[1])
                    step = self.visit(node.iter.args[2])

                if not end:
                    return None

                init_decl = Declaration(
                    name=loop_var, type=CppType(name="std::size_t"), init=start
                )
                condition = BinaryOp(
                    op=BinaryOpKind.LESS_THAN, left=Identifier(name=loop_var), right=end
                )
                increment = UnaryOp(
                    op=UnaryOpKind.POST_INCREMENT,
                    operand=Identifier(name=loop_var),
                    is_postfix=True,
                )

                body_stmts = []
                self._current_scope_vars.add(loop_var)
                for stmt in node.body:
                    cpp_stmt = self.visit(stmt)
                    if isinstance(cpp_stmt, list):
                        body_stmts.extend(cpp_stmt)
                    elif cpp_stmt:
                        body_stmts.append(cpp_stmt)
                self._current_scope_vars.remove(loop_var)
                body = CompoundStmt(body=body_stmts)

                return ForStmt(
                    init=init_decl, condition=condition, increment=increment, body=body
                )
        elif (
            isinstance(node.iter, ast.Name)
            and isinstance(node.target, ast.Name)
            and node.iter.id in self._current_scope_vars
        ):
            # This is for `for item in list_name:`
            list_name = node.iter.id
            item_name = node.target.id
            
            index_var = f"aluda_idx_{item_name}"
            
            init_decl = Declaration(name=index_var, type=CppType(name="std::size_t"), init=Literal(value="0", literal_type="int"))
            condition = BinaryOp(op=BinaryOpKind.LESS_THAN, left=Identifier(name=index_var), right=CallExpr(callee=MemberExpr(object=Identifier(name=list_name), member="size", is_arrow=False), arguments=[])) # Corrected to CallExpr for size()
            increment = UnaryOp(op=UnaryOpKind.POST_INCREMENT, operand=Identifier(name=index_var), is_postfix=True)

            loop_body_stmts = []
            self._current_scope_vars.add(index_var)

            # Corrected item access to use the new MemberExpr with index
            item_access_expr = MemberExpr(object=Identifier(name=list_name), index=Identifier(name=index_var), is_array_access=True)
            item_decl = Declaration(name=item_name, type=CppType(name="auto"), init=item_access_expr)
            loop_body_stmts.append(DeclStmt(decl=item_decl))
            self._current_scope_vars.add(item_name)

            for stmt in node.body:
                cpp_stmt = self.visit(stmt)
                if isinstance(cpp_stmt, list):
                    loop_body_stmts.extend(cpp_stmt)
                elif cpp_stmt:
                    loop_body_stmts.append(cpp_stmt)
            
            self._current_scope_vars.remove(item_name)
            self._current_scope_vars.remove(index_var)

            body = CompoundStmt(body=loop_body_stmts)

            return ForStmt(init=init_decl, condition=condition, increment=increment, body=body)
        
        # NEW: Handle for loop over dictionary items (e.g., for key, value in my_dict.items():)
        elif (
            isinstance(node.iter, ast.Call)
            and isinstance(node.iter.func, ast.Attribute)
            and node.iter.func.attr == "items"
        ):
            dict_obj = self.visit(node.iter.func.value) # Visit the dictionary object (e.g., CUSTOM_STATIC_SM_TRANSITIONS)
            
            if not isinstance(node.target, ast.Tuple) or len(node.target.elts) != 2:
                print(f"Warning: Unsupported dictionary iteration target. Expected (key, value) tuple. Skipping.")
                return None
            
            key_var_name = node.target.elts[0].id
            value_var_name = node.target.elts[1].id

            # C++ range-based for loop for map iteration
            # for (const auto& pair : dict_obj) {
            #   auto key = pair.first;
            #   auto value = pair.second;
            #   ... body ...
            # }
            
            loop_body_stmts = []
            
            # Add key and value declarations inside the loop body
            # These variables are local to the loop iteration
            key_decl = Declaration(
                name=key_var_name,
                type=CppType(name="auto"), # Let C++ deduce type
                init=MemberExpr(object=Identifier(name="pair"), member="first", is_arrow=False)
            )
            value_decl = Declaration(
                name=value_var_name,
                type=CppType(name="auto"), # Let C++ deduce type
                init=MemberExpr(object=Identifier(name="pair"), member="second", is_arrow=False)
            )
            loop_body_stmts.append(DeclStmt(decl=key_decl))
            loop_body_stmts.append(DeclStmt(decl=value_decl))

            self._current_scope_vars.add(key_var_name)
            self._current_scope_vars.add(value_var_name)

            for stmt in node.body:
                cpp_stmt = self.visit(stmt)
                if isinstance(cpp_stmt, list):
                    loop_body_stmts.extend(cpp_stmt)
                elif cpp_stmt:
                    loop_body_stmts.append(cpp_stmt)
            
            self._current_scope_vars.remove(key_var_name)
            self._current_scope_vars.remove(value_var_name)

            body = CompoundStmt(body=loop_body_stmts)

            # Create a dummy Declaration for the range-based for loop's iteration variable
            # The CppPrinter will handle the "for (const auto& pair : dict_obj)" syntax
            # by looking at the 'init' field of the ForStmt.
            range_decl = Declaration(
                name="pair", # The name of the range-based loop variable
                type=CppType(name="const auto", is_reference=True), # const auto&
                init=dict_obj # The collection being iterated
            )

            return ForStmt(
                init=range_decl, # Use the range_decl for range-based for loop
                condition=None, # Not used for range-based for
                increment=None, # Not used for range-based for
                body=body
            )

        return None

    def visit_While(self, node: ast.While) -> WhileStmt:
        """Visit a Python while statement."""
        condition = self.visit(node.test)
        if not condition:
            return None

        body_stmts = []
        for stmt in node.body:
            cpp_stmt = self.visit(stmt)
            if isinstance(cpp_stmt, list):
                body_stmts.extend(cpp_stmt)
            elif cpp_stmt:
                body_stmts.append(cpp_stmt)
        body = CompoundStmt(body=body_stmts)

        return WhileStmt(condition=condition, body=body)

    def visit_Break(self, node: ast.Break) -> BreakStmt:
        """Visit a Python break statement."""
        return BreakStmt()

    def visit_Continue(self, node: ast.Continue) -> ContinueStmt:
        """Visit a Python continue statement."""
        return ContinueStmt()

    def visit_List(self, node: ast.List) -> InitializerList:
        """Visit a Python list literal."""
        elements = []
        for elt in node.elts:
            cpp_elt = self.visit(elt)
            if cpp_elt:
                elements.append(cpp_elt)
        
        context_type = None
        if elements:
            first_elem_type = None
            if isinstance(elements[0], Literal):
                if elements[0].literal_type == "int":
                    first_elem_type = CppType(name="int32_t")
                elif elements[0].literal_type == "float":
                    first_elem_type = CppType(name="float")
                elif elements[0].literal_type == "str":
                    first_elem_type = CppType(name="std::string")
                elif elements[0].literal_type == "bool":
                    first_elem_type = CppType(name="bool")
            elif isinstance(elements[0], Identifier):
                # If the first element is an identifier, we can't easily infer its type here.
                # It will default to 'auto' or be inferred from assignment context.
                pass 
            elif isinstance(elements[0], CallExpr) and isinstance(elements[0].callee, Identifier) and elements[0].callee.name.startswith("AludaMessages::"):
                first_elem_type = CppType(name=elements[0].callee.name)
            elif isinstance(elements[0], MemberExpr) and elements[0].is_array_access:
                # If it's an array access, we can't easily infer the element type without type tracking
                pass

            if first_elem_type:
                context_type = CppType(name="std::vector", template_args=[first_elem_type])
        else: # If the list is empty
            # Heuristic: For empty lists, assume std::vector<float> as a common default
            # This helps with cases like `auto result = [];` becoming `std::vector<float> result = {};`
            context_type = CppType(name="std::vector", template_args=[CppType(name="float")])

        return InitializerList(elements=elements, context_type=context_type)

    def visit_Dict(self, node: ast.Dict) -> InitializerList:
        """Visit a Python dictionary literal."""
        elements = []
        for key, value in zip(node.keys, node.values):
            key_expr = self.visit(key)
            value_expr = self.visit(value)
            if key_expr and value_expr:
                # For std::map, elements are std::pair or std::tuple
                # Represent as InitializerList of two elements for std::pair construction
                elements.append(InitializerList(elements=[key_expr, value_expr]))

        # For dictionaries, assume std::map<std::string, std::string> as a common default
        # This is a heuristic and might need refinement based on actual usage.
        key_type = CppType(name="std::string")
        value_type = CppType(name="std::string")
        if elements:
            # Try to infer types from the first element if available
            if isinstance(elements[0], InitializerList) and len(elements[0].elements) == 2:
                first_key = elements[0].elements[0]
                first_value = elements[0].elements[1]
                if isinstance(first_key, Literal):
                    if first_key.literal_type == "int": key_type = CppType(name="int32_t")
                    elif first_key.literal_type == "float": key_type = CppType(name="float")
                    elif first_key.literal_type == "str": key_type = CppType(name="std::string")
                if isinstance(first_value, Literal):
                    if first_value.literal_type == "int": value_type = CppType(name="int32_t")
                    elif first_value.literal_type == "float": value_type = CppType(name="float")
                    elif first_value.literal_type == "str": value_type = CppType(name="std::string")
                # Add more type inference logic if needed for other literal types or identifiers

        context_type = CppType(name="std::map", template_args=[key_type, value_type])

        return InitializerList(elements=elements, context_type=context_type)


def python_code_to_cpp_ast(
    python_code: str, 
    header_paths: List[str] = None, 
    include_dirs: List[str] = None,
    type_mappings: Dict[str, str] = None
) -> TranslationUnit:
    """
    Convert Python source code to C++ AST with enhanced type resolution.

    Args:
        python_code: Python source code as a string
        header_paths: Optional list of header files to preprocess for type resolution
        include_dirs: Optional list of include directories for preprocessing
        type_mappings: Optional dictionary of custom type mappings

    Returns:
        TranslationUnit representing the C++ AST
    """
    python_ast = ast.parse(python_code)
    transformer = PythonToCppTransformer(header_paths, include_dirs)
    
    # Add custom type mappings if provided
    if type_mappings:
        for from_type, to_type in type_mappings.items():
            transformer.add_type_mapping(from_type, to_type)
    
    cpp_ast = transformer.visit(python_ast)
    return cpp_ast
