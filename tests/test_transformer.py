import ast
from aluda.transformer.python_to_cpp import (
    python_code_to_cpp_ast,
    PythonToCppTransformer,
)
from aluda.transformer.cpp_ast_pydantic import (
    TranslationUnit,
    FunctionDecl,
    CompoundStmt,
    ReturnStmt,
    Literal,
    Identifier,
    BinaryOp,
    BinaryOpKind,
    UnaryOp,
    UnaryOpKind,
    CallExpr,
    MemberExpr,
    Declaration,
    DeclStmt,
    ExprStmt,
    IfStmt,
    ForStmt,
    WhileStmt,
    BreakStmt,
    ContinueStmt,
    InitializerList,
    CppType,
)
from aluda.codegen.cpp_printer import CppPrinter  # For human-readable output


def create_transformer_and_visit(python_code: str) -> TranslationUnit:
    transformer = PythonToCppTransformer()
    return transformer.visit(ast.parse(python_code))


def print_cpp_code(cpp_ast: TranslationUnit):
    printer = CppPrinter()
    print("\n--- Generated C++ Code ---")
    print(printer.generate_code(cpp_ast))
    print("--------------------------")


# Test for handling basic function definition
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
    assert isinstance(func_decl.body, CompoundStmt)
    assert len(func_decl.body.body) == 2  # assignment and return

    # Test assignment
    assign_stmt = func_decl.body.body[0]
    assert isinstance(assign_stmt, DeclStmt)  # DeclStmt contains Declaration
    assert assign_stmt.decl.name == "c"
    assert str(assign_stmt.decl.type) == "auto"  # auto-inferred type
    assert isinstance(assign_stmt.decl.init, BinaryOp)

    # Test return statement
    return_stmt = func_decl.body.body[1]
    assert isinstance(return_stmt, ReturnStmt)
    assert isinstance(return_stmt.value, BinaryOp)
    assert return_stmt.value.op == BinaryOpKind.GREATER_THAN

    # printer = CppPrinter()
    # print(printer.generate_code(cpp_ast))


# Test function with tuple return and tuple unpacking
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


# Test complex boolean operations
def test_complex_boolean_ops():
    python_code = """
def check_conditions(a: bool, b: bool, c: bool) -> bool:
    if (a and b) or (not c):
        return True
    return False
"""
    cpp_ast = create_transformer_and_visit(python_code)
    func_decl = cpp_ast.declarations[0]
    if_stmt = func_decl.body.body[0]
    assert isinstance(if_stmt.condition, BinaryOp)
    assert if_stmt.condition.op == BinaryOpKind.LOGICAL_OR

    left_cond = if_stmt.condition.left
    right_cond = if_stmt.condition.right

    assert isinstance(left_cond, BinaryOp)
    assert left_cond.op == BinaryOpKind.LOGICAL_AND
    assert left_cond.left.name == "a" and left_cond.right.name == "b"

    assert isinstance(right_cond, UnaryOp)
    assert right_cond.op == UnaryOpKind.NOT
    assert right_cond.operand.name == "c"

    # print_cpp_code(cpp_ast)


# Test comparison chains
