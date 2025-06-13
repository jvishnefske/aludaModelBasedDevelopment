from tests.test_transformer import *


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
    assert str(func_decl.parameters[0].type) == "AludaMessages::ThermostatSensorData" # Updated expected type
    assert str(func_decl.return_type) == "AludaMessages::ThermostatValveState" # Updated expected type

    # Check object creation `ThermostatValveState(...)`
    if_stmt = func_decl.body.body[0]
    return_true = if_stmt.then_branch.body[0]
    assert isinstance(return_true.value, CallExpr)
    assert return_true.value.callee.name == "AludaMessages::ThermostatValveState"  # Constructor call, updated expected name
    assert (
        len(return_true.value.arguments) == 2
    )  # Arguments should be passed in C++ constructor

    # print_cpp_code(cpp_ast)
