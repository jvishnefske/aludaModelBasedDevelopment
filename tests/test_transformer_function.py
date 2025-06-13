from tests.test_transformer import *
from src.aluda.transformer.cpp_ast_pydantic import CallExpr, MemberExpr


def test_function_calls():
    python_code = """
def greet(name: str):
    print("Hello, " + name + "!")
    items = [1, 2, 3]
    print(len(items))
"""
    cpp_ast = create_transformer_and_visit(python_code)
    func_decl = cpp_ast.declarations[0]
    assert func_decl.name == "greet"

    # Check print statement
    print_stmt = func_decl.body.body[0]
    assert isinstance(print_stmt, ExprStmt)
    assert isinstance(print_stmt.expr, BinaryOp)  # std::cout << .. << std::endl;
    assert print_stmt.expr.op == BinaryOpKind.LEFT_SHIFT
    assert print_stmt.expr.right.name == "std::endl"

    # Check items declaration
    items_decl = func_decl.body.body[1]
    assert isinstance(items_decl, DeclStmt)
    assert items_decl.decl.name == "items"
    assert str(items_decl.decl.type) == "std::vector<int32_t>" # Added type assertion for list

    # Check len() translation within print statement
    len_stmt = func_decl.body.body[2]
    assert isinstance(len_stmt, ExprStmt)
    assert isinstance(len_stmt.expr, BinaryOp)  # std::cout << ...
    
    # Navigate through the << chain to find the CallExpr for len(items)
    current_expr = len_stmt.expr
    found_size_call = False
    
    # Helper function to recursively find the CallExpr for len(items)
    def find_call_expr_for_len(expr):
        if isinstance(expr, CallExpr):
            if isinstance(expr.callee, MemberExpr) and expr.callee.member == "size":
                if isinstance(expr.callee.object, Identifier) and expr.callee.object.name == "items":
                    return True
        elif isinstance(expr, BinaryOp):
            # Recursively check left and right operands
            if find_call_expr_for_len(expr.left):
                return True
            if find_call_expr_for_len(expr.right):
                return True
        return False

    found_size_call = find_call_expr_for_len(current_expr)
    
    assert found_size_call, "Did not find 'items.size()' call in the print statement."
