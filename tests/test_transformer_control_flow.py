import os
import pytest
from src.aluda.transformer.python_to_cpp import python_code_to_cpp_ast
from src.aluda.transformer.cpp_ast_pydantic import (
    TranslationUnit,
    FunctionDecl,
    DeclStmt,
    BinaryOp,
    BinaryOpKind,
    Literal,
    Identifier,
    CallExpr,
    MemberExpr,
    InitializerList,
    CompoundStmt,
    IfStmt,
    ForStmt,
    WhileStmt,
    ReturnStmt,
    BreakStmt,
    ContinueStmt,
    ExprStmt,
    Declaration,
    UnaryOp,
    UnaryOpKind,
)
from src.aluda.codegen.cpp_printer import CppPrinter


def create_transformer_and_visit(python_code: str) -> TranslationUnit:
    """Helper to create a transformer and visit the code."""
    return python_code_to_cpp_ast(python_code)


def print_cpp_code(cpp_ast: TranslationUnit):
    """Helper to print the generated C++ code."""
    printer = CppPrinter()
    print(printer.generate_code(cpp_ast))


# Duplicated tests from test_transformer.py to ensure consistency
def test_function_definition():
    python_code = "def my_func(a: int, b_val: float) -> bool:\n    c = a + b_val\n    return c > 0"
    cpp_ast = create_transformer_and_visit(python_code)

    assert isinstance(cpp_ast, TranslationUnit)
    assert len(cpp_ast.declarations) == 1
    func_decl = cpp_ast.declarations[0]
    assert isinstance(func_decl, FunctionDecl)
    assert func_decl.name == "my_func"
    assert str(func_decl.return_type) == "bool"
    assert len(func_decl.parameters) == 2
    assert (
        func_decl.parameters[0].name == "a"
        and str(func_decl.parameters[0].type) == "int32_t" # Changed from "int"
    )
    assert (
        func_decl.parameters[1].name == "b_val"
        and str(func_decl.parameters[1].type) == "float"
    )

    # Check function body
    assert isinstance(func_decl.body, CompoundStmt)
    assert len(func_decl.body.body) == 2  # c = a + b_val, return c > 0

    # Check assignment statement: c = a + b_val
    assign_stmt = func_decl.body.body[0]
    assert isinstance(assign_stmt, DeclStmt)
    assert assign_stmt.decl.name == "c"
    assert str(assign_stmt.decl.type) == "auto"
    assert isinstance(assign_stmt.decl.init, BinaryOp)
    assert assign_stmt.decl.init.op == BinaryOpKind.ADD
    assert isinstance(assign_stmt.decl.init.left, Identifier)
    assert assign_stmt.decl.init.left.name == "a"
    assert isinstance(assign_stmt.decl.init.right, Identifier)
    assert assign_stmt.decl.init.right.name == "b_val"

    # Check return statement: return c > 0
    return_stmt = func_decl.body.body[1]
    assert isinstance(return_stmt, ReturnStmt)
    assert isinstance(return_stmt.value, BinaryOp)
    assert return_stmt.value.op == BinaryOpKind.GREATER_THAN
    assert isinstance(return_stmt.value.left, Identifier)
    assert return_stmt.value.left.name == "c"
    assert isinstance(return_stmt.value.right, Literal)
    assert return_stmt.value.right.value == "0"


