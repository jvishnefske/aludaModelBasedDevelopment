import ast
from typing import List, Optional, Type, Any, Union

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
from aluda.models import ALUDA_MESSAGE_MODELS # Changed from src.aluda.models


class PythonToCppTransformer(ast.NodeVisitor):
    """
    Transformer class for converting Python AST to C++ AST.
    """

    def __init__(self):
        self.includes = []
        self.declarations = []
        self._current_function_return_type: Optional[CppType] = None # Track return type
        # Simple scope tracking for variable declarations.
        # In a real transpiler, this would be a proper symbol table.
        # For MVP, just track variables declared within the current function.
        self._current_scope_vars: set[str] = set()

    def visit(self, node):
        """Visit a node and return the corresponding C++ AST node."""
        if node is None:
            return None

        method_name = f"visit_{node.__class__.__name__}"
        visitor = getattr(self, method_name, self.generic_visit)
        return visitor(node)

    def generic_visit(self, node):
        """Called if no explicit visitor function exists for a node."""
        # For now, return None for unhandled nodes, except for Pass
        if isinstance(node, ast.Pass):
            return None # Pass statements don't translate to C++ statements directly
        
        # For unhandled nodes, print a warning and return None
        print(f"Warning: Unhandled Python AST node type: {type(node).__name__}. Skipping.")
        return None

    def visit_Module(self, node: ast.Module) -> TranslationUnit:
        """Visit a Python module and convert to C++ TranslationUnit."""
        # Add default includes that are almost always needed
        self.includes = [
            IncludeDirective(filename="iostream", is_system_include=True),
            IncludeDirective(filename="string", is_system_include=True),
            IncludeDirective(filename="vector", is_system_include=True),
            IncludeDirective(filename="map", is_system_include=True),
            IncludeDirective(filename="tuple", is_system_include=True),
            IncludeDirective(filename="stdexcept", is_system_include=True), # For from_string error
        ]

        # Process all statements in the module
        for stmt in node.body:
            result = self.visit(stmt)
            if result:
                # Only add top-level declarations (functions, classes, structs, global variables)
                if isinstance(result, (FunctionDecl, Declaration)):
                    self.declarations.append(result)
                elif isinstance(result, DeclStmt):
                    # Extract the declaration from DeclStmt for top-level variables
                    self.declarations.append(result.decl)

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
                body_stmts.append(ReturnStmt(value=CallExpr(callee=Identifier(name=return_type.name), arguments=[])))
            else:
                # For other custom types, attempt default construction
                body_stmts.append(ReturnStmt(value=CallExpr(callee=Identifier(name=return_type.name), arguments=[])))


        body = CompoundStmt(body=body_stmts)

        # Restore original scope and return type
        self._current_scope_vars = original_scope_vars
        self._current_function_return_type = original_return_type

        return FunctionDecl(
            name=node.name, return_type=return_type, parameters=parameters, body=body
        )

    def _extract_type_from_annotation(self, annotation) -> CppType:
        """Extract C++ type from Python type annotation."""
        if isinstance(annotation, ast.Name):
            type_map = {
                "int": "int32_t", # Use fixed-width int
                "float": "float",
                "str": "std::string",
                "bool": "bool",
                # Map Aluda message types to their C++ namespace
                "ThermostatSensorData": "AludaMessages::ThermostatSensorData",
                "ThermostatValveState": "AludaMessages::ThermostatValveState",
                "RK45Config": "AludaMessages::RK45Config",
                "VectorState": "AludaMessages::VectorState",
                "ThermostatMode": "AludaMessages::ThermostatMode", # Enum
            }
            cpp_name = type_map.get(annotation.id, annotation.id)
            return CppType(name=cpp_name)

        elif isinstance(annotation, ast.Subscript):
            # Handle generic types like tuple[float, float]
            if (
                isinstance(annotation.value, ast.Name)
                and annotation.value.id == "tuple"
            ):
                template_args = []
                if isinstance(annotation.slice, ast.Tuple):
                    for elt in annotation.slice.elts:
                        template_args.append(self._extract_type_from_annotation(elt))
                else: # Single element tuple, e.g., tuple[float]
                    template_args.append(
                        self._extract_type_from_annotation(annotation.slice)
                    )
                return CppType(name="std::tuple", template_args=template_args)

            # Handle list[float] -> std::vector<float>
            elif (
                isinstance(annotation.value, ast.Name)
                and annotation.value.id == "list"
            ):
                template_args = []
                if isinstance(annotation.slice, ast.Name):
                    template_args.append(
                        self._extract_type_from_annotation(annotation.slice)
                    )
                elif isinstance(annotation.slice, ast.Subscript): # Handle List[List[int]]
                    template_args.append(
                        self._extract_type_from_annotation(annotation.slice)
                    )
                
                if len(template_args) == 1:
                    return CppType(name="std::vector", template_args=template_args)

        return CppType(name="auto") # Default to auto if type is not recognized

    def visit_Return(self, node: ast.Return) -> ReturnStmt:
        """Visit a Python return statement."""
        value = None
        if node.value:
            value = self.visit(node.value)
        elif self._current_function_return_type and self._current_function_return_type.name != "void":
            # If return value is None but function is not void, try to default construct
            # This is a fallback for Python functions that implicitly return None
            # but are typed to return something else.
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
                            value_args.append(Literal(value="{}", literal_type="raw_expr")) # Default construct
                value = CallExpr(callee=Identifier(name="std::make_tuple"), arguments=value_args)
            elif self._current_function_return_type.name.startswith("AludaMessages::"):
                value = CallExpr(callee=Identifier(name=self._current_function_return_type.name), arguments=[])
            else:
                value = CallExpr(callee=Identifier(name=self._current_function_return_type.name), arguments=[])

        return ReturnStmt(value=value)

    def visit_Expr(self, node: ast.Expr) -> ExprStmt:
        """Visit a Python expression statement."""
        expr = self.visit(node.value)
        if expr:
            # Special handling for `(void)t;` in Python logic (which is a C++ comment)
            # This is now removed from TOML and added directly in C++ template.
            # So this special case is no longer needed here.
            return ExprStmt(expr=expr)
        return None

    def visit_Assign(self, node: ast.Assign) -> Union[DeclStmt, List[Stmt], ExprStmt]:
        """Visit a Python assignment statement."""
        # Handle tuple unpacking: a, b = func()
        if len(node.targets) == 1 and isinstance(node.targets[0], ast.Tuple):
            # Generate a temporary variable for the tuple return
            temp_var_name = "aluda_temp_tuple_result"
            init_value = self.visit(node.value)
            temp_decl = Declaration(name=temp_var_name, type=CppType(name="auto"), init=init_value)
            
            statements: List[Stmt] = [DeclStmt(decl=temp_decl)]
            self._current_scope_vars.add(temp_var_name) # Add temp var to scope

            # Assign each element using std::get<N>()
            for i, elt in enumerate(node.targets[0].elts):
                if isinstance(elt, ast.Name):
                    var_name = elt.id
                    # Create a declaration for the unpacked variable
                    unpacked_decl = Declaration(
                        name=var_name,
                        type=CppType(name="auto"), # Type will be inferred by C++
                        init=CallExpr(
                            callee=Identifier(name=f"std::get<{i}>"),
                            arguments=[Identifier(name=temp_var_name)]
                        )
                    )
                    statements.append(DeclStmt(decl=unpacked_decl))
                    self._current_scope_vars.add(var_name) # Add unpacked var to scope
                else:
                    print(f"Warning: Unsupported element in tuple unpacking: {type(elt).__name__}. Skipping.")
            return statements

        # Handle simple assignments like x = value
        elif len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            var_name = node.targets[0].id
            init_value = self.visit(node.value)
            if init_value is None: # Ensure init_value is not None for auto declarations
                print(f"Warning: Initializer for '{var_name}' is None. Generating default.")
                init_value = Literal(value="{}", literal_type="raw_expr") # Default empty initializer list

            # Heuristic for compound assignments (e.g., x = x + y => x += y)
            if (
                isinstance(node.value, ast.BinOp)
                and isinstance(node.value.left, ast.Name)
                and node.value.left.id == var_name
            ):
                op_map_compound = {
                    ast.Add: BinaryOpKind.ADD_ASSIGN,
                    ast.Sub: BinaryOpKind.SUBTRACT_ASSIGN,
                    ast.Mult: BinaryOpKind.MULTIPLY_ASSIGN,
                    ast.Div: BinaryOpKind.DIVIDE_ASSIGN, # Note: Python 3 / is float division, // is integer division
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
            
            # If variable is already in scope, it's a re-assignment, generate ExprStmt
            if var_name in self._current_scope_vars:
                return ExprStmt(
                    expr=BinaryOp(
                        op=BinaryOpKind.ASSIGN, # Simple assignment operator
                        left=Identifier(name=var_name),
                        right=init_value
                    )
                )
            else:
                # Otherwise, it's a new declaration, generate DeclStmt
                # If initializer is a list literal and has a specific context type, use that type
                if isinstance(init_value, InitializerList) and init_value.context_type:
                    var_type = init_value.context_type
                else:
                    var_type = CppType(name="auto") # Type will be inferred by C++
                
                decl = Declaration(name=var_name, type=var_type, init=init_value)
                self._current_scope_vars.add(var_name) # Add new var to scope
                return DeclStmt(decl=decl)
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
            return Literal(value=f"{node.value}f", literal_type="float") # Add 'f' suffix for float literals
        else:
            value = str(node.value)
            literal_type = type(node.value).__name__
            return Literal(value=value, literal_type=literal_type)

    def visit_Num(self, node: ast.Num) -> Literal:
        """Visit a Python number (for older Python versions)."""
        value = str(node.n)
        literal_type = "int" if isinstance(node.n, int) else "float"
        if literal_type == "float":
            value += "f" # Add 'f' suffix
        return Literal(value=value, literal_type=literal_type)

    def visit_Str(self, node: ast.Str) -> Literal:
        """Visit a Python string (for older Python versions)."""
        return Literal(value=f'"{node.s}"', literal_type="str")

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
            else:
                return MemberExpr(object=obj, member=node.attr, is_arrow=False)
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

            # Handle print() specially - convert to std::cout
            if func_name == "print":
                result = Identifier(name="std::cout")

                for i, arg in enumerate(node.args):
                    cpp_arg = self.visit(arg)
                    if cpp_arg:
                        result = BinaryOp(
                            op=BinaryOpKind.LEFT_SHIFT, left=result, right=cpp_arg
                        )
                        if i < len(node.args) - 1: # Add space between arguments
                            result = BinaryOp(
                                op=BinaryOpKind.LEFT_SHIFT, left=result, right=Literal(value='" "', literal_type="str")
                            )

                # Add std::endl
                result = BinaryOp(
                    op=BinaryOpKind.LEFT_SHIFT,
                    left=result,
                    right=Identifier(name="std::endl"),
                )
                return result
            
            # Handle len() function
            elif func_name == "len":
                if node.args:
                    obj = self.visit(node.args[0])
                    if obj:
                        return MemberExpr(object=obj, member="size", is_arrow=False)
            
            # Handle eval() calls (often used for dynamic dispatch in Python logic)
            # This is a simplification; a robust solution would involve a lookup table or function map.
            # For now, if it's `eval(some_string_var)()`, we'll try to convert it to `this->some_string_var()`
            elif func_name == "eval":
                if len(node.args) == 1 and isinstance(node.args[0], ast.Name):
                    # Assuming eval(func_name_str) -> this->func_name_str()
                    # This is a very specific heuristic for the state machine actions/conditions
                    return CallExpr(callee=MemberExpr(object=Identifier(name="this"), member=node.args[0].id, is_arrow=True), arguments=[])
                elif len(node.args) == 1 and isinstance(node.args[0], ast.Call) and isinstance(node.args[0].func, ast.Name) and node.args[0].func.id == "find_state_by_name":
                    # This is a specific pattern from the example, needs to be handled carefully.
                    # For now, we'll just return a placeholder or error, as this is complex.
                    print("Warning: `eval(find_state_by_name(...))` pattern is not directly transpilable. Skipping.")
                    return None


        # Default function call handling
        callee = self.visit(node.func)
        arguments = []
        for arg in node.args:
            cpp_arg = self.visit(arg)
            if cpp_arg:
                arguments.append(cpp_arg)
        # Add keyword argument values as constructor arguments
        for kw in node.keywords:
            cpp_kwarg = self.visit(kw.value)
            if cpp_kwarg:
                arguments.append(cpp_kwarg)

        if callee:
            # Check if the callee is an Identifier and its name matches an Aluda message model
            if isinstance(callee, Identifier):
                original_callee_name = callee.name
                
                # Create a set of all Aluda message names for efficient lookup
                aluda_message_names = {model.__name__ for model in ALUDA_MESSAGE_MODELS}

                if original_callee_name in aluda_message_names:
                    # Prepend the namespace for C++
                    callee.name = f"AludaMessages::{original_callee_name}"
                elif original_callee_name in ["to_string", "from_string"]: # Special handling for enum helpers
                    callee.name = f"AludaMessages::{original_callee_name}"

            return CallExpr(callee=callee, arguments=arguments)
        return None

    def visit_BinOp(self, node: ast.BinOp) -> BinaryOp:
        """Visit a Python binary operation."""
        # Map Python operators to C++ operators
        op_map = {
            ast.Add: BinaryOpKind.ADD,
            ast.Sub: BinaryOpKind.SUBTRACT,
            ast.Mult: BinaryOpKind.MULTIPLY,
            ast.Div: BinaryOpKind.DIVIDE, # Note: Python 3 / is float division, // is integer division
            ast.Mod: BinaryOpKind.MODULO,
            ast.BitAnd: BinaryOpKind.BITWISE_AND,
            ast.BitOr: BinaryOpKind.BITWISE_OR,
            ast.BitXor: BinaryOpKind.BITWISE_XOR,
            ast.LShift: BinaryOpKind.LEFT_SHIFT,
            ast.RShift: BinaryOpKind.RIGHT_SHIFT,
        }

        op = op_map.get(type(node.op), BinaryOpKind.ADD) # Default to ADD if unknown
        left = self.visit(node.left)
        right = self.visit(node.right)

        if left and right:
            return BinaryOp(op=op, left=left, right=right)
        return None

    def visit_Compare(self, node: ast.Compare) -> Expr:
        """Visit a Python comparison operation."""
        # Handle comparison chains like a < b < c
        left = self.visit(node.left)

        # If left is None, we can't create a valid comparison
        if left is None:
            return None

        # Map Python comparison operators to C++
        op_map = {
            ast.Eq: BinaryOpKind.EQUALITY,
            ast.NotEq: BinaryOpKind.INEQUALITY,
            ast.Lt: BinaryOpKind.LESS_THAN,
            ast.LtE: BinaryOpKind.LESS_EQUAL,
            ast.Gt: BinaryOpKind.GREATER_THAN,
            ast.GtE: BinaryOpKind.GREATER_EQUAL,
        }

        # For simple comparisons (single operator)
        if len(node.ops) == 1 and len(node.comparators) == 1:
            op = op_map.get(type(node.ops[0]), BinaryOpKind.EQUALITY)
            right = self.visit(node.comparators[0])
            if right is None:
                return None
            return BinaryOp(op=op, left=left, right=right)

        # For comparison chains, convert to logical AND
        result = None
        current_left = left

        for i, (op, comparator) in enumerate(zip(node.ops, node.comparators)):
            cpp_op = op_map.get(type(op), BinaryOpKind.EQUALITY)
            right = self.visit(comparator)
            if right is None:
                continue

            comparison = BinaryOp(op=cpp_op, left=current_left, right=right) # Changed from `comparison` to `right`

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

        # Combine all values with the operator
        result = self.visit(node.values[0])
        for value in node.values[1:]:
            right = self.visit(value)
            if result and right:
                result = BinaryOp(op=cpp_op, left=result, right=right)

        return result

    def visit_UnaryOp(self, node: ast.UnaryOp) -> UnaryOp:
        """Visit a Python unary operation."""
        # Map Python unary operators to C++ operators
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

        # Convert then branch
        then_stmts = []
        for stmt in node.body:
            cpp_stmt = self.visit(stmt)
            if isinstance(cpp_stmt, list):
                then_stmts.extend(cpp_stmt)
            elif cpp_stmt:
                then_stmts.append(cpp_stmt)
        then_branch = CompoundStmt(body=then_stmts)

        # Convert else branch if present
        else_branch = None
        if node.orelse:
            # Check if the else branch is a single if statement (elif case)
            if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
                # This is an elif - convert to nested if
                else_branch = self.visit(node.orelse[0])
            else:
                # Regular else branch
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
        # Handle range() calls specially
        if (
            isinstance(node.iter, ast.Call)
            and isinstance(node.iter.func, ast.Name)
            and node.iter.func.id == "range"
        ):

            # Convert for i in range(n) to C++ for loop
            if isinstance(node.target, ast.Name):
                loop_var = node.target.id

                # Handle different range() patterns
                if len(node.iter.args) == 1:
                    # range(n) -> for(int i = 0; i < n; ++i)
                    start = Literal(value="0", literal_type="int")
                    end = self.visit(node.iter.args[0])
                    step = Literal(value="1", literal_type="int")
                elif len(node.iter.args) == 2:
                    # range(start, end)
                    start = self.visit(node.iter.args[0])
                    end = self.visit(node.iter.args[1])
                    step = Literal(value="1", literal_type="int")
                else:
                    # range(start, end, step)
                    start = self.visit(node.iter.args[0])
                    end = self.visit(node.iter.args[1])
                    step = self.visit(node.iter.args[2])

                if not end:
                    return None

                # Create for loop components
                init_decl = Declaration(
                    name=loop_var, type=CppType(name="int32_t"), init=start # Use int32_t
                )
                condition = BinaryOp(
                    op=BinaryOpKind.LESS_THAN, left=Identifier(name=loop_var), right=end
                )
                increment = UnaryOp(
                    op=UnaryOpKind.POST_INCREMENT,
                    operand=Identifier(name=loop_var),
                    is_postfix=True,
                )

                # Convert body
                body_stmts = []
                # Add loop variable to scope
                self._current_scope_vars.add(loop_var)
                for stmt in node.body:
                    cpp_stmt = self.visit(stmt)
                    if isinstance(cpp_stmt, list):
                        body_stmts.extend(cpp_stmt)
                    elif cpp_stmt:
                        body_stmts.append(cpp_stmt)
                # Remove loop variable from scope after loop
                self._current_scope_vars.remove(loop_var)
                body = CompoundStmt(body=body_stmts)

                return ForStmt(
                    init=init_decl, condition=condition, increment=increment, body=body
                )
        # Handle 'for item in items:' for lists
        elif (
            isinstance(node.iter, ast.Name)
            and isinstance(node.target, ast.Name)
            and node.iter.id in self._current_scope_vars # Assume 'items' is already declared
        ):
            list_name = node.iter.id
            item_name = node.target.id
            
            # Generate a C-style for loop: for (int i = 0; i < list_name.size(); ++i) { auto item_name = list_name[i]; ... }
            index_var = f"aluda_idx_{item_name}" # Unique index variable name
            
            init_decl = Declaration(name=index_var, type=CppType(name="int32_t"), init=Literal(value="0", literal_type="int"))
            condition = BinaryOp(op=BinaryOpKind.LESS_THAN, left=Identifier(name=index_var), right=MemberExpr(object=Identifier(name=list_name), member="size", is_arrow=False))
            increment = UnaryOp(op=UnaryOpKind.POST_INCREMENT, operand=Identifier(name=index_var), is_postfix=True)

            # Body of the for loop will include the item declaration and original loop body
            loop_body_stmts = []
            # Add index variable to scope
            self._current_scope_vars.add(index_var)

            # auto item_name = list_name[index_var];
            item_access_expr = MemberExpr(object=Identifier(name=list_name), member=f"[{index_var}]", is_arrow=False) # Simplified array access
            item_decl = Declaration(name=item_name, type=CppType(name="auto"), init=item_access_expr)
            loop_body_stmts.append(DeclStmt(decl=item_decl))
            self._current_scope_vars.add(item_name) # Add item variable to scope

            for stmt in node.body:
                cpp_stmt = self.visit(stmt)
                if isinstance(cpp_stmt, list):
                    loop_body_stmts.extend(cpp_stmt)
                elif cpp_stmt:
                    loop_body_stmts.append(cpp_stmt)
            
            # Remove item and index variables from scope after loop
            self._current_scope_vars.remove(item_name)
            self._current_scope_vars.remove(index_var)

            body = CompoundStmt(body=loop_body_stmts)

            return ForStmt(init=init_decl, condition=condition, increment=increment, body=body)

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
        
        # Try to infer context type for initializer list if elements are present and uniform
        context_type = None
        if elements:
            # This is a heuristic: assume all elements are of the same type as the first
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
                # Cannot infer type from identifier alone without symbol table
                pass
            elif isinstance(elements[0], CallExpr) and isinstance(elements[0].callee, Identifier) and elements[0].callee.name.startswith("AludaMessages::"):
                first_elem_type = CppType(name=elements[0].callee.name)

            if first_elem_type:
                context_type = CppType(name="std::vector", template_args=[first_elem_type])
        elif node.ctx == ast.Load(): # Handle empty list literal `[]`
            # If it's an empty list, and we have a type hint, that type hint should be used.
            # This is hard to get from `ast.List` directly without a symbol table.
            # For now, rely on explicit type hints in Python code (e.g., `x: list[float] = []`).
            pass


        return InitializerList(elements=elements, context_type=context_type)

    def visit_Dict(self, node: ast.Dict) -> InitializerList:
        """Visit a Python dictionary literal."""
        elements = []
        for key, value in zip(node.keys, node.values):
            # Create pair-like structure
            key_expr = self.visit(key)
            value_expr = self.visit(value)
            if key_expr and value_expr:
                # For now, represent as initializer list of pairs
                elements.append(InitializerList(elements=[key_expr, value_expr]))

        return InitializerList(elements=elements)


def python_code_to_cpp_ast(python_code: str) -> TranslationUnit:
    """
    Convert Python source code to C++ AST.

    Args:
        python_code: Python source code as a string

    Returns:
        TranslationUnit representing the C++ AST
    """
    # Parse Python code into Python AST
    python_ast = ast.parse(python_code)

    # Transform Python AST to C++ AST
    transformer = PythonToCppTransformer()
    cpp_ast = transformer.visit(python_ast)

    return cpp_ast
