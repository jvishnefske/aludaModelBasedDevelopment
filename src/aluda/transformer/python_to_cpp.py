import ast
from typing import List, Optional, Type, Any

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
    BinaryOpKind,
    UnaryOpKind,
)


class PythonToCppTransformer(ast.NodeVisitor):
    """
    Transformer class for converting Python AST to C++ AST.
    """

    def __init__(self):
        self.includes = []
        self.declarations = []

    def visit(self, node):
        """Visit a node and return the corresponding C++ AST node."""
        method_name = f'visit_{node.__class__.__name__}'
        visitor = getattr(self, method_name, self.generic_visit)
        return visitor(node)

    def generic_visit(self, node):
        """Called if no explicit visitor function exists for a node."""
        # For now, return None for unhandled nodes
        return None

    def visit_Module(self, node: ast.Module) -> TranslationUnit:
        """Visit a Python module and convert to C++ TranslationUnit."""
        # Add default includes
        self.includes = [
            IncludeDirective(filename="iostream", is_system_include=True)
        ]
        
        # Process all statements in the module
        for stmt in node.body:
            result = self.visit(stmt)
            if result:
                self.declarations.append(result)
        
        return TranslationUnit(includes=self.includes, declarations=self.declarations)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> FunctionDecl:
        """Visit a Python function definition and convert to C++ function."""
        # Convert parameters
        parameters = []
        for arg in node.args.args:
            param_type = CppType(name="auto")  # Default type for now
            parameters.append(Parameter(name=arg.arg, type=param_type))
        
        # Convert body
        body_stmts = []
        for stmt in node.body:
            cpp_stmt = self.visit(stmt)
            if cpp_stmt:
                body_stmts.append(cpp_stmt)
        
        body = CompoundStmt(body=body_stmts)
        
        # Default return type
        return_type = CppType(name="void")
        
        return FunctionDecl(
            name=node.name,
            return_type=return_type,
            parameters=parameters,
            body=body
        )

    def visit_Return(self, node: ast.Return) -> ReturnStmt:
        """Visit a Python return statement."""
        value = None
        if node.value:
            value = self.visit(node.value)
        return ReturnStmt(value=value)

    def visit_Expr(self, node: ast.Expr) -> ExprStmt:
        """Visit a Python expression statement."""
        expr = self.visit(node.value)
        if expr:
            return ExprStmt(expr=expr)
        return None

    def visit_Name(self, node: ast.Name) -> Identifier:
        """Visit a Python name (identifier)."""
        return Identifier(name=node.id)

    def visit_Constant(self, node: ast.Constant) -> Literal:
        """Visit a Python constant (literal)."""
        value = str(node.value)
        literal_type = type(node.value).__name__
        return Literal(value=value, literal_type=literal_type)

    def visit_Num(self, node: ast.Num) -> Literal:
        """Visit a Python number (for older Python versions)."""
        value = str(node.n)
        literal_type = "int" if isinstance(node.n, int) else "float"
        return Literal(value=value, literal_type=literal_type)

    def visit_Str(self, node: ast.Str) -> Literal:
        """Visit a Python string (for older Python versions)."""
        return Literal(value=f'"{node.s}"', literal_type="string")

    def visit_Call(self, node: ast.Call) -> CallExpr:
        """Visit a Python function call."""
        callee = self.visit(node.func)
        arguments = []
        for arg in node.args:
            cpp_arg = self.visit(arg)
            if cpp_arg:
                arguments.append(cpp_arg)
        
        return CallExpr(callee=callee, arguments=arguments)

    def visit_BinOp(self, node: ast.BinOp) -> BinaryOp:
        """Visit a Python binary operation."""
        # Map Python operators to C++ operators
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
        
        return BinaryOp(op=op, left=left, right=right)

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
        
        return UnaryOp(op=op, operand=operand)

    def visit_If(self, node: ast.If) -> IfStmt:
        """Visit a Python if statement."""
        condition = self.visit(node.test)
        
        # Convert then branch
        then_stmts = []
        for stmt in node.body:
            cpp_stmt = self.visit(stmt)
            if cpp_stmt:
                then_stmts.append(cpp_stmt)
        then_branch = CompoundStmt(body=then_stmts)
        
        # Convert else branch if present
        else_branch = None
        if node.orelse:
            else_stmts = []
            for stmt in node.orelse:
                cpp_stmt = self.visit(stmt)
                if cpp_stmt:
                    else_stmts.append(cpp_stmt)
            else_branch = CompoundStmt(body=else_stmts)
        
        return IfStmt(condition=condition, then_branch=then_branch, else_branch=else_branch)

    def visit_While(self, node: ast.While) -> WhileStmt:
        """Visit a Python while statement."""
        condition = self.visit(node.test)
        
        body_stmts = []
        for stmt in node.body:
            cpp_stmt = self.visit(stmt)
            if cpp_stmt:
                body_stmts.append(cpp_stmt)
        body = CompoundStmt(body=body_stmts)
        
        return WhileStmt(condition=condition, body=body)

    def visit_Break(self, node: ast.Break) -> BreakStmt:
        """Visit a Python break statement."""
        return BreakStmt()

    def visit_Continue(self, node: ast.Continue) -> ContinueStmt:
        """Visit a Python continue statement."""
        return ContinueStmt()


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
