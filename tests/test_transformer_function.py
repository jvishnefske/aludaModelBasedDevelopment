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
    assert str(items_decl.decl.type) == "std::vector<int32_t>" # Added type assertion for list

    # Check len() translation
    len_stmt = func_decl.body.body[2]
    assert isinstance(len_stmt, ExprStmt)
    assert isinstance(len_stmt.expr, BinaryOp)  # std::cout << ...
    # Navigate through the << chain to find the size() call
    current = len_stmt.expr
    found_size_call = False
    while isinstance(current, BinaryOp) and current.op == BinaryOpKind.LEFT_SHIFT:
        # Check if the left side is a MemberExpr ending in .size
        if isinstance(current.left, MemberExpr) and current.left.member == "size":
            assert current.left.object.name == "items"
            found_size_call = True
            break
        # Check if the right side is a MemberExpr ending in .size (less common for `cout << obj.size()`)
        if isinstance(current.right, MemberExpr) and current.right.member == "size":
            assert current.right.object.name == "items"
            found_size_call = True
            break
        # Move to the left operand to continue searching the chain
        current = current.left
    assert found_size_call, "Did not find 'items.size' in the print statement."

