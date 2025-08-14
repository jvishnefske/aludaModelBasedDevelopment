# src/aluda/simulation/base_component.py
"""
Base component class for Python simulation of Aluda components.
"""

import abc
import time
import threading
import queue
import logging
from typing import Dict, List, Any, Optional, Callable, Type, Union
from dataclasses import dataclass, field
from enum import Enum, auto
from pydantic import BaseModel

logger = logging.getLogger(__name__)


class ChannelTransportType(Enum):
    """Channel transport types supported in simulation."""
    IN_MEMORY_QUEUE = auto()
    TCP_SOCKET = auto()
    SERIAL_PORT = auto() 
    CBOR_CHANNEL = auto()


class MessagePriority(Enum):
    """Message priority levels for scheduling."""
    LOW = 1
    NORMAL = 2
    HIGH = 3
    CRITICAL = 4


@dataclass
class SimulationMessage:
    """Wrapper for messages in simulation with metadata."""
    payload: BaseModel
    timestamp: float = field(default_factory=time.time)
    priority: MessagePriority = MessagePriority.NORMAL
    sender_id: str = ""
    sequence_id: int = 0
    
    def __lt__(self, other):
        """For priority queue ordering."""
        if self.priority != other.priority:
            return self.priority.value > other.priority.value  # Higher priority first
        return self.timestamp < other.timestamp  # Earlier timestamp first


@dataclass
class ChannelDefinition:
    """Definition of a component channel."""
    name: str
    message_type: Type[BaseModel]
    direction: str  # "input" or "output"
    transport_type: ChannelTransportType = ChannelTransportType.IN_MEMORY_QUEUE
    description: str = ""


@dataclass
class CommandDefinition:
    """Definition of a component command."""
    name: str
    args: Dict[str, Type[Any]]
    description: str = ""


@dataclass
class EventDefinition:
    """Definition of a component event."""
    name: str
    args: Dict[str, Type[Any]]
    severity: str = "INFO"
    format_string: str = ""
    description: str = ""


@dataclass
class TelemetryDefinition:
    """Definition of a component telemetry channel."""
    name: str
    data_type: Type[Any]
    update_frequency: str = "ON_CHANGE"  # "ON_CHANGE" or "PERIODIC"
    description: str = ""


@dataclass
class StateDefinition:
    """Definition of a state machine state."""
    name: str
    entry_action: Optional[str] = None
    exit_action: Optional[str] = None


@dataclass
class TransitionDefinition:
    """Definition of a state machine transition."""
    from_state: str
    to_state: str
    event: str
    condition: Optional[str] = None
    action: Optional[str] = None
    exit_action: Optional[str] = None


@dataclass
class StateMachineDefinition:
    """Definition of a state machine."""
    initial_state: str
    states: List[StateDefinition]
    transitions: List[TransitionDefinition]


