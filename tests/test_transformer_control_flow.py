from tests.test_transformer import *


def test_if_else_statements():
    python_code = """
def check_temp(temp: float):
    if temp > 25.0:
        print("Too hot")
    elif temp < 18.0:
        print("Too cold")
    else:
        print("Just right")
"""
    cpp_ast = create_transformer_and_visit(python_code)
    func_decl = cpp_ast.declarations[0]
    if_stmt = func_decl.body.body[0]
    assert isinstance(if_stmt, IfStmt)
    assert isinstance(if_stmt.condition, BinaryOp)
    assert isinstance(if_stmt.then_branch, CompoundStmt)
    assert isinstance(if_stmt.else_branch, IfStmt)  # elif is nested if
    nested_if = if_stmt.else_branch
    assert isinstance(nested_if.else_branch, CompoundStmt)  # final else block


def test_for_loop():
    python_code = """
def sum_to_n(n: int) -> int:
    total = 0
    for i in range(n):
        total = total + i
    return total
"""
    cpp_ast = create_transformer_and_visit(python_code)
    func_decl = cpp_ast.declarations[0]

    # First statement is total = 0
    total_decl = func_decl.body.body[0]
    assert isinstance(total_decl, DeclStmt)
    assert total_decl.decl.name == "total"

    # Second statement is the for loop
    for_stmt = func_decl.body.body[1]
    assert isinstance(for_stmt, ForStmt)
    assert isinstance(for_stmt.init, Declaration)
    assert for_stmt.init.name == "i"
    assert isinstance(for_stmt.condition, BinaryOp)
    assert for_stmt.condition.op == BinaryOpKind.LESS_THAN
    assert isinstance(for_stmt.increment, UnaryOp)
    assert for_stmt.increment.op == UnaryOpKind.POST_INCREMENT

    # print_cpp_code(cpp_ast)


def test_while_loop():
    python_code = """
def countdown(n: int):
    while n > 0:
        print(n)
        n = n - 1
"""
    cpp_ast = create_transformer_and_visit(python_code)
    func_decl = cpp_ast.declarations[0]
    while_stmt = func_decl.body.body[0]
    assert isinstance(while_stmt, WhileStmt)
    assert isinstance(while_stmt.condition, BinaryOp)
    assert while_stmt.condition.op == BinaryOpKind.GREATER_THAN
    assert isinstance(while_stmt.body, CompoundStmt)

    # print_cpp_code(cpp_ast)


def test_break_continue():
    python_code = """
def loop_control(n: int):
    for i in range(n):
        if i == 5:
            break
        if i % 2 == 0:
            continue
        print(i)
"""
    cpp_ast = create_transformer_and_visit(python_code)
    func_decl = cpp_ast.declarations[0]
    for_stmt = func_decl.body.body[0]
    assert isinstance(for_stmt.body, CompoundStmt)
    assert isinstance(for_stmt.body.body[0], IfStmt)  # if i == 5: break
    assert isinstance(for_stmt.body.body[0].then_branch.body[0], BreakStmt)
    assert isinstance(for_stmt.body.body[1], IfStmt)  # if i % 2 == 0: continue
    assert isinstance(for_stmt.body.body[1].then_branch.body[0], ContinueStmt)

    # print_cpp_code(cpp_ast)
