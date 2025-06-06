from __future__ import annotations  # For forward references in type hints

import json
from typing import List, Optional, Literal, Union, Dict, Any
from enum import Enum as PyEnum  # To avoid conflict with schema's 'enum' keyword

from pydantic import BaseModel, Field, validator, root_validator, ValidationError

# --- Enums from AludaActiveObject Schema ---


class AludaActiveObjectKind(str, PyEnum):
    ACTIVE = "active"
    QUEUED = "queued"


class PortDirection(str, PyEnum):
    INPUT = "input"
    OUTPUT = "output"


class PortKind(str, PyEnum):
    ASYNC = "async"
    SYNC = "sync"
    GUARDED = "guarded"


class PortArgumentDirection(str, PyEnum):
    IN = "in"
    OUT = "out"
    INOUT = "inout"


class PortArgumentPassBy(str, PyEnum):
    VALUE = "value"
    REFERENCE = "reference"
    CONST_REFERENCE = "const_reference"
    POINTER = "pointer"
    CONST_POINTER = "const_pointer"


class QueueFullBehavior(str, PyEnum):
    ASSERT = "assert"
    BLOCK = "block"
    DROP = "drop"
    CUSTOM_HOOK = "custom_hook"


class CommandKind(str, PyEnum):
    ASYNC = "async"
    SYNC = "sync"
    GUARDED = "guarded"


class EventSeverity(str, PyEnum):
    FATAL = "FATAL"
    WARNING_HI = "WARNING_HI"
    WARNING_LO = "WARNING_LO"
    COMMAND = "COMMAND"
    ACTIVITY_HI = "ACTIVITY_HI"
    ACTIVITY_LO = "ACTIVITY_LO"
    DIAGNOSTIC = "DIAGNOSTIC"


class TelemetryUpdateKind(str, PyEnum):
    ALWAYS = "always"
    ON_CHANGE = "on_change"


