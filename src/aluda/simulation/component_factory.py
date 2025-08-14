# src/aluda/simulation/component_factory.py
"""
Factory for creating Python simulation components from Aluda component definitions.
"""

import logging
import inspect
from typing import Dict, Any, Type, Optional, List
from pydantic import BaseModel
from enum import Enum

from ..models.component import Component
from .base_component import (
    AludaComponentBase, ChannelDefinition, CommandDefinition, 
    EventDefinition, TelemetryDefinition, StateMachineDefinition,
    StateDefinition, TransitionDefinition, ChannelTransportType
)

logger = logging.getLogger(__name__)


class ComponentFactory:
    """
    Factory for creating Python simulation components from Aluda component model definitions.
    
    This factory dynamically creates component classes that inherit from AludaComponentBase
    and implement the behavior specified in the component model.
    """
    
    def __init__(self, message_types: Dict[str, Type[BaseModel]] = None):
        """
        Initialize the component factory.
        
        Args:
            message_types: Dictionary mapping message type names to Pydantic models
        """
        self.message_types = message_types or {}
        self._created_classes: Dict[str, Type[AludaComponentBase]] = {}
    
    def register_message_type(self, name: str, message_type: Type[BaseModel]):
        """Register a message type for use in components."""
        self.message_types[name] = message_type
    
    def create_component_class(self, component_def: Component) -> Type[AludaComponentBase]:
        """
        Create a Python component class from a component definition.
        
        Args:
            component_def: Component definition from the Aluda model
            
        Returns:
            Dynamically created component class
        """
        class_name = f"Simulated{component_def.name}"
        
        if class_name in self._created_classes:
            return self._created_classes[class_name]
        
        # Convert component definition to simulation definitions
        channels = self._convert_channels(component_def.channels)
        commands = self._convert_commands(component_def.commands)
        events = self._convert_events(component_def.events)
        telemetry = self._convert_telemetry(component_def.telemetry)
        state_machine = self._convert_state_machine(component_def.state_machine) if component_def.state_machine else None
        
        # Create the component class
        class_dict = {
            'channels': channels,
            'commands': commands,
            'events': events,
            'telemetry': telemetry,
            'state_machine': state_machine,
            '_component_def': component_def,
        }
        
        # Add initialization method
        class_dict['_on_init'] = self._create_init_method(component_def)
        
        # Add channel handlers
        for channel in component_def.channels:
            if channel.direction == "input":
                handler_method = self._create_channel_handler(channel)
                class_dict[f'handle_{channel.name}'] = handler_method
        
        # Add command handlers
        for command in component_def.commands:
            command_method = self._create_command_handler(command)
            class_dict[f'command_{command.name}'] = command_method
        
        # Add python_logic methods if defined
        if component_def.python_logic:
            for method_name, method_code in component_def.python_logic.items():
                python_method = self._create_python_logic_method(method_name, method_code)
                class_dict[method_name] = python_method
        
        # Add state machine action methods if state machine is defined
        if state_machine:
            state_methods = self._create_state_machine_methods(component_def)
            class_dict.update(state_methods)
        
        # Create the class
        component_class = type(class_name, (AludaComponentBase,), class_dict)
        
        self._created_classes[class_name] = component_class
        logger.info(f"Created simulation component class {class_name}")
        
        return component_class
    
    def create_component_instance(self, component_def: Component, instance_name: str = None) -> AludaComponentBase:
        """
        Create a component instance from a component definition.
        
        Args:
            component_def: Component definition from the Aluda model
            instance_name: Optional custom instance name (defaults to component name)
            
        Returns:
            Component instance ready for simulation
        """
        component_class = self.create_component_class(component_def)
        instance_name = instance_name or component_def.name
        
        return component_class(instance_name)
    
    def _convert_channels(self, channels: List[Any]) -> Dict[str, ChannelDefinition]:
        """Convert channel definitions from component model to simulation format."""
        result = {}
        
        for channel in channels:
            # Map transport type
            transport_map = {
                "in_memory_queue": ChannelTransportType.IN_MEMORY_QUEUE,
                "tcp_socket": ChannelTransportType.TCP_SOCKET,
                "serial_port": ChannelTransportType.SERIAL_PORT,
                "cbor_channel": ChannelTransportType.CBOR_CHANNEL,
            }
            
            transport_type = transport_map.get(
                getattr(channel, 'transport_type', 'in_memory_queue'), 
                ChannelTransportType.IN_MEMORY_QUEUE
            )
            
            # Get message type
            message_type = self._get_message_type(channel.message_type)
            
            result[channel.name] = ChannelDefinition(
                name=channel.name,
                message_type=message_type,
                direction=channel.direction,
                transport_type=transport_type,
                description=getattr(channel, 'description', '')
            )
        
        return result
    
    def _convert_commands(self, commands: List[Any]) -> Dict[str, CommandDefinition]:
        """Convert command definitions from component model to simulation format."""
        result = {}
        
        for command in commands:
            # Convert arguments
            args = {}
            for arg in getattr(command, 'args', []):
                arg_type = self._get_message_type(arg.arg_type)
                args[arg.name] = arg_type
            
            result[command.name] = CommandDefinition(
                name=command.name,
                args=args,
                description=getattr(command, 'description', '')
            )
        
        return result
    
    def _convert_events(self, events: List[Any]) -> Dict[str, EventDefinition]:
        """Convert event definitions from component model to simulation format."""
        result = {}
        
        for event in events:
            # Convert arguments
            args = {}
            for arg in getattr(event, 'args', []):
                arg_type = self._get_message_type(arg.arg_type)
                args[arg.name] = arg_type
            
            result[event.name] = EventDefinition(
                name=event.name,
                args=args,
                severity=getattr(event, 'severity', 'INFO'),
                format_string=getattr(event, 'format_string', ''),
                description=getattr(event, 'description', '')
            )
        
        return result
    
    def _convert_telemetry(self, telemetry: List[Any]) -> Dict[str, TelemetryDefinition]:
        """Convert telemetry definitions from component model to simulation format."""
        result = {}
        
        for telem in telemetry:
            data_type = self._get_python_type(getattr(telem, 'data_type', 'str'))
            
            result[telem.name] = TelemetryDefinition(
                name=telem.name,
                data_type=data_type,
                update_frequency=getattr(telem, 'update_frequency', 'ON_CHANGE'),
                description=getattr(telem, 'description', '')
            )
        
        return result
    
    def _convert_state_machine(self, state_machine_def: Any) -> StateMachineDefinition:
        """Convert state machine definition from component model to simulation format."""
        if not state_machine_def:
            return None
        
        # Convert states
        states = []
        for state in state_machine_def.states:
            states.append(StateDefinition(
                name=state.name,
                entry_action=getattr(state, 'entry_action', None),
                exit_action=getattr(state, 'exit_action', None)
            ))
        
        # Convert transitions
        transitions = []
        for transition in state_machine_def.transitions:
            transitions.append(TransitionDefinition(
                from_state=transition.from_state,
                to_state=transition.to_state,
                event=transition.event,
                condition=getattr(transition, 'condition', None),
                action=getattr(transition, 'action', None),
                exit_action=getattr(transition, 'exit_action', None)
            ))
        
        return StateMachineDefinition(
            initial_state=state_machine_def.initial_state,
            states=states,
            transitions=transitions
        )
    
    def _get_message_type(self, type_name: str) -> Type:
        """Get a message type by name."""
        if type_name in self.message_types:
            return self.message_types[type_name]
        
        # Try to get built-in types
        return self._get_python_type(type_name)
    
    def _get_python_type(self, type_name: str) -> Type:
        """Get a Python type by name."""
        type_map = {
            'str': str,
            'string': str,
            'std::string': str,
            'int': int,
            'int32_t': int,
            'float': float,
            'double': float,
            'bool': bool,
            'list': list,
            'dict': dict,
        }
        
        return type_map.get(type_name, str)  # Default to string
    
    def _create_init_method(self, component_def: Component):
        """Create the initialization method for a component."""
        def _on_init(self):
            logger.info(f"Initializing simulation component {self.name}")
            
            # Initialize telemetry values
            for telem_name, telem_def in self.telemetry.items():
                initial_value = self._get_default_value(telem_def.data_type)
                self.update_telemetry(telem_name, initial_value)
            
            # Component-specific initialization
            if hasattr(self, '_custom_init'):
                self._custom_init()
        
        return _on_init
    
    def _create_channel_handler(self, channel: Any):
        """Create a channel handler method."""
        def handle_channel(self, message):
            logger.debug(f"{self.name}: Received message on channel {channel.name}")
            
            # Component-specific channel handling
            custom_handler_name = f'_handle_{channel.name}_custom'
            if hasattr(self, custom_handler_name):
                getattr(self, custom_handler_name)(message)
            else:
                logger.debug(f"{self.name}: No custom handler for channel {channel.name}")
        
        return handle_channel
    
    def _create_command_handler(self, command: Any):
        """Create a command handler method."""
        def handle_command(self, **kwargs):
            logger.info(f"{self.name}: Executing command {command.name} with args {kwargs}")
            
            # Component-specific command handling
            custom_handler_name = f'_command_{command.name}_custom'
            if hasattr(self, custom_handler_name):
                getattr(self, custom_handler_name)(**kwargs)
            else:
                logger.debug(f"{self.name}: No custom handler for command {command.name}")
        
        return handle_command
    
    def _create_python_logic_method(self, method_name: str, method_code: str):
        """Create a method from Python logic code."""
        def python_logic_method(self, *args, **kwargs):
            # This is a placeholder - in a real implementation, you would
            # need to execute the Python code or transpile it
            logger.debug(f"{self.name}: Executing python_logic method {method_name}")
            
            # For now, return a default value based on method name
            if method_name.startswith('is_'):
                return True  # Boolean methods default to True
            elif method_name.startswith('get_'):
                return 0.0   # Getter methods default to 0
            else:
                return None  # Other methods return None
        
        return python_logic_method
    
    def _create_state_machine_methods(self, component_def: Component) -> Dict[str, Any]:
        """Create state machine action methods."""
        methods = {}
        
        if not component_def.state_machine:
            return methods
        
        # Collect all unique action names
        action_names = set()
        
        for state in component_def.state_machine.states:
            if state.entry_action:
                action_names.add(state.entry_action)
            if state.exit_action:
                action_names.add(state.exit_action)
        
        for transition in component_def.state_machine.transitions:
            if transition.condition:
                action_names.add(transition.condition)
            if transition.action:
                action_names.add(transition.action)
            if transition.exit_action:
                action_names.add(transition.exit_action)
        
        # Create placeholder methods for actions not in python_logic
        for action_name in action_names:
            if action_name not in (component_def.python_logic or {}):
                def action_method(self, action_name=action_name):
                    logger.debug(f"{self.name}: Executing state machine action {action_name}")
                    
                    # Default behavior based on action name
                    if action_name.startswith('is_'):
                        return True  # Conditions default to True
                    elif 'turn_on' in action_name:
                        logger.info(f"{self.name}: Turning on something via {action_name}")
                    elif 'turn_off' in action_name:
                        logger.info(f"{self.name}: Turning off something via {action_name}")
                    elif 'log_' in action_name:
                        logger.info(f"{self.name}: Logging via {action_name}")
                
                methods[action_name] = action_method
        
        return methods
    
    def _get_default_value(self, data_type: Type) -> Any:
        """Get a default value for a given type."""
        if data_type == str:
            return ""
        elif data_type == int:
            return 0
        elif data_type == float:
            return 0.0
        elif data_type == bool:
            return False
        elif data_type == list:
            return []
        elif data_type == dict:
            return {}
        else:
            # For custom types, try to create a default instance
            try:
                if inspect.isclass(data_type) and issubclass(data_type, BaseModel):
                    return data_type()
                else:
                    return None
            except:
                return None