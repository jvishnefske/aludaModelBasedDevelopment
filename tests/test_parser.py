import os
import pytest
from aluda.parser import parse_system_model
from aluda.models import (
    Component,
    VectorState,
    RK45Config,
    ThermostatMode,
    ThermostatSensorData,
    ThermostatControlCmd,
    ThermostatValveState,
)

# Directory where your TOML file is located relative to the test file
TEST_TOML_PATH = os.path.join(
    os.path.dirname(__file__), "..", "aluda_system_model.toml"
)


@pytest.fixture(scope="module")
def parsed_components():
    """Fixture to parse the TOML file once for all tests in this module."""
    components = parse_system_model(TEST_TOML_PATH)
    return components


def test_parse_system_model_returns_list_of_components(parsed_components):
    """Verify that the parser returns a list of Component objects."""
    assert isinstance(parsed_components, list)
    assert len(parsed_components) > 0
    assert all(isinstance(c, Component) for c in parsed_components)


def test_rk45_solver_component_details(parsed_components):
    """Verify details of the RK45Solver component."""
    rk45_solver = next((c for c in parsed_components if c.name == "RK45Solver"), None)
    assert rk45_solver is not None
    assert rk45_solver.namespace == "AludaMath"

    assert len(rk45_solver.channels) == 3
    assert any(
        c.name == "config_in"
        and c.message_type == "RK45Config"
        and c.direction == "input"
        for c in rk45_solver.channels
    )
    assert any(
        c.name == "state_time_in"
        and c.message_type == "VectorState"
        and c.direction == "input"
        for c in rk45_solver.channels
    )
    assert any(
        c.name == "integrated_state_time_out"
        and c.message_type == "VectorState"
        and c.direction == "output"
        for c in rk45_solver.channels
    )

    assert len(rk45_solver.telemetry) == 2
    assert "rk45_step_function" in rk45_solver.python_logic
    assert rk45_solver.state_machine is None


def test_thermostat_component_details(parsed_components):
    """Verify details of the Thermostat component."""
    thermostat = next((c for c in parsed_components if c.name == "Thermostat"), None)
    assert thermostat is not None
    assert thermostat.namespace == "HeatingCooling"

    assert len(thermostat.channels) == 2
    assert any(
        c.name == "sensorInput"
        and c.message_type == "ThermostatSensorData"
        and c.direction == "input"
        for c in thermostat.channels
    )
    assert any(
        c.name == "valveOutput"
        and c.message_type == "ThermostatValveState"
        and c.direction == "output"
        for c in thermostat.channels
    )

    assert len(thermostat.commands) == 1
    assert thermostat.commands[0].name == "setMode"
    assert len(thermostat.commands[0].args) == 1
    assert thermostat.commands[0].args[0].name == "cmd"
    assert thermostat.commands[0].args[0].arg_type == "ThermostatControlCmd"

    assert len(thermostat.events) == 3
    assert len(thermostat.telemetry) == 4

    assert thermostat.state_machine is not None
    sm = thermostat.state_machine
    assert sm.initial_state == "Off"
    assert len(sm.states) == 3
    assert len(sm.transitions) > 0  # At least some transitions
    assert "turn_off_all_valves" in thermostat.python_logic
    assert "is_heat_required" in thermostat.python_logic
    assert (
        "handle_thermostat_event_internal" in thermostat.python_logic
    )  # Example of a complex block


def test_state_machine_transition_parsing(parsed_components):
    """Verify specific state machine transitions."""
    thermostat = next((c for c in parsed_components if c.name == "Thermostat"), None)
    sm = thermostat.state_machine

    # Example: Find a transition from 'Off' to 'Heating'
    trans = next(
        (
            t
            for t in sm.transitions
            if t.from_state == "Off"
            and t.to_state == "Heating"
            and t.event == "MODE_CHANGED_TO_HEAT"
        ),
        None,
    )
    assert trans is not None
    assert trans.condition == "is_heat_required"
    assert trans.action == "log_mode_transition"

    # Example: Find a transition with exit_action
    exit_trans = next(
        (
            t
            for t in sm.transitions
            if t.from_state == "Heating" and t.event == "TEMP_JUST_RIGHT"
        ),
        None,
    )
    assert exit_trans is not None
    assert exit_trans.exit_action == "turn_off_heating_valve"
