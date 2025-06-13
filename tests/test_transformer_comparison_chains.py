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
    ReturnStmt,
    ExprStmt, # Added missing import
    Declaration, # Added missing import
    UnaryOp, # Added missing import
    UnaryOpKind, # Added missing import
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


def test_comparison_chains():
    python_code = """
def is_between(val: int, lower: int, upper: int) -> bool:
    return lower <= val < upper
"""
    cpp_ast = create_transformer_and_visit(python_code)
    func_decl = cpp_ast.declarations[0]
    return_stmt = func_decl.body.body[0]

    # (lower <= val) && (val < upper)
    top_level_and = return_stmt.value
    assert isinstance(top_level_and, BinaryOp)
    assert top_level_and.op == BinaryOpKind.LOGICAL_AND

    left_comp = top_level_and.left
    right_comp = top_level_and.right

    assert isinstance(left_comp, BinaryOp)
    assert left_comp.op == BinaryOpKind.LESS_EQUAL
    assert left_comp.left.name == "lower"
    assert left_comp.right.name == "val"

    assert isinstance(right_comp, BinaryOp)
    assert right_comp.op == BinaryOpKind.LESS_THAN
    assert right_comp.left.name == "val"
    assert right_comp.right.name == "upper"

