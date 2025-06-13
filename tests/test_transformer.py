import pytest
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
        and str(func_decl.parameters[0].type) == "int"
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


# Test for literals
def test_literals():
    python_code = """
x = 10
y = 3.14
name = "Aluda"
is_active = True
nothing = None
my_list = [1, 2, 3]
my_dict = {"key": 1, "val": 2}
"""
    cpp_ast = create_transformer_and_visit(python_code)
    # Check includes for string, vector, map
    includes = set((inc.filename, inc.is_system_include) for inc in cpp_ast.includes)
    assert ("iostream", True) in includes  # Default include
    assert ("string", True) in includes
    assert ("vector", True) in includes
    assert ("map", True) in includes

    decls = cpp_ast.declarations
    assert len(decls) == 7  # x, y, name, is_active, nothing, my_list, my_dict
    assert (
        isinstance(decls[0], Declaration)
        and decls[0].name == "x"
        and str(decls[0].type) == "auto"
        and decls[0].init.value == "10"
    )
    assert (
        isinstance(decls[1], Declaration)
        and decls[1].name == "y"
        and str(decls[1].type) == "auto"
        and decls[1].init.value == "3.14"
    )
    assert (
        isinstance(decls[2], Declaration)
        and decls[2].name == "name"
        and str(decls[2].type) == "auto"
        and decls[2].init.value == '"Aluda"'
    )
    assert (
        isinstance(decls[3], Declaration)
        and decls[3].name == "is_active"
        and str(decls[3].type) == "auto"
        and decls[3].init.value == "true"
    )
    assert (
        isinstance(decls[4], Declaration)
        and decls[4].name == "nothing"
        and str(decls[4].type) == "auto"
        and decls[4].init.value == "nullptr"
    )

    # my_list = [1, 2, 3]
    list_decl = decls[5]
    assert isinstance(list_decl, Declaration)
    assert list_decl.name == "my_list"
    assert str(list_decl.type) == "auto"
    assert isinstance(list_decl.init, InitializerList)
    assert len(list_decl.init.elements) == 3

    # my_dict = {"key": 1, "val": 2}
    dict_decl = decls[6]
    assert isinstance(dict_decl, Declaration)
    assert dict_decl.name == "my_dict"
    assert str(dict_decl.type) == "auto"
    assert isinstance(dict_decl.init, InitializerList)
    assert len(dict_decl.init.elements) == 4  # key, value, key, value


# Test for function calls (including print and len)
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


# Test for if/else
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


# Test for for loop (range only)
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


# Test for while loop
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


# Test for break/continue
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

    # a, b = get_coords(10.0, 20.0) should translate to something like `auto a, b = get_coords(...)`
    # or `auto [a, b = get_coords(...)` (C++17 structured bindings)
    # Current implementation will convert `a,b` to "a, b" identifier
    assign_stmt = process_coords_func.body.body[0]
    assert isinstance(assign_stmt, DeclStmt)
    assert assign_stmt.decl.name == "a, b"  # This might be where structured binding or tie needs to be added by codegen
    assert str(assign_stmt.decl.type) == "auto"
    assert isinstance(assign_stmt.decl.init, CallExpr)
    assert assign_stmt.decl.init.callee.name == "get_coords"

    # print_cpp_code(cpp_ast)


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

    # print_cpp_code(cpp_ast)


# Test for AludaMessage type in function parameters/return
def test_aluda_message_type_mapping():
    python_code = """
def process_sensor_data(data: ThermostatSensorData) -> ThermostatValveState:
    if data.temperature_celsius > 30.0:
        return ThermostatValveState(heating_valve_open=False, cooling_valve_open=True)
    return ThermostatValveState(heating_valve_open=False, cooling_valve_open=False)
"""
    cpp_ast = create_transformer_and_visit(python_code)
    func_decl = cpp_ast.declarations[0]
    assert func_decl.name == "process_sensor_data"
    assert str(func_decl.parameters[0].type) == "ThermostatSensorData"
    assert str(func_decl.return_type) == "ThermostatValveState"

    # Check object creation `ThermostatValveState(...)`
    if_stmt = func_decl.body.body[0]
    return_true = if_stmt.then_branch.body[0]
    assert isinstance(return_true.value, CallExpr)
    assert return_true.value.callee.name == "ThermostatValveState"  # Constructor call
    assert (
        len(return_true.value.arguments) == 2
    )  # Arguments should be passed in C++ constructor

    # print_cpp_code(cpp_ast)
