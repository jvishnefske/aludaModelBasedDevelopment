from pydantic import BaseModel
from typing import List, Literal, Optional
from enum import Enum


# --- Messages for RK45 Solver ---
class VectorState(BaseModel):
    """Represents a general state vector (list of floats)."""

    values: List[float]


class RK45Config(BaseModel):
    """Configuration parameters for the RK45 solver."""

    step_size: float
    tolerance: float = 1e-6  # Default tolerance


# --- Messages for Thermostat State Machine ---
class ThermostatMode(str, Enum):  # Using str for easier mapping to C++ enums/strings
    OFF = "OFF"
    HEAT = "HEAT"
    COOL = "COOL"


class ThermostatSensorData(BaseModel):
    """Sensor readings for the thermostat."""

    temperature_celsius: float
    humidity_percent: float  # Included for completeness, even if not used in SM
    timestamp_ms: int  # To indicate time of reading


class ThermostatControlCmd(BaseModel):
    """Command to set thermostat mode and target temperature."""

    mode: ThermostatMode
    target_temperature_celsius: float  # Required, no default as it's a command


class ThermostatValveState(BaseModel):
    """Current state of heating/cooling valves."""

    heating_valve_open: bool
    cooling_valve_open: bool


# Placeholder for __init__.py within models
class EmptyModel(BaseModel):
    pass
