from .component import Component

# Import all user-defined message models explicitly for generator access
from .user_messages import (
    VectorState,
    RK45Config,
    ThermostatMode,
    ThermostatSensorData,
    ThermostatControlCmd,
    ThermostatValveState,
)
from .component_model import *

# List all user message classes for automatic processing by MessageGenerator
ALUDA_MESSAGE_MODELS = [
    VectorState,
    RK45Config,
    ThermostatMode,  # Include Enum for generation
    ThermostatSensorData,
    ThermostatControlCmd,
    ThermostatValveState,
]
