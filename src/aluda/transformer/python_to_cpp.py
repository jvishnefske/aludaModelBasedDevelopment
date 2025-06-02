import ast
from typing import Dict, List, Any, Optional, Set, Union, Tuple
from aluda.transformer.cpp_ast_pydantic import (
    BinaryOp, BinaryOpKind, UnaryOp, UnaryOpKind, Expr, Stmt,
    Identifier, Literal, CallExpr, ForStmt, CompoundStmt, ReturnStmt,
    ExprStmt, Declaration, FunctionDecl, Parameter, CppType, IfStmt,
    MemberExpr, WhileStmt, BreakStmt, ContinueStmt, StructDecl,
    TranslationUnit, IncludeDirective, InitializerList
)

class PythonToCppTransformer(ast.NodeTransformer):
    """
    Transforms Python AST nodes into equivalent C++ AST nodes.
    This transformer focuses on a subset of Python suitable for embedded control logic (math, state machines).
    """

    def __init__(self):
        self.context: Dict[str, Any] = {} # Can be used for symbol table, etc.
        self.variable_types: Dict[str, CppType] = {} # Keeps track of defined variable types during transformation
        self.current_function: Optional[str] = None
        self.required_includes: Set[Tuple[str, bool]] = set() # (filename, is_system_include)

    def _infer_type_from_python_literal(self, node: ast.AST) -> CppType:
        """Attempt to infer the C++ type from a Python AST node representing a literal."""
        if isinstance(node, (ast.Constant, ast.Num)): # ast.Num for Python < 3.8
            if isinstance(node.value, int):
                return CppType(name="int")
            elif isinstance(node.value, float):
                return CppType(name="double")
            elif isinstance(node.value, bool):
                return CppType(name="bool")
            elif isinstance(node.value, str):
                self.required_includes.add(("string", True))
                return CppType(name="std::string")
            elif node.value is None:
                return CppType(name="void*") # Placeholder for nullptr
        elif isinstance(node, ast.Str): # ast.Str for Python < 3.8
            self.required_includes.add(("string", True))
            return CppType(name="std::string")
        elif isinstance(node, ast.NameConstant): # ast.NameConstant for Python < 3.8
            if node.value is True or node.value is False:
                return CppType(name="bool")
            elif node.value is None:
                return CppType(name="void*")
        elif isinstance(node, ast.List):
            self.required_includes.add(("vector", True))
            if node.elts:
                elem_type = self._infer_type_from_python_literal(node.elts[0])
                if elem_type.name == "auto": # If first element couldn't infer, default to int/double
                    if any(isinstance(e, (ast.Num, ast.Constant)) and isinstance(e.value, (int, float)) for e in node.elts):
                        elem_type = CppType(name="double") # Assume double for mixed numbers or untyped
                    elif any(isinstance(e, (ast.Str, ast.Constant)) and isinstance(e.value, str) for e in node.elts):
                        elem_type = CppType(name="std::string") # Assume common string type
                return CppType(name="std::vector", template_args=[elem_type])
            return CppType(name="std::vector", template_args=[CppType(name="void")]) # Unknown type

        # Fallback for complex expressions or non-literals
        return CppType(name="auto") # Or raise error if strict typing is required

    def binary_op_kind(self, op: ast.operator) -> BinaryOpKind:
        """Convert Python binary operator to C++ binary operator kind."""
        if isinstance(op, ast.Add): return BinaryOpKind.ADD
        elif isinstance(op, ast.Sub): return BinaryOpKind.SUBTRACT
        elif isinstance(op, ast.Mult): return BinaryOpKind.MULTIPLY
        elif isinstance(op, ast.Div): return BinaryOpKind.DIVIDE # Note: Python / is float div, C++ / is int div for int types. Will be handled by type casting later.
        elif isinstance(op, ast.Mod): return BinaryOpKind.MODULO
        elif isinstance(op, ast.BitAnd): return BinaryOpKind.BITWISE_AND
        elif isinstance(op, ast.BitOr): return BinaryOpKind.BITWISE_OR
        elif isinstance(op, ast.BitXor): return BinaryOpKind.BITWISE_XOR
        elif isinstance(op, ast.LShift): return BinaryOpKind.LEFT_SHIFT
        elif isinstance(op, ast.RShift): return BinaryOpKind.RIGHT_SHIFT
        elif isinstance(op, ast.And): return BinaryOpKind.LOGICAL_AND
        elif isinstance(op, ast.Or): return BinaryOpKind.LOGICAL_OR
        elif isinstance(op, ast.Eq): return BinaryOpKind.EQUALITY
        elif isinstance(op, ast.NotEq): return BinaryOpKind.INEQUALITY
        elif isinstance(op, ast.Lt): return BinaryOpKind.LESS_THAN
        elif isinstance(op, ast.LtE): return BinaryOpKind.LESS_EQUAL
        elif isinstance(op, ast.Gt): return BinaryOpKind.GREATER_THAN
        elif isinstance(op, ast.GtE): return BinaryOpKind.GREATER_EQUAL
        else:
            raise ValueError(f"Unsupported binary operator in Python AST: {type(op).__name__}")

    def unary_op_kind(self, op: ast.unaryop) -> UnaryOpKind:
        """Convert Python unary operator to C++ unary operator kind."""
        if isinstance(op, ast.UAdd): return UnaryOpKind.PLUS
        elif isinstance(op, ast.USub): return UnaryOpKind.MINUS
        elif isinstance(op, ast.Not): return UnaryOpKind.NOT
        elif isinstance(op, ast.Invert): return UnaryOpKind.BITWISE_NOT
        else:
            raise ValueError(f"Unsupported unary operator in Python AST: {type(op).__name__}")

    def python_type_to_cpp_type(self, py_type_str: str) -> CppType:
        """Convert Python type hint string to C++ type string."""
        if '[' in py_type_str and ']' in py_type_str: # e.g. list[float], tuple[int, str]
            container_type = py_type_str.split('[')[0]
            inner_types_str = py_type_str.split('[')[1].strip(']').split(',')
            template_args = [self.python_type_to_cpp_type(t.strip()) for t in inner_types_str]

            if container_type == "list":
                self.required_includes.add(("vector", True))
                # For single template argument `list[float]` -> `std::vector<float>`
                # For `tuple[int, str]` becomes `std::tuple<int, std::string>`
                return CppType(name="std::vector", template_args=[template_args[0]]) if len(template_args) == 1 else CppType(name="std::tuple", template_args=template_args)
            elif container_type == "dict":
                self.required_includes.add(("map", True))
                return CppType(name="std::map", template_args=template_args)
            elif container_type == "tuple":
                 self.required_includes.add(("tuple", True))
                 return CppType(name="std::tuple", template_args=template_args)
            else:
                # Handle user-defined generic types or raise error
                return CppType(name=py_type_str)


        type_map = {
            "int": CppType(name="int"),
            "float": CppType(name="float"),
            "str": CppType(name="std::string"),
            "bool": CppType(name="bool"),
            "None": CppType(name="void"), # For return types
            "tuple": CppType(name="std::tuple"), # For tuple return types
        }
        # Add includes for standard library types
        if py_type_str == "str": self.required_includes.add(("string", True))
        if py_type_str == "bool": self.required_includes.add(("stdbool.h", True)) # Sometimes needed for bool type
        if py_type_str == "tuple": self.required_includes.add(("tuple", True))

        # Check for AludaMessage types (passed as string names)
        # We need a way to check if it's a known AludaMessage. For now, assume if not primitive, it's a message.
        if py_type_str not in type_map and py_type_str.startswith('M_') and py_type_str.endswith('_T'): # Example convention for Aluda message types
            return CppType(name=py_type_str) # Assume it's a user-defined AuldaMessage type
        elif py_type_str not in type_map and py_type_str[0].isupper(): # Another heuristic for custom types
            return CppType(name=py_type_str)


        return type_map.get(py_type_str, CppType(name="auto")) # Default to auto or original name

    # --- Visit Methods for Python AST Nodes ---

    def visit_Module(self, node: ast.Module) -> TranslationUnit:
        """Visit a Python module and convert it to a C++ translation unit."""
        declarations = []
        for item in node.body:
            result = self.visit(item)
            if result is not None:
                if isinstance(result, list): # For multiple statements from one Python node
                    declarations.extend(result)
                else:
                    declarations.append(result)

        # Ensure unique includes
        includes_directives = [
            IncludeDirective(filename=name, is_system_include=is_system)
            for name, is_system in self.required_includes
        ]
        return TranslationUnit(includes=includes_directives, declarations=declarations)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> FunctionDecl:
        """Visit a Python function definition and convert it to a C++ function declaration."""
        # Store current function context
        old_function = self.current_function
        self.current_function = node.name
        original_variable_types = self.variable_types.copy() # Snapshot and restore local vars

        # Determine return type
        return_cpp_type = CppType(name="void") # Default
        if node.returns:
            if isinstance(node.returns, ast.Name):
                return_cpp_type = self.python_type_to_cpp_type(node.returns.id)
            elif isinstance(node.returns, ast.Subscript) and isinstance(node.returns.value, ast.Name) and node.returns.value.id == 'tuple':
                 # Handle tuple[Type1, Type2]
                 elts = node.returns.slice.elts if hasattr(node.returns.slice, 'elts') else [node.returns.slice]
                 template_args = [self.python_type_to_cpp_type(e.id) for e in elts if isinstance(e, ast.Name)]
                 return_cpp_type = CppType(name="std::tuple", template_args=template_args)
                 self.required_includes.add(("tuple", True))

        # Process parameters
        cpp_parameters = []
        for arg in node.args.args:
            param_cpp_type = CppType(name="auto") # Default
            if arg.annotation:
                if isinstance(arg.annotation, ast.Name):
                    param_cpp_type = self.python_type_to_cpp_type(arg.annotation.id)
                elif isinstance(arg.annotation, ast.Subscript) and isinstance(arg.annotation.value, ast.Name) and arg.annotation.value.id == "list":
                    inner_type_node = arg.annotation.slice.elts[0] if hasattr(arg.annotation.slice, 'elts') else arg.annotation.slice
                    if isinstance(inner_type_node, ast.Name):
                        param_cpp_type = CppType(name="std::vector", template_args=[self.python_type_to_cpp_type(inner_type_node.id)])
                        self.required_includes.add(("vector", True))
            self.variable_types[arg.arg] = param_cpp_type # Add to local scope
            cpp_parameters.append(Parameter(name=arg.arg, type=param_cpp_type))

        # Process function body (statements)
        body_statements = []
        for stmt in node.body:
            visited_stmt = self.visit(stmt)
            if visited_stmt is not None:
                if isinstance(visited_stmt, list):
                    body_statements.extend(visited_stmt)
                else:
                    body_statements.append(visited_stmt)

        # Restore context
        self.current_function = old_function
        self.variable_types = original_variable_types

        function_decl = FunctionDecl(
            name=node.name,
            return_type=return_cpp_type,
            parameters=cpp_parameters,
            body=CompoundStmt(body=body_statements)
        )
        return function_decl

    def visit_ClassDef(self, node: ast.ClassDef) -> StructDecl:
        """
        Visit a Python class definition. Currently, focuses on simple structural translation
        for POD-like classes, not full behavioral class translation.
        """
        fields = []
        methods = []

        # For AludaMessage definition, it's typically a BaseModel, which is mainly data.
        # So we'll map annotated assignments to C++ fields.
        # Python methods within Python classes are treated as independent functions for now.
        # Full class method translation would require more sophisticated context awareness.

        for item in node.body:
            if isinstance(item, (ast.AnnAssign, ast.Assign)):
                # Assuming top-level annotated assignments are class members
                if len(item.targets) == 1 and isinstance(item.targets[0], ast.Name):
                    name = item.targets[0].id
                    field_type = CppType(name="auto")
                    if isinstance(item, ast.AnnAssign) and item.annotation:
                        if isinstance(item.annotation, ast.Name):
                            field_type = self.python_type_to_cpp_type(item.annotation.id)
                        elif isinstance(item.annotation, ast.Subscript) and isinstance(item.annotation.value, ast.Name) and item.annotation.value.id == "list":
                            inner_type_node = item.annotation.slice.elts[0] if hasattr(item.annotation.slice, 'elts') else item.annotation.slice
                            if isinstance(inner_type_node, ast.Name):
                                field_type = CppType(name="std::vector", template_args=[self.python_type_to_cpp_type(inner_type_node.id)])
                                self.required_includes.add(("vector", True))
                        # Handle other complex annotations if needed
                    elif isinstance(item, ast.Assign) and item.value: # For non-annotated assignments, try to infer
                        field_type = self._infer_type_from_python_literal(item.value)

                    init_expr = self.visit(item.value) if item.value else None
                    fields.append(Declaration(name=name, type=field_type, init=init_expr))
            elif isinstance(item, ast.FunctionDef):
                 # For simplicity, treat as a global function for now, or ignore if specific to Python's object model.
                 # In a full class translation, these would become FunctionDecl within StructDecl.
                 # For AludaMessage, methods are generally not expected to be translated.
                 pass # Methods within user_messages are Pydantic internal, not for C++ generation.

        return StructDecl(
            name=node.name,
            fields=fields,
            methods=methods # Will be empty for AludaMessage translation
        )

    def visit_Return(self, node: ast.Return) -> ReturnStmt:
        """Visit a Python return statement and convert it to a C++ return statement."""
        value = None
        if node.value:
            value = self.visit(node.value)
        return ReturnStmt(value=value)

    def visit_Assign(self, node: ast.Assign) -> Union[ExprStmt, Declaration]:
        """Visit a Python assignment and convert it to a C++ assignment or declaration."""
        if len(node.targets) != 1:
            raise ValueError("Multiple assignment targets not supported (e.g., a, b = 1, 2).")

        target = node.targets[0]
        value = self.visit(node.value)

        decl_name = None
        if isinstance(target, ast.Name):
            decl_name = target.id
        elif isinstance(target, ast.Tuple): # For tuple unpacking, e.g. `a, b = func()`
            # This is complex and might not be supported directly in C++ like this
            # For `t, y = func()` where func returns `std::tuple<float, std::vector<float>>`
            # This would expand to `std::tie(t, y) = func();` or `auto [t, y] = func();`
            # For MVP, simplify: rely on `auto` and let C++ infer for tuple unpacking
            decl_name = ", ".join([e.id for e in target.elts if isinstance(e, ast.Name)])
            # Mark these as new variables, using `auto`
            for e in target.elts:
                if isinstance(e, ast.Name):
                    self.variable_types[e.id] = CppType(name="auto") # Infer later if needed

        if decl_name: # Simple name assignment
            # Check if this is a new variable (declaration) or reassignment
            if decl_name not in self.variable_types:
                # New variable declaration (infer type from value)
                var_type = self._infer_type_from_python_literal(node.value)
                self.variable_types[decl_name] = var_type # Store inferred type

                return Declaration(
                    name=decl_name,
                    type=var_type,
                    init=value
                )
            else:
                # Reassignment of existing variable
                return ExprStmt(
                    expr=BinaryOp(
                        op=BinaryOpKind.ASSIGNMENT,
                        left=Identifier(name=decl_name),
                        right=value
                    )
                )
        elif isinstance(target, ast.Attribute):
            # Handle attribute assignment (e.g., obj.attr = value)
            obj = self.visit(target.value)
            return ExprStmt(
                expr=BinaryOp(
                    op=BinaryOpKind.ASSIGNMENT,
                    left=MemberExpr(
                        object=obj,
                        member=target.attr,
                        is_arrow=False # Use . for now, unless explicit pointers are introduced
                    ),
                    right=value
                )
            )
        elif isinstance(target, ast.Subscript):
            # Handle subscript assignment (e.g., lst[idx] = value)
            base_obj = self.visit(target.value)
            idx_expr = self.visit(target.slice.value if hasattr(target.slice, 'value') else target.slice)
            return ExprStmt(
                expr=BinaryOp(
                    op=BinaryOpKind.ASSIGNMENT,
                    left=CallExpr(
                        callee=MemberExpr(
                            object=base_obj,
                            member="operator[]", # Access using operator[]
                            is_arrow=False
                        ),
                        arguments=[idx_expr]
                    ),
                    right=value
                )
            )
        else:
            raise ValueError(f"Unsupported assignment target type: {type(target).__name__}")

    def visit_AnnAssign(self, node: ast.AnnAssign) -> Declaration:
        """Visit a Python annotated assignment and convert it to a C++ declaration."""
        if not isinstance(node.target, ast.Name):
            raise ValueError(f"Annotated assignment target must be a simple name, not {type(node.target).__name__}")

        var_name = node.target.id
        var_cpp_type = CppType(name="auto") # Default or infer from annotation
        if isinstance(node.annotation, ast.Name):
            var_cpp_type = self.python_type_to_cpp_type(node.annotation.id)
        elif isinstance(node.annotation, ast.Subscript) and isinstance(node.annotation.value, ast.Name) and node.annotation.value.id == "list":
            inner_type_node = node.annotation.slice.elts[0] if hasattr(node.annotation.slice, 'elts') else node.annotation.slice
            if isinstance(inner_type_node, ast.Name):
                var_cpp_type = CppType(name="std::vector", template_args=[self.python_type_to_cpp_type(inner_type_node.id)])
                self.required_includes.add(("vector", True))

        self.variable_types[var_name] = var_cpp_type # Store type

        init_expr = self.visit(node.value) if node.value else None
        return Declaration(name=var_name, type=var_cpp_type, init=init_expr)

    def visit_For(self, node: ast.For) -> ForStmt:
        """Visit a Python for loop. Currently only supports `for i in range(...)`."""
        if (isinstance(node.iter, ast.Call) and
            isinstance(node.iter.func, ast.Name) and
            node.iter.func.id == "range"):

            args = [self.visit(arg) for arg in node.iter.args] # should be Expr list

            start_val = Literal(value="0", literal_type="int")
            end_val: Optional[Expr] = None
            step_val = Literal(value="1", literal_type="int")

            if len(args) == 1:
                end_val = args[0]
            elif len(args) == 2:
                start_val = args[0]
                end_val = args[1]
            elif len(args) == 3:
                start_val = args[0]
                end_val = args[1]
                step_val = args[2]
            else:
                raise ValueError("range() supports 1, 2, or 3 arguments.")

            if not isinstance(node.target, ast.Name):
                raise ValueError("For loop target must be a simple variable name for range-based loops.")

            iter_var_name = node.target.id
            iter_var_type = CppType(name="int") # range always gives integers

            # Add / update variable type in scope
            self.variable_types[iter_var_name] = iter_var_type

            # Initializer: int i = start_val;
            init_decl = Declaration(name=iter_var_name, type=iter_var_type, init=start_val)

            # Condition: i < end_val
            condition_expr = BinaryOp(op=BinaryOpKind.LESS_THAN, left=Identifier(name=iter_var_name), right=end_val)

            # Increment: i += step_val or i++
            increment_expr: Expr
            if isinstance(step_val, Literal) and step_val.value == "1":
                increment_expr = UnaryOp(op=UnaryOpKind.POST_INCREMENT, operand=Identifier(name=iter_var_name), is_postfix=True)
            else:
                increment_expr = BinaryOp(op=BinaryOpKind.ADD_ASSIGN, left=Identifier(name=iter_var_name), right=step_val)

            # Process loop body
            body_stmts = [self.visit(stmt) for stmt in node.body if self.visit(stmt) is not None]
            body_compound = CompoundStmt(body=body_stmts)

            return ForStmt(init=init_decl, condition=condition_expr, increment=increment_expr, body=body_compound)
        else:
            # Fallback for unsupported for loops (e.g., iterating over lists, dictionaries)
            # Will produce a warning comment if desired, or raise an error.
            self.required_includes.add(("iostream", True)) # For std::cerr
            return ExprStmt(
                expr=CallExpr(
                    callee=MemberExpr(
                        object=Identifier(name="std::cerr"),
                        member="operator<<",
                        is_arrow=False
                    ),
                    arguments=[
                        Literal(value=f"\"WARNING: Unhandled Python for loop: for {ast.unparse(node.target)} in {ast.unparse(node.iter)}\"", literal_type="string"),
                        Identifier(name="std::endl")
                    ]
                )
            )


    def visit_While(self, node: ast.While) -> WhileStmt:
        """Visit a Python while loop and convert it to a C++ while loop."""
        condition = self.visit(node.test)
        body_stmts = [self.visit(stmt) for stmt in node.body if self.visit(stmt) is not None]
        body_compound = CompoundStmt(body=body_stmts)
        return WhileStmt(condition=condition, body=body_compound)

    def visit_If(self, node: ast.If) -> IfStmt:
        """Visit a Python if statement and convert it to a C++ if statement."""
        condition = self.visit(node.test)
        then_branch_stmts = [self.visit(stmt) for stmt in node.body if self.visit(stmt) is not None]
        then_branch = CompoundStmt(body=then_branch_stmts)

        else_branch: Optional[Stmt] = None
        if node.orelse:
            if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
                # Handle elif via nested IfStmt
                else_branch = self.visit(node.orelse[0])
            else:
                else_branch_stmts = [self.visit(stmt) for stmt in node.orelse if self.visit(stmt) is not None]
                else_branch = CompoundStmt(body=else_branch_stmts)
        return IfStmt(condition=condition, then_branch=then_branch, else_branch=else_branch)

    def visit_BinOp(self, node: ast.BinOp) -> BinaryOp:
        """Visit a Python binary operation and convert it to a C++ binary operation."""
        left = self.visit(node.left)
        right = self.visit(node.right)
        op = self.binary_op_kind(node.op)
        return BinaryOp(op=op, left=left, right=right)

    def visit_UnaryOp(self, node: ast.UnaryOp) -> UnaryOp:
        """Visit a Python unary operation and convert it to a C++ unary operation."""
        operand = self.visit(node.operand)
        op = self.unary_op_kind(node.op)
        return UnaryOp(op=op, operand=operand, is_postfix=False) # Python doesn't have true postfix ops

    def visit_Call(self, node: ast.Call) -> CallExpr:
        """Visit a Python function call and convert it to a C++ function call."""
        callee = self.visit(node.func)
        arguments = [self.visit(arg) for arg in node.args]

        if isinstance(node.func, ast.Name):
            func_name = node.func.id
            if func_name == "print":
                self.required_includes.add(("iostream", True))
                # Convert print() to std::cout << args << std::endl;
                # Note: This is an oversimplification for multiple arguments.
                # A proper implementation would link arguments with '<<'.
                # For this MVP, we'll just put the first argument, and add endl.
                if arguments:
                    first_arg = arguments[0]
                    # Create a chain of << operations
                    cout_expr = MemberExpr(object=Identifier(name="std::cout"), member="operator<<", is_arrow=False)
                    chain_expr = BinaryOp(op=BinaryOpKind.LEFT_SHIFT, left=Identifier(name="std::cout"), right=first_arg)
                    for arg in arguments[1:]:
                        chain_expr = BinaryOp(op=BinaryOpKind.LEFT_SHIFT, left=chain_expr, right=arg)
                    chain_expr = BinaryOp(op=BinaryOpKind.LEFT_SHIFT, left=chain_expr, right=Identifier(name="std::endl"))
                    return chain_expr
                else: # Empty print() -> std::cout << std::endl;
                    return BinaryOp(op=BinaryOpKind.LEFT_SHIFT, left=Identifier(name="std::cout"), right=Identifier(name="std::endl"))
            elif func_name == "len":
                if arguments and isinstance(arguments[0], Expr):
                    # len(obj) -> obj.size() OR obj.length()
                    # Prefer .size() for vectors/containers
                    if isinstance(arguments[0], Identifier) and self.variable_types.get(arguments[0].name, CppType(name="")).name.startswith("std::vector"):
                        self.required_includes.add(("vector", True))
                        return CallExpr(callee=MemberExpr(object=arguments[0], member="size", is_arrow=False), arguments=[])
                    else: # Fallback to .length() or just a member
                        return CallExpr(callee=MemberExpr(object=arguments[0], member="length", is_arrow=False), arguments=[])
            elif func_name == "round":
                self.required_includes.add(("cmath", True))
                return CallExpr(callee=Identifier(name="std::round"), arguments=arguments) # or floor, ceil as needed
            elif func_name == "int": # Explicit type casting for integers
                return CallExpr(callee=Identifier(name="static_cast<int>"), arguments=arguments)
            elif func_name == "float": # Explicit type casting for floats/doubles
                return CallExpr(callee=Identifier(name="static_cast<float>"), arguments=arguments) # or double

        return CallExpr(callee=callee, arguments=arguments)

    def visit_Attribute(self, node: ast.Attribute) -> MemberExpr:
        """Visit a Python attribute access (e.g., obj.attr) and convert it to a C++ member expression."""
        obj = self.visit(node.value)
        return MemberExpr(object=obj, member=node.attr, is_arrow=False) # Use . for now, assuming non-pointer objects

    def visit_Name(self, node: ast.Name) -> Identifier:
        """Visit a Python name and convert it to a C++ identifier or literal."""
        if node.id == "True": return Literal(value="true", literal_type="bool")
        elif node.id == "False": return Literal(value="false", literal_type="bool")
        elif node.id == "None": return Literal(value="nullptr", literal_type="nullptr_t")
        elif node.id == "self": # Python 'self' typically maps to 'this' in C++ methods
            return Identifier(name="this") # This will be used in a specific C++ codegen context
        return Identifier(name=node.id)

    def visit_Constant(self, node: ast.Constant) -> Literal:
        """Visit a Python constant (str, int, float, bool, None) and convert it to a C++ literal."""
        if isinstance(node.value, str):
            self.required_includes.add(("string", True))
            return Literal(value=f'"{node.value}"', literal_type="string")
        elif isinstance(node.value, bool):
            return Literal(value=str(node.value).lower(), literal_type="bool")
        elif isinstance(node.value, (int, float)):
            return Literal(value=str(node.value), literal_type=type(node.value).__name__)
        elif node.value is None:
            return Literal(value="nullptr", literal_type="nullptr_t")
        else:
            return Literal(value=str(node.value), literal_type="auto")

    # For Python < 3.8 compatibility, use these specific node visitors
    def visit_Num(self, node: ast.Num) -> Literal:
        return self.visit_Constant(ast.Constant(node.n))

    def visit_Str(self, node: ast.Str) -> Literal:
        return self.visit_Constant(ast.Constant(node.s))

    def visit_NameConstant(self, node: ast.NameConstant) -> Literal:
        return self.visit_Constant(ast.Constant(node.value))

    def visit_List(self, node: ast.List) -> InitializerList:
        """Visit a Python list literal and convert it to a C++ InitializerList."""
        self.required_includes.add(("vector", True))
        elem_exprs = [self.visit(elt) for elt in node.elts]

        # Try to infer the base type for `std::vector<Type>{...}`
        if elem_exprs:
            # Heuristic: Pick the type of the first element, or default if mixed
            first_elem_type: Optional[CppType] = None
            if isinstance(elem_exprs[0], Literal):
                if elem_exprs[0].literal_type == "int": first_elem_type = CppType(name="int")
                elif elem_exprs[0].literal_type == "float": first_elem_type = CppType(name="float")
                elif elem_exprs[0].literal_type == "bool": first_elem_type = CppType(name="bool")
                elif elem_exprs[0].literal_type == "string": first_elem_type = CppType(name="std::string")
            # If auto, or non-literal, just use auto as template arg type
            if first_elem_type is None:
                first_elem_type = CppType(name="auto")

            context_cpp_type = CppType(name="std::vector", template_args=[first_elem_type])
            return InitializerList(elements=elem_exprs, context_type=context_cpp_type)
        else:
            # Empty list
            return InitializerList(elements=[], context_type=CppType(name="std::vector", template_args=[CppType(name="void")]))

    def visit_Dict(self, node: ast.Dict) -> InitializerList:
        """
        Visit a Python dict literal. Maps to std::map initializer list as pair.
        Requires <map> and <utility> (for std::make_pair).
        """
        self.required_includes.add(("map", True))
        self.required_includes.add(("utility", True)) # For std::make_pair

        elements = []
        key_type: Optional[CppType] = None
        value_type: Optional[CppType] = None

        if node.keys and node.values:
            # Infer types from first key-value pair for templating
            key_type = self._infer_type_from_python_literal(node.keys[0])
            value_type = self._infer_type_from_python_literal(node.values[0])

        for key, value in zip(node.keys, node.values):
            elements.append(
                CallExpr(
                    callee=Identifier(name="std::make_pair"),
                    arguments=[self.visit(key), self.visit(value)]
                )
            )
        
        map_cpp_type = CppType(name="std::map", template_args=[key_type or CppType(name="void"), value_type or CppType(name="void")])
        return InitializerList(elements=elements, context_type=map_cpp_type)


    def visit_Break(self, node: ast.Break) -> BreakStmt:
        return BreakStmt()

    def visit_Continue(self, node: ast.Continue) -> ContinueStmt:
        return ContinueStmt()

    def visit_Compare(self, node: ast.Compare) -> Expr:
        """
        Visit a Python comparison. Handles chained comparisons by combining with logical AND.
        """
        if not node.ops or not node.comparators:
            raise ValueError("Invalid comparison node.")

        left_expr = self.visit(node.left)
        comparisons: List[Expr] = []

        for i, op_node in enumerate(node.ops):
            right_expr = self.visit(node.comparators[i])
            comparison_op = self.binary_op_kind(op_node)
            comparisons.append(BinaryOp(op=comparison_op, left=left_expr, right=right_expr))
            left_expr = right_expr # For chaining: a < b < c => (a < b) && (b < c)

        if not comparisons:
            raise ValueError("No comparisons generated.")

        # Combine all comparisons with logical AND
        result_expr = comparisons[0]
        for i in range(1, len(comparisons)):
            result_expr = BinaryOp(op=BinaryOpKind.LOGICAL_AND, left=result_expr, right=comparisons[i])
        return result_expr

    def visit_IfExp(self, node: ast.IfExp) -> Expr:
        """
        Visit a Python conditional expression (ternary operator) 'value_if_true if condition else value_if_false'.
        Maps to C++ `condition ? value_if_true : value_if_false`.
        """
        condition = self.visit(node.test)
        value_if_true = self.visit(node.body)
        value_if_false = self.visit(node.orelse)

        # Represent as a custom ternary expression in C++ AST, or a specific AST type if available
        # For simplicity, we'll model it as a special BinaryOp or require a custom Expr subtype
        # For now, let's represent it as a string literal.
        op_str = f"({self._print_cpp_expr(condition)} ? {self._print_cpp_expr(value_if_true)} : {self._print_cpp_expr(value_if_false)})"
        return Literal(value=op_str, literal_type="raw_expr")


    def visit_BoolOp(self, node: ast.BoolOp) -> Expr:
        """Visit a Python boolean operation (and, or) and convert it to a C++ logical operation."""
        values = [self.visit(val) for val in node.values]
        if isinstance(node.op, ast.And):
            op_kind = BinaryOpKind.LOGICAL_AND
        elif isinstance(node.op, ast.Or):
            op_kind = BinaryOpKind.LOGICAL_OR
        else:
            raise ValueError(f"Unsupported boolean operator: {type(node.op).__name__}")

        # Combine all values with the operator
        result = values[0]
        for i in range(1, len(values)):
            result = BinaryOp(op=op_kind, left=result, right=values[i])
        return result

    def visit_Expr(self, node: ast.Expr) -> ExprStmt:
        """Visit a Python expression statement and convert it to a C++ expression statement."""
        expr = self.visit(node.value)
        return ExprStmt(expr=expr)

    def visit_Pass(self, node: ast.Pass) -> CompoundStmt:
        """Visit a Python pass statement and convert it to an empty C++ compound statement."""
        return CompoundStmt(body=[])

    def _print_cpp_expr(self, expr: Expr) -> str:
        # Helper to generate a string representation for ternary op, should be replaced by a C++ printer
        if isinstance(expr, Identifier): return expr.name
        elif isinstance(expr, Literal):
            if expr.literal_type == "string": return f'"{expr.value}"'
            return expr.value
        elif isinstance(expr, BinaryOp): return f"{self._print_cpp_expr(expr.left)} {expr.op.value} {self._print_cpp_expr(expr.right)}"
        elif isinstance(expr, UnaryOp): return f"{expr.op.value}{self._print_cpp_expr(expr.operand)}"
        elif isinstance(expr, CallExpr):
            args_str = ", ".join([self._print_cpp_expr(arg) for arg in expr.arguments])
            return f"{self._print_cpp_expr(expr.callee)}({args_str})"
        elif isinstance(expr, MemberExpr):
            op = "->" if expr.is_arrow else "."
            return f"{self._print_cpp_expr(expr.object)}{op}{expr.member}"
        elif isinstance(expr, InitializerList):
            # For simplicity, represent list as `{...}` or infer type
            elements_str = ", ".join([self._print_cpp_expr(e) for e in expr.elements])
            type_prefix = f"{str(expr.context_type)}" if expr.context_type else ""
            return f"{type_prefix}{{{elements_str}}}"
        else: return "/* complex expr */"

# Public API function
def python_code_to_cpp_ast(python_code: str) -> TranslationUnit:
    """
    Parses Python code and transforms it into a C++ Abstract Syntax Tree.
    """
    python_ast = ast.parse(python_code)
    transformer = PythonToCppTransformer()
    cpp_ast = transformer.visit(python_ast)
    return cpp_ast