def test_function_tuple_return_and_unpacking():
    python_code = """
def get_coords(x: float, y: float) -> tuple[float, float]:
    return (x, y)

def process_coords():
    a, b = get_coords(10.0, 20.0)
    print(a)
    print(b)
"""
    cpp_ast = create_transformer_and_visit(python_code)

    # Check get_coords function
    get_coords_func = cpp_ast.declarations[0]
    assert isinstance(get_coords_func, FunctionDecl)
    assert get_coords_func.name == "get_coords"
    assert str(get_coords_func.return_type) == "std::tuple<float, float>"
    assert ("tuple", True) in set(
        (inc.filename, inc.is_system_include) for inc in cpp_ast.includes
    )

    # Check process_coords function with tuple unpacking
    process_coords_func = cpp_ast.declarations[1]
    assert isinstance(process_coords_func, FunctionDecl)
    assert process_coords_func.name == "process_coords"

    # a, b = get_coords(10.0, 20.0) should translate to:
    # auto aluda_temp_tuple_result = get_coords(10.0f, 20.0f);
    # auto a = std::get<0>(aluda_temp_tuple_result);
    # auto b = std::get<1>(aluda_temp_tuple_result);

    # Check the temporary tuple variable declaration
    temp_tuple_decl_stmt = process_coords_func.body.body[0]
    assert isinstance(temp_tuple_decl_stmt, DeclStmt)
    assert temp_tuple_decl_stmt.decl.name == "aluda_temp_tuple_result"
    assert str(temp_tuple_decl_stmt.decl.type) == "auto"
    assert isinstance(temp_tuple_decl_stmt.decl.init, CallExpr)
    assert isinstance(temp_tuple_decl_stmt.decl.init.callee, Identifier)
    assert temp_tuple_decl_stmt.decl.init.callee.name == "get_coords"

    # Check the unpacked variable 'a'
    a_decl_stmt = process_coords_func.body.body[1]
    assert isinstance(a_decl_stmt, DeclStmt)
    assert a_decl_stmt.decl.name == "a"
    assert str(a_decl_stmt.decl.type) == "auto"
    assert isinstance(a_decl_stmt.decl.init, CallExpr)
    assert isinstance(a_decl_stmt.decl.init.callee, Identifier)
    assert a_decl_stmt.decl.init.callee.name == "std::get<0>"
    assert len(a_decl_stmt.decl.init.arguments) == 1
    assert isinstance(a_decl_stmt.decl.init.arguments[0], Identifier)
    assert a_decl_stmt.decl.init.arguments[0].name == "aluda_temp_tuple_result"

    # Check the unpacked variable 'b'
    b_decl_stmt = process_coords_func.body.body[2]
    assert isinstance(b_decl_stmt, DeclStmt)
    assert b_decl_stmt.decl.name == "b"
    assert str(b_decl_stmt.decl.type) == "auto"
    assert isinstance(b_decl_stmt.decl.init, CallExpr)
    assert isinstance(b_decl_stmt.decl.init.callee, Identifier)
    assert b_decl_stmt.decl.init.callee.name == "std::get<1>"
    assert len(b_decl_stmt.decl.init.arguments) == 1
    assert isinstance(b_decl_stmt.decl.init.arguments[0], Identifier)
    assert b_decl_stmt.decl.init.arguments[0].name == "aluda_temp_tuple_result"

    # Check print statements
    print_a_stmt = process_coords_func.body.body[3]
    assert isinstance(print_a_stmt, ExprStmt)
    assert isinstance(print_a_stmt.expr, BinaryOp) # std::cout << a << std::endl

    print_b_stmt = process_coords_func.body.body[4]
    assert isinstance(print_b_stmt, ExprStmt)
    assert isinstance(print_b_stmt.expr, BinaryOp) # std::cout << b << std::endl


def test_if_else_statements():
    python_code = """
def check_value(x: int) -> str:
    if x > 10:
        return "High"
    elif x < 5:
        return "Low"
    else:
        return "Medium"
"""
    cpp_ast = create_transformer_and_visit(python_code)
    func_decl = cpp_ast.declarations[0]
    assert isinstance(func_decl, FunctionDecl)
    assert func_decl.name == "check_value"
    assert str(func_decl.return_type) == "std::string"

    # Check top-level if
    if_stmt_1 = func_decl.body.body[0]
    assert isinstance(if_stmt_1, IfStmt)
    assert isinstance(if_stmt_1.condition, BinaryOp)
    assert if_stmt_1.condition.op == BinaryOpKind.GREATER_THAN
    assert isinstance(if_stmt_1.then_branch.body[0], ReturnStmt)
    assert if_stmt_1.then_branch.body[0].value.value == '"High"'

    # Check nested elif (which is an IfStmt in the else branch)
    if_stmt_2 = if_stmt_1.else_branch
    assert isinstance(if_stmt_2, IfStmt)
    assert isinstance(if_stmt_2.condition, BinaryOp)
    assert if_stmt_2.condition.op == BinaryOpKind.LESS_THAN
    assert isinstance(if_stmt_2.then_branch.body[0], ReturnStmt)
    assert if_stmt_2.then_branch.body[0].value.value == '"Low"'

    # Check final else
    assert isinstance(if_stmt_2.else_branch, CompoundStmt)
    assert isinstance(if_stmt_2.else_branch.body[0], ReturnStmt)
    assert if_stmt_2.else_branch.body[0].value.value == '"Medium"'


def test_for_loop():
    python_code = """
def sum_range(n: int) -> int:
    total = 0
    for i in range(n):
        total = total + i
    return total
"""
    cpp_ast = create_transformer_and_visit(python_code)
    func_decl = cpp_ast.declarations[0]
    assert isinstance(func_decl, FunctionDecl)
    assert func_decl.name == "sum_range"
    assert str(func_decl.return_type) == "int32_t"

    # Check total declaration
    total_decl = func_decl.body.body[0]
    assert isinstance(total_decl, DeclStmt)
    assert total_decl.decl.name == "total"
    assert total_decl.decl.init.value == "0"

    # Check for loop
    for_stmt = func_decl.body.body[1]
    assert isinstance(for_stmt, ForStmt)
    assert isinstance(for_stmt.init, Declaration)
    assert for_stmt.init.name == "i"
    assert for_stmt.init.init.value == "0"
    assert isinstance(for_stmt.condition, BinaryOp)
    assert for_stmt.condition.op == BinaryOpKind.LESS_THAN
    assert for_stmt.condition.right.name == "n"
    assert isinstance(for_stmt.increment, UnaryOp)
    assert for_stmt.increment.op == UnaryOpKind.POST_INCREMENT

    # Check loop body
    assert isinstance(for_stmt.body, CompoundStmt)
    assert len(for_stmt.body.body) == 1
    assign_in_loop = for_stmt.body.body[0]
    assert isinstance(assign_in_loop, ExprStmt) # Now expects ExprStmt due to += transformation
    assert isinstance(assign_in_loop.expr, BinaryOp)
    assert assign_in_loop.expr.op == BinaryOpKind.ADD_ASSIGN # total = total + i -> total += i

    # Check return statement
    return_stmt = func_decl.body.body[2]
    assert isinstance(return_stmt, ReturnStmt)
    assert return_stmt.value.name == "total"