class AludaComponentBase(abc.ABC):
    """
    Base class for Python simulation of Aluda components.
    
    This class provides the common interface and functionality that mirrors
    the C++ component interface, allowing for simulation and testing.
    """
    
    def __init__(self, name: str):
        self.name = name
        self._initialized = False
        self._running = False
        self._stop_event = threading.Event()
        
        # Message handling
        self._input_queues: Dict[str, queue.PriorityQueue] = {}
        self._output_connections: Dict[str, List[Callable]] = {}
        self._message_sequence = 0
        
        # Component definitions (to be set by subclasses)
        self.channels: Dict[str, ChannelDefinition] = {}
        self.commands: Dict[str, CommandDefinition] = {}
        self.events: Dict[str, EventDefinition] = {}
        self.telemetry: Dict[str, TelemetryDefinition] = {}
        self.state_machine: Optional[StateMachineDefinition] = None
        
        # State machine context
        self.current_state: str = ""
        self._state_variables: Dict[str, Any] = {}
        
        # Telemetry storage
        self._telemetry_values: Dict[str, Any] = {}
        
        # Event callbacks
        self._event_callbacks: Dict[str, List[Callable]] = {}
        
        # Statistics
        self._messages_processed = 0
        self._commands_received = 0
        self._events_emitted = 0
        
        # Threading
        self._worker_thread: Optional[threading.Thread] = None
        
        self._setup_channels()
        
    def _setup_channels(self):
        """Set up input queues for channels."""
        for channel_name, channel_def in self.channels.items():
            if channel_def.direction == "input":
                self._input_queues[channel_name] = queue.PriorityQueue()
            elif channel_def.direction == "output":
                self._output_connections[channel_name] = []
    
    def init(self):
        """Initialize the component."""
        if self._initialized:
            logger.warning(f"Component {self.name} already initialized")
            return
            
        self._on_init()
        
        # Initialize state machine
        if self.state_machine:
            self.current_state = self.state_machine.initial_state
            self._enter_state(self.current_state)
        
        self._initialized = True
        logger.info(f"Component {self.name} initialized")
    
    @abc.abstractmethod
    def _on_init(self):
        """Override in subclasses for custom initialization."""
        pass
    
    def start(self):
        """Start the component's message processing."""
        if not self._initialized:
            raise RuntimeError(f"Component {self.name} not initialized")
        
        if self._running:
            logger.warning(f"Component {self.name} already running")
            return
        
        self._running = True
        self._stop_event.clear()
        self._worker_thread = threading.Thread(target=self._message_loop, daemon=True)
        self._worker_thread.start()
        logger.info(f"Component {self.name} started")
    
    def stop(self):
        """Stop the component's message processing."""
        if not self._running:
            return
            
        self._running = False
        self._stop_event.set()
        
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=1.0)
        
        logger.info(f"Component {self.name} stopped")
    
    def _message_loop(self):
        """Main message processing loop."""
        while self._running:
            # Process messages from all input channels
            for channel_name, msg_queue in self._input_queues.items():
                try:
                    # Use short timeout to allow regular checking of stop event
                    sim_msg = msg_queue.get(timeout=0.01)
                    self._process_message(channel_name, sim_msg)
                    msg_queue.task_done()
                    self._messages_processed += 1
                except queue.Empty:
                    continue
                except Exception as e:
                    logger.error(f"Error processing message on {channel_name}: {e}")
            
            # Check if we should stop
            if self._stop_event.is_set():
                break
    
    def _process_message(self, channel_name: str, sim_msg: SimulationMessage):
        """Process a message from an input channel."""
        logger.debug(f"{self.name}: Processing message on channel {channel_name}")
        
        # Call the channel handler
        handler_name = f"handle_{channel_name}"
        if hasattr(self, handler_name):
            handler = getattr(self, handler_name)
            handler(sim_msg.payload)
        else:
            logger.warning(f"No handler {handler_name} found for channel {channel_name}")
    
    def send_message(self, channel_name: str, message: BaseModel, priority: MessagePriority = MessagePriority.NORMAL):
        """Send a message on an output channel."""
        if channel_name not in self.channels:
            raise ValueError(f"Unknown channel: {channel_name}")
        
        channel_def = self.channels[channel_name]
        if channel_def.direction != "output":
            raise ValueError(f"Cannot send on input channel: {channel_name}")
        
        # Validate message type
        if not isinstance(message, channel_def.message_type):
            raise TypeError(f"Message type mismatch. Expected {channel_def.message_type}, got {type(message)}")
        
        # Create simulation message
        sim_msg = SimulationMessage(
            payload=message,
            priority=priority,
            sender_id=self.name,
            sequence_id=self._next_sequence_id()
        )
        
        # Send to all connected components
        connections = self._output_connections.get(channel_name, [])
        for connection in connections:
            try:
                connection(sim_msg)
            except Exception as e:
                logger.error(f"Error sending message on {channel_name}: {e}")
        
        logger.debug(f"{self.name}: Sent message on channel {channel_name} to {len(connections)} connections")
    
    def connect_output(self, channel_name: str, target_component: 'AludaComponentBase', target_channel: str):
        """Connect this component's output channel to another component's input channel."""
        if channel_name not in self.channels:
            raise ValueError(f"Unknown output channel: {channel_name}")
        
        if self.channels[channel_name].direction != "output":
            raise ValueError(f"Cannot connect non-output channel: {channel_name}")
        
        if target_channel not in target_component.channels:
            raise ValueError(f"Unknown target input channel: {target_channel}")
        
        if target_component.channels[target_channel].direction != "input":
            raise ValueError(f"Cannot connect to non-input channel: {target_channel}")
        
        # Check message type compatibility
        output_type = self.channels[channel_name].message_type
        input_type = target_component.channels[target_channel].message_type
        if output_type != input_type:
            raise TypeError(f"Message type mismatch: {output_type} -> {input_type}")
        
        # Create connection
        def connection_fn(sim_msg: SimulationMessage):
            target_component._input_queues[target_channel].put(sim_msg)
        
        self._output_connections[channel_name].append(connection_fn)
        logger.info(f"Connected {self.name}.{channel_name} -> {target_component.name}.{target_channel}")
    
    def execute_command(self, command_name: str, **kwargs):
        """Execute a command on this component."""
        if command_name not in self.commands:
            raise ValueError(f"Unknown command: {command_name}")
        
        # Call the command handler
        handler_name = f"command_{command_name}"
        if hasattr(self, handler_name):
            handler = getattr(self, handler_name)
            handler(**kwargs)
            self._commands_received += 1
            logger.debug(f"{self.name}: Executed command {command_name}")
        else:
            logger.warning(f"No handler {handler_name} found for command {command_name}")
    
    def emit_event(self, event_name: str, **kwargs):
        """Emit an event."""
        if event_name not in self.events:
            raise ValueError(f"Unknown event: {event_name}")
        
        event_def = self.events[event_name]
        
        # Log the event
        logger.info(f"{self.name}: Event {event_name} - {event_def.format_string.format(**kwargs) if event_def.format_string else str(kwargs)}")
        
        # Call event callbacks
        callbacks = self._event_callbacks.get(event_name, [])
        for callback in callbacks:
            try:
                callback(self, event_name, **kwargs)
            except Exception as e:
                logger.error(f"Error in event callback for {event_name}: {e}")
        
        self._events_emitted += 1
    
    def subscribe_to_event(self, event_name: str, callback: Callable[['AludaComponentBase', str, Dict[str, Any]], None]):
        """Subscribe to an event."""
        if event_name not in self.events:
            raise ValueError(f"Unknown event: {event_name}")
        
        if event_name not in self._event_callbacks:
            self._event_callbacks[event_name] = []
        
        self._event_callbacks[event_name].append(callback)
    
    def update_telemetry(self, telemetry_name: str, value: Any):
        """Update a telemetry value."""
        if telemetry_name not in self.telemetry:
            raise ValueError(f"Unknown telemetry: {telemetry_name}")
        
        telemetry_def = self.telemetry[telemetry_name]
        
        # Type checking
        expected_type = telemetry_def.data_type
        if not isinstance(value, expected_type):
            logger.warning(f"Telemetry {telemetry_name} type mismatch. Expected {expected_type}, got {type(value)}")
        
        self._telemetry_values[telemetry_name] = value
        logger.debug(f"{self.name}: Updated telemetry {telemetry_name} = {value}")
    
    def get_telemetry(self, telemetry_name: str) -> Any:
        """Get current telemetry value."""
        if telemetry_name not in self.telemetry:
            raise ValueError(f"Unknown telemetry: {telemetry_name}")
        
        return self._telemetry_values.get(telemetry_name)
    
    def get_all_telemetry(self) -> Dict[str, Any]:
        """Get all current telemetry values."""
        return self._telemetry_values.copy()
    
    # State Machine Support
    def dispatch_state_machine_event(self, event_name: str):
        """Dispatch an event to the state machine."""
        if not self.state_machine:
            logger.warning(f"No state machine defined for component {self.name}")
            return
        
        # Find applicable transitions
        current_state = self.current_state
        applicable_transitions = [
            t for t in self.state_machine.transitions
            if t.from_state == current_state and t.event == event_name
        ]
        
        if not applicable_transitions:
            logger.debug(f"No transition for event {event_name} from state {current_state}")
            return
        
        # Check conditions and execute first valid transition
        for transition in applicable_transitions:
            if self._check_transition_condition(transition):
                self._execute_transition(transition)
                break
    
    def _check_transition_condition(self, transition: TransitionDefinition) -> bool:
        """Check if a transition condition is met."""
        if not transition.condition:
            return True
        
        # Call the condition function
        if hasattr(self, transition.condition):
            condition_fn = getattr(self, transition.condition)
            try:
                return bool(condition_fn())
            except Exception as e:
                logger.error(f"Error evaluating condition {transition.condition}: {e}")
                return False
        else:
            logger.warning(f"Condition function {transition.condition} not found")
            return False
    
    def _execute_transition(self, transition: TransitionDefinition):
        """Execute a state machine transition."""
        old_state = self.current_state
        new_state = transition.to_state
        
        # Exit current state
        self._exit_state(old_state)
        
        # Execute transition action
        if transition.action and hasattr(self, transition.action):
            action_fn = getattr(self, transition.action)
            try:
                action_fn()
            except Exception as e:
                logger.error(f"Error executing transition action {transition.action}: {e}")
        
        # Execute transition exit action
        if transition.exit_action and hasattr(self, transition.exit_action):
            exit_action_fn = getattr(self, transition.exit_action)
            try:
                exit_action_fn()
            except Exception as e:
                logger.error(f"Error executing transition exit action {transition.exit_action}: {e}")
        
        # Change state
        self.current_state = new_state
        
        # Enter new state
        self._enter_state(new_state)
        
        logger.info(f"{self.name}: State transition {old_state} -> {new_state} (event: {transition.event})")
    
    def _enter_state(self, state_name: str):
        """Execute state entry actions."""
        state_def = next((s for s in self.state_machine.states if s.name == state_name), None)
        if state_def and state_def.entry_action and hasattr(self, state_def.entry_action):
            entry_action_fn = getattr(self, state_def.entry_action)
            try:
                entry_action_fn()
            except Exception as e:
                logger.error(f"Error executing entry action {state_def.entry_action}: {e}")
    
    def _exit_state(self, state_name: str):
        """Execute state exit actions."""
        state_def = next((s for s in self.state_machine.states if s.name == state_name), None)
        if state_def and state_def.exit_action and hasattr(self, state_def.exit_action):
            exit_action_fn = getattr(self, state_def.exit_action)
            try:
                exit_action_fn()
            except Exception as e:
                logger.error(f"Error executing exit action {state_def.exit_action}: {e}")
    
    def _next_sequence_id(self) -> int:
        """Get next message sequence ID."""
        self._message_sequence += 1
        return self._message_sequence
    
    def get_statistics(self) -> Dict[str, Any]:
        """Get component runtime statistics."""
        return {
            "name": self.name,
            "initialized": self._initialized,
            "running": self._running,
            "current_state": self.current_state,
            "messages_processed": self._messages_processed,
            "commands_received": self._commands_received,
            "events_emitted": self._events_emitted,
            "input_queue_sizes": {name: q.qsize() for name, q in self._input_queues.items()},
            "output_connections": {name: len(conns) for name, conns in self._output_connections.items()},
        }
    
    def __enter__(self):
        """Context manager entry."""
        self.init()
        self.start()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.stop()