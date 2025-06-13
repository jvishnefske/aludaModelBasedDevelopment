from tests.test_transformer import *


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

    # Check len() translation
    len_stmt = func_decl.body.body[2]
    assert isinstance(len_stmt, ExprStmt)
    assert isinstance(len_stmt.expr, BinaryOp)  # std::cout << ...
    # Navigate through the << chain to find the size() call
    current = len_stmt.expr
    while isinstance(current, BinaryOp) and current.op == BinaryOpKind.LEFT_SHIFT:
        if isinstance(current.right, MemberExpr):
            assert current.right.member == "size"
            break
        elif isinstance(current.left, BinaryOp):
            current = current.left
        else:
            break