def test_while_loop():
    python_code = """
def countdown(n: int):
    while n > 0:
        print(n)
        n = n - 1
"""
    cpp_ast = create_transformer_and_visit(python_code)
    func_decl = cpp_ast.declarations[0]
    assert isinstance(func_decl, FunctionDecl)
    assert func_decl.name == "countdown"
    assert str(func_decl.return_type) == "void"

    # Check while loop
    while_stmt = func_decl.body.body[0]
    assert isinstance(while_stmt, WhileStmt)
    assert isinstance(while_stmt.condition, BinaryOp)
    assert while_stmt.condition.op == BinaryOpKind.GREATER_THAN
    assert while_stmt.condition.left.name == "n"
    assert while_stmt.condition.right.value == "0"

    # Check loop body
    assert isinstance(while_stmt.body, CompoundStmt)
    assert len(while_stmt.body.body) == 2
    print_stmt = while_stmt.body.body[0]
    assert isinstance(print_stmt, ExprStmt)
    assert isinstance(print_stmt.expr, BinaryOp) # std::cout << n << std::endl
    assign_stmt = while_stmt.body.body[1]
    assert isinstance(assign_stmt, ExprStmt) # Now expects ExprStmt due to -= transformation
    assert isinstance(assign_stmt.expr, BinaryOp)
    assert assign_stmt.expr.op == BinaryOpKind.SUBTRACT_ASSIGN


def test_break_continue():
    python_code = """
def process_list(items: list[int]):
    for item in items:
        if item == 0:
            continue
        if item == 99:
            break
        print(item)
"""
    cpp_ast = create_transformer_and_visit(python_code)
    func_decl = cpp_ast.declarations[0]
    assert isinstance(func_decl, FunctionDecl)
    assert func_decl.name == "process_list"
    assert str(func_decl.return_type) == "void"

    # Check for loop structure: for (int i = 0; i < items.size(); ++i) { auto item = items[i]; ... }
    for_stmt = func_decl.body.body[0]
    assert isinstance(for_stmt, ForStmt)

    # Check loop initialization: int i = 0
    assert isinstance(for_stmt.init, Declaration)
    assert for_stmt.init.name == "aluda_idx_item" # Changed to expected generated name
    assert str(for_stmt.init.type) == "int32_t"
    assert for_stmt.init.init.value == "0"

    # Check loop condition: i < items.size()
    assert isinstance(for_stmt.condition, BinaryOp)
    assert for_stmt.condition.op == BinaryOpKind.LESS_THAN
    assert isinstance(for_stmt.condition.left, Identifier)
    assert for_stmt.condition.left.name == "aluda_idx_item" # Changed to expected generated name
    # The right side should be a CallExpr for items.size()
    assert isinstance(for_stmt.condition.right, CallExpr)
    assert isinstance(for_stmt.condition.right.callee, MemberExpr)
    assert for_stmt.condition.right.callee.object.name == "items"
    assert for_stmt.condition.right.callee.member == "size"
    assert not for_stmt.condition.right.callee.is_array_access

    # Check loop increment: ++i
    assert isinstance(for_stmt.increment, UnaryOp)
    assert for_stmt.increment.op == UnaryOpKind.POST_INCREMENT
    assert for_stmt.increment.operand.name == "aluda_idx_item" # Changed to expected generated name

    # Check loop body
    assert isinstance(for_stmt.body, CompoundStmt)
    # The body now contains: item declaration, if-continue, if-break, print
    assert len(for_stmt.body.body) == 4

    # Check 'item' declaration inside loop: auto item = items[aluda_idx_item];
    item_decl_stmt = for_stmt.body.body[0]
    assert isinstance(item_decl_stmt, DeclStmt)
    assert item_decl_stmt.decl.name == "item"
    assert str(item_decl_stmt.decl.type) == "auto"
    assert isinstance(item_decl_stmt.decl.init, MemberExpr)
    assert item_decl_stmt.decl.init.object.name == "items"
    assert item_decl_stmt.decl.init.is_array_access == True
    assert isinstance(item_decl_stmt.decl.init.index, Identifier)
    assert item_decl_stmt.decl.init.index.name == "aluda_idx_item"

    # Check if statements containing break/continue
    if_continue = for_stmt.body.body[1]
    assert isinstance(if_continue, IfStmt)
    assert isinstance(if_continue.then_branch.body[0], ContinueStmt)

    if_break = for_stmt.body.body[2]
    assert isinstance(if_break, IfStmt)
    assert isinstance(if_break.then_branch.body[0], BreakStmt)

    # Check print statement
    print_stmt = for_stmt.body.body[3] # Corrected index
    assert isinstance(print_stmt, ExprStmt)
    assert isinstance(print_stmt.expr, BinaryOp) # std::cout << item << std::endl