class TelemetryTransmissionPriority(str, PyEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class EventPersistence(str, PyEnum):
    VOLATILE = "volatile"
    NON_VOLATILE = "non_volatile"


# --- Placeholder Pydantic Models for Referenced Schemas ---
# (These would be fully defined based on their respective JSON schemas)


class PydanticAludaDataType(BaseModel):
    name: str
    type_kind: str = Field(..., alias="typeKind")
    # ... other fields based on AludaDataType.json
    description: Optional[str] = None

    class Config:
        allow_population_by_field_name = True
        extra = "forbid"


class PydanticAludaStateMachine(BaseModel):
    name: str
    initial_state: str = Field(..., alias="initialState")
    # ... other fields based on AludaStateMachine.json
    description: Optional[str] = None

    class Config:
        allow_population_by_field_name = True
        extra = "forbid"


# --- Pydantic Models for AludaActiveObject Sub-definitions ---


class PydanticPortArgument(BaseModel):
    name: str = Field(..., pattern=r"^[a-z_][a-z0-9_]*$")
    type: str
    direction: PortArgumentDirection = PortArgumentDirection.IN
    pass_by: PortArgumentPassBy = Field(
        default=PortArgumentPassBy.VALUE, alias="passBy"
    )
    description: Optional[str] = None

    class Config:
        allow_population_by_field_name = True
        extra = "forbid"


class PydanticPort(BaseModel):
    name: str = Field(..., pattern=r"^[a-z_][A-Za-z0-9_]*$")
    direction: PortDirection
    kind: PortKind
    data_type: str = Field(..., alias="dataType")
    arguments: List[PydanticPortArgument] = Field(default_factory=list)
    return_type: Optional[str] = Field(default=None, alias="returnType")
    max_connections: int = Field(default=1, ge=1, alias="maxConnections")
    priority: Optional[int] = None
    queue_full_behavior: Optional[QueueFullBehavior] = Field(
        default=None, alias="queueFullBehavior"
    )
    description: Optional[str] = None

    @root_validator(skip_on_failure=True)
    def check_async_input_fields(cls, values: Dict[str, Any]) -> Dict[str, Any]:
        kind, direction = values.get("kind"), values.get("direction")
        if kind == PortKind.ASYNC and direction == PortDirection.INPUT:
            if values.get("priority") is None:
                raise ValueError(
                    f"Port '{values.get('name')}': priority is required for async input ports"
                )
            if values.get("queue_full_behavior") is None:
                raise ValueError(
                    f"Port '{values.get('name')}': queueFullBehavior is required for async input ports"
                )
        return values

    class Config:
        allow_population_by_field_name = True
        extra = "forbid"


class PydanticCustomMessage(BaseModel):
    name: str = Field(..., pattern=r"^[A-Z_][A-Z0-9_]*$")
    data_type: Optional[str] = Field(default=None, alias="dataType")
    priority: Optional[int] = None
    description: Optional[str] = None

    class Config:
        allow_population_by_field_name = True
        extra = "forbid"


class PydanticCommand(BaseModel):
    name: str = Field(..., pattern=r"^[A-Z_][A-Z0-9_]*$")
    opcode: Optional[int] = None
    kind: CommandKind = CommandKind.ASYNC
    parameters: List[PydanticPortArgument] = Field(default_factory=list)
    priority: Optional[int] = None
    queue_full_behavior: Optional[QueueFullBehavior] = Field(
        default=None, alias="queueFullBehavior"
    )
    description: Optional[str] = None

    class Config:
        allow_population_by_field_name = True
        extra = "forbid"


class PydanticEvent(BaseModel):
    name: str = Field(..., pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    id: Optional[int] = None
    severity: EventSeverity
    parameters: List[PydanticPortArgument] = Field(default_factory=list)
    format_string: str = Field(..., alias="formatString")
    throttle: Optional[int] = Field(default=None, ge=0)
    persistence: EventPersistence = EventPersistence.VOLATILE
    description: Optional[str] = None

    class Config:
        allow_population_by_field_name = True
        extra = "forbid"


class PydanticLimits(BaseModel):
    red: Optional[float] = None
    orange: Optional[float] = None
    yellow: Optional[float] = None

    class Config:
        extra = "forbid"


class PydanticTelemetryChannel(BaseModel):
    name: str = Field(..., pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    id: Optional[int] = None
    type: str
    update: TelemetryUpdateKind = TelemetryUpdateKind.ON_CHANGE
    format_string: Optional[str] = Field(default=None, alias="formatString")
    transmission_priority: TelemetryTransmissionPriority = Field(
        default=TelemetryTransmissionPriority.MEDIUM, alias="transmissionPriority"
    )
    low_limits: Optional[PydanticLimits] = Field(default=None, alias="lowLimits")
    high_limits: Optional[PydanticLimits] = Field(default=None, alias="highLimits")
    description: Optional[str] = None

    class Config:
        allow_population_by_field_name = True
        extra = "forbid"


class PydanticParameter(BaseModel):
    name: str = Field(..., pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    id: Optional[int] = None
    type: str
    default_value: Optional[Any] = Field(
        default=None, alias="defaultValue"
    )  # Pydantic handles various types here
    set_opcode: Optional[int] = Field(default=None, alias="setOpcode")
    save_opcode: Optional[int] = Field(default=None, alias="saveOpcode")
    description: Optional[str] = None

    class Config:
        allow_population_by_field_name = True
        extra = "forbid"


class PydanticInternalInterface(BaseModel):
    name: str = Field(..., pattern=r"^[a-z_][A-Za-z0-9_]*$")
    parameters: List[PydanticPortArgument] = Field(default_factory=list)
    priority: Optional[int] = None
    description: Optional[str] = None

    class Config:
        extra = "forbid"


class PydanticThreadSettings(BaseModel):
    priority: int
    stack_size: int = Field(..., alias="stackSize")
    cpu_affinity: Optional[int] = Field(default=None, alias="cpuAffinity")

    class Config:
        allow_population_by_field_name = True
        extra = "forbid"


class PydanticQueueSettings(BaseModel):
    depth: int = Field(..., ge=1)
    full_behavior: QueueFullBehavior = Field(
        default=QueueFullBehavior.BLOCK, alias="fullBehavior"
    )

    class Config:
        allow_population_by_field_name = True
        extra = "forbid"


class PydanticHandlerSpecification(BaseModel):
    name: Optional[str] = (
        None  # Optional because timeoutHandler doesn't have a 'name' field, it's implicit.
    )
    implementation: str
    description: Optional[str] = None

    class Config:
        extra = "forbid"


class PydanticHandlers(BaseModel):
    port_handlers: List[PydanticHandlerSpecification] = Field(
        default_factory=list, alias="portHandlers"
    )
    command_handlers: List[PydanticHandlerSpecification] = Field(
        default_factory=list, alias="commandHandlers"
    )
    custom_message_handlers: List[PydanticHandlerSpecification] = Field(
        default_factory=list, alias="customMessageHandlers"
    )
    internal_interface_handlers: List[PydanticHandlerSpecification] = Field(
        default_factory=list, alias="internalInterfaceHandlers"
    )
    timeout_handler: Optional[PydanticHandlerSpecification] = Field(
        default=None, alias="timeoutHandler"
    )

    class Config:
        allow_population_by_field_name = True
        extra = "forbid"


# --- Main PydanticAludaActiveObject Model ---


class PydanticAludaActiveObject(BaseModel):
    name: str = Field(..., pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    namespace: Optional[str] = Field(
        default=None, pattern=r"^([A-Za-z_][A-Za-z0-9_]*::)*[A-Za-z_][A-Za-z0-9_]*$"
    )
    description: Optional[str] = None
    kind: AludaActiveObjectKind = AludaActiveObjectKind.ACTIVE
    includes: List[str] = Field(default_factory=list)
    base_class: Optional[str] = Field(default=None, alias="baseClass")

    ports: List[PydanticPort] = Field(default_factory=list)
    custom_messages: List[PydanticCustomMessage] = Field(
        default_factory=list, alias="customMessages"
    )
    commands: List[PydanticCommand] = Field(default_factory=list)
    events: List[PydanticEvent] = Field(default_factory=list)
    telemetry: List[PydanticTelemetryChannel] = Field(default_factory=list)
    parameters: List[PydanticParameter] = Field(default_factory=list)
    state_machines: List[PydanticAludaStateMachine] = Field(
        default_factory=list, alias="stateMachines"
    )
    internal_interfaces: List[PydanticInternalInterface] = Field(
        default_factory=list, alias="internalInterfaces"
    )

    thread_settings: Optional[PydanticThreadSettings] = Field(
        default=None, alias="threadSettings"
    )
    queue_settings: PydanticQueueSettings = Field(..., alias="queueSettings")

    data_types: List[PydanticAludaDataType] = Field(
        default_factory=list, alias="dataTypes"
    )  # Local type definisions
    handlers: Optional[PydanticHandlers] = None

    @root_validator(skip_on_failure=True)
    def check_thread_settings_for_active_kind(
        cls, values: Dict[str, Any]
    ) -> Dict[str, Any]:
        kind = values.get("kind")
        if (
            kind == AludaActiveObjectKind.ACTIVE
            and values.get("thread_settings") is None
        ):
            raise ValueError(
                "threadSettings is required when ActiveObject kind is 'active'"
            )
        return values

    class Config:
        allow_population_by_field_name = True  # Allows using JSON keys like 'baseClass' for Pydantic field 'base_class'
        extra = "forbid"  # To ensure no extra fields are passed from JSON if not defined in Pydantic model


# 2. Function to Load JSON and Create Pydantic Object


def load_active_object_from_json_file(
    json_file_path: str,
) -> Optional[PydanticAludaActiveObject]:
    """
    Loads an Active Object definition from a JSON file, validates it against
    the PydanticAludaActiveObject model, and returns the Pydantic object.
    """
    try:
        with open(json_file_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        # Pydantic automatically validates against the model structure on parsing
        # and uses alias for field names if specified in Config.
        pydantic_ao = PydanticAludaActiveObject.parse_obj(data)
        print(f"Successfully loaded and validated Active Object: {pydantic_ao.name}")
        return pydantic_ao
    except FileNotFoundError:
        print(f"Error: JSON file not found at '{json_file_path}'")
        return None
    except json.JSONDecodeError as e:
        print(f"Error: Invalid JSON in file '{json_file_path}'. Details: {e}")
        return None
    except ValidationError as e:
        # Pydantic's e.json() gives a nicely formatted string of validation errors
        print(
            f"Error: JSON data in '{json_file_path}' does not conform to AludaActiveObject schema:"
        )
        print(e.json(indent=2))
        return None
    except Exception as e:  # Catch any other unexpected errors
        print(f"An unexpected error occurred while processing '{json_file_path}': {e}")
        return None
