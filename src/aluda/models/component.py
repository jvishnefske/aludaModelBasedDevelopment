"""this may be depricated, and be replaced with the jsonschema based version."""

from pydantic import BaseModel, Field
from pydantic import ConfigDict
from typing import List, Dict, Optional, Literal


# --- Sub-models for State Machine Definition ---
class State(BaseModel):
    name: str  # The name of the state (e.g., "Heating", "Cooling", "Off")
    entry_action: Optional[str] = (
        None  # Name of a method in python_logic to call on entry
    )
    exit_action: Optional[str] = (
        None  # Name of a method in python_logic to call on exit
    )

    model_config = ConfigDict(validate_by_name=True)


class Transition(BaseModel):
    from_state: str
    to_state: str
    event: str  # Name of the event that triggers this transition (e.g., "TEMP_TOO_LOW", "MODE_CHANGED_TO_HEAT")
    condition: Optional[str] = (
        None  # Name of a method in python_logic (must return bool) to evaluate
    )
    action: Optional[str] = (
        None  # Name of a method in python_logic to call on transition
    )
    exit_action: Optional[str] = None  # Add this line

    model_config = ConfigDict(validate_by_name=True)


class StateMachineDef(BaseModel):
    """Structured definition for a finite state machine."""

    initial_state: str
    states: List[State]
    transitions: List[Transition]

    model_config = ConfigDict(validate_by_name=True)


# --- Core Aluda Component Models ---
class Channel(BaseModel):
    name: str
    message_type: str  # String name of the AludaMessage type (e.g., "SensorData")
    direction: Literal["input", "output"]
    transport_type: Literal["in_memory_queue", "tcp_socket", "serial_port", "cbor_channel"] = ( # ADD "cbor_channel"
        "in_memory_queue"
    )
    description: Optional[str] = None

    model_config = ConfigDict(validate_by_name=True)


class Argument(BaseModel):
    name: str
    arg_type: str  # Python type string (e.g., "float", "int", "str") or name of an AludaMessage type (e.g., "VectorState")
    description: Optional[str] = None

    model_config = ConfigDict(validate_by_name=True)


class Command(BaseModel):
    name: str
    args: List[Argument] = Field(default_factory=list)
    description: Optional[str] = None

    model_config = ConfigDict(validate_by_name=True)


class Event(BaseModel):
    name: str
    severity: Literal["INFO", "WARNING", "ERROR"] = Field(
        "INFO", description="Minimal severity for MVP"
    )
    format_string: str  # A C-style format string for text logging (e.g., "Value: %f")
    args: List[Argument] = Field(
        default_factory=list
    )  # Arguments for the event message
    description: Optional[str] = None

    model_config = ConfigDict(validate_by_name=True)


class TelemetryChannel(BaseModel):
    name: str
    data_type: str  # Python type string (e.g., "float", "int", "str") or name of an AludaMessage type (e.g., "ThermostatValveState")
    update_frequency: Literal["ON_CHANGE", "PERIODIC"] = "ON_CHANGE"
    description: Optional[str] = None

    model_config = ConfigDict(validate_by_name=True)


class Component(BaseModel):
    """Defines an Aluda software component."""

    name: str
    namespace: Optional[str] = None
    channels: List[Channel] = Field(
        default_factory=list, description="Communication channels for the component"
    )
    commands: List[Command] = Field(
        default_factory=list, description="Commands the component responds to"
    )
    events: List[Event] = Field(
        default_factory=list, description="Loggable events emitted by the component"
    )
    telemetry: List[TelemetryChannel] = Field(
        default_factory=list, description="Telemetry channels for monitoring state"
    )
    state_machine: Optional[StateMachineDef] = Field(
        None, description="Optional embedded state machine definition"
    )
    python_logic: Dict[str, str] = Field(
        default_factory=dict,
        description="Python code snippets for component logic (math, actions, conditions, state machine operations).",
    )

    model_config = ConfigDict(validate_by_name=True)
