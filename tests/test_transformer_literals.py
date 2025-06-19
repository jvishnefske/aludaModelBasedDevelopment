from tests.test_transformer import *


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
        and str(decls[0].type) == "int32_t" # Updated to expected inferred type
        and decls[0].init.value == "10"
    )
    assert (
        isinstance(decls[1], Declaration)
        and decls[1].name == "y"
        and str(decls[1].type) == "float" # Updated to expected inferred type
        and decls[1].init.value == "3.14f"
    )
    assert (
        isinstance(decls[2], Declaration)
        and decls[2].name == "name"
        and str(decls[2].type) == "std::string" # Updated to expected inferred type
        and decls[2].init.value == '"Aluda"'
    )
    assert (
        isinstance(decls[3], Declaration)
        and decls[3].name == "is_active"
        and str(decls[3].type) == "bool" # Updated to expected inferred type
        and decls[3].init.value == "true"
    )
    assert (
        isinstance(decls[4], Declaration)
        and decls[4].name == "nothing"
        and str(decls[4].type) == "decltype(nullptr)" # Updated to expected inferred type
        and decls[4].init.value == "nullptr"
    )

    # my_list = [1, 2, 3]
    list_decl = decls[5]
    assert isinstance(list_decl, Declaration)
    assert list_decl.name == "my_list"
    assert str(list_decl.type) == "std::vector<int32_t>" # Already correct
    assert isinstance(list_decl.init, InitializerList)
    assert len(list_decl.init.elements) == 3

    # my_dict = {"key": 1, "val": 2}
    dict_decl = decls[6]
    assert isinstance(dict_decl, Declaration)
    assert dict_decl.name == "my_dict"
    assert str(dict_decl.type) == "std::map<std::string, int32_t>" # Updated to expected inferred type
    assert isinstance(dict_decl.init, InitializerList)
    assert len(dict_decl.init.elements) == 2  # Should be 2 elements (pairs), not 4
    assert isinstance(dict_decl.init.elements[0], InitializerList)
    assert dict_decl.init.elements[0].elements[0].value == '"key"'
    assert dict_decl.init.elements[0].elements[1].value == "1"

