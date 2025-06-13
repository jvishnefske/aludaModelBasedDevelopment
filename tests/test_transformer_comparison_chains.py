from tests.test_transformer import *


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
