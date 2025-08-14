# src/aluda/simulation/simulator.py
"""
Simulation coordinator for orchestrating multiple Aluda components.
"""

import time
import logging
import threading
from typing import Dict, List, Any, Optional, Callable
from dataclasses import dataclass, field
from enum import Enum, auto

from .base_component import AludaComponentBase

logger = logging.getLogger(__name__)


class SimulationMode(Enum):
    """Simulation execution modes."""
    REAL_TIME = auto()      # Execute in real-time
    FAST_TIME = auto()      # Execute as fast as possible
    STEPPED = auto()        # Manual step execution


@dataclass
class SimulationConfig:
    """Configuration for simulation execution."""
    mode: SimulationMode = SimulationMode.REAL_TIME
    time_scale: float = 1.0     # Time scaling factor (only for REAL_TIME)
    step_size: float = 0.1      # Step size in seconds (for STEPPED mode)
    max_duration: Optional[float] = None    # Max simulation duration
    log_level: str = "INFO"
    enable_statistics: bool = True
    statistics_interval: float = 1.0       # Statistics reporting interval


class AludaSimulator:
    """
    Coordinator for running Aluda component simulations.
    
    This class manages multiple components, their connections, and provides
    simulation control capabilities including time management, statistics
    collection, and event coordination.
    """
    
    def __init__(self, config: SimulationConfig = None):
        self.config = config or SimulationConfig()
        
        # Components
        self._components: Dict[str, AludaComponentBase] = {}
        
        # Simulation state
        self._running = False
        self._paused = False
        self._current_time = 0.0
        self._start_wall_time = 0.0
        
        # Threading
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._stats_thread: Optional[threading.Thread] = None
        
        # Statistics
        self._stats_enabled = self.config.enable_statistics
        self._last_stats_time = 0.0
        self._simulation_stats = {
            "start_time": 0.0,
            "current_time": 0.0,
            "wall_time_elapsed": 0.0,
            "time_scale_achieved": 1.0,
            "components_running": 0,
            "total_messages": 0,
            "total_commands": 0,
            "total_events": 0,
        }
        
        # Callbacks
        self._step_callbacks: List[Callable[['AludaSimulator'], None]] = []
        self._stats_callbacks: List[Callable[['AludaSimulator', Dict[str, Any]], None]] = []
        
        # Configure logging
        logging.basicConfig(level=getattr(logging, self.config.log_level))
    
    def add_component(self, component: AludaComponentBase):
        """Add a component to the simulation."""
        if component.name in self._components:
            raise ValueError(f"Component {component.name} already exists")
        
        self._components[component.name] = component
        logger.info(f"Added component {component.name} to simulation")
    
    def remove_component(self, component_name: str):
        """Remove a component from the simulation."""
        if component_name not in self._components:
            raise ValueError(f"Component {component_name} not found")
        
        component = self._components[component_name]
        if component._running:
            component.stop()
        
        del self._components[component_name]
        logger.info(f"Removed component {component_name} from simulation")
    
    def get_component(self, component_name: str) -> AludaComponentBase:
        """Get a component by name."""
        if component_name not in self._components:
            raise ValueError(f"Component {component_name} not found")
        return self._components[component_name]
    
    def connect_components(self, 
                         source_component: str, source_channel: str,
                         target_component: str, target_channel: str):
        """Connect two components via their channels."""
        source = self.get_component(source_component)
        target = self.get_component(target_component)
        
        source.connect_output(source_channel, target, target_channel)
        logger.info(f"Connected {source_component}.{source_channel} -> {target_component}.{target_channel}")
    
    def initialize_all(self):
        """Initialize all components."""
        logger.info("Initializing all components...")
        
        for component in self._components.values():
            if not component._initialized:
                component.init()
        
        logger.info(f"Initialized {len(self._components)} components")
    
    def start(self):
        """Start the simulation."""
        if self._running:
            logger.warning("Simulation already running")
            return
        
        logger.info("Starting simulation...")
        
        # Initialize components if not already done
        self.initialize_all()
        
        # Reset simulation state
        self._running = True
        self._paused = False
        self._current_time = 0.0
        self._start_wall_time = time.time()
        self._stop_event.clear()
        self._pause_event.clear()
        
        # Update stats
        self._simulation_stats["start_time"] = self._start_wall_time
        
        # Start all components
        for component in self._components.values():
            component.start()
        
        # Start statistics thread if enabled
        if self._stats_enabled:
            self._stats_thread = threading.Thread(target=self._statistics_loop, daemon=True)
            self._stats_thread.start()
        
        # Execute simulation based on mode
        if self.config.mode == SimulationMode.REAL_TIME:
            self._run_real_time()
        elif self.config.mode == SimulationMode.FAST_TIME:
            self._run_fast_time()
        elif self.config.mode == SimulationMode.STEPPED:
            logger.info("Simulation ready for stepped execution. Call step() to advance.")
        
        logger.info("Simulation started")
    
    def stop(self):
        """Stop the simulation."""
        if not self._running:
            return
        
        logger.info("Stopping simulation...")
        
        self._running = False
        self._stop_event.set()
        
        # Stop all components
        for component in self._components.values():
            component.stop()
        
        # Wait for statistics thread
        if self._stats_thread and self._stats_thread.is_alive():
            self._stats_thread.join(timeout=1.0)
        
        logger.info("Simulation stopped")
    
    def pause(self):
        """Pause the simulation."""
        if not self._running or self._paused:
            return
        
        self._paused = True
        self._pause_event.set()
        logger.info("Simulation paused")
    
    def resume(self):
        """Resume the simulation."""
        if not self._running or not self._paused:
            return
        
        self._paused = False
        self._pause_event.clear()
        logger.info("Simulation resumed")
    
    def step(self) -> bool:
        """
        Execute one simulation step (for STEPPED mode).
        
        Returns:
            True if simulation should continue, False if it should stop.
        """
        if not self._running:
            raise RuntimeError("Simulation not running")
        
        if self.config.mode != SimulationMode.STEPPED:
            raise RuntimeError("Step() only available in STEPPED mode")
        
        # Check if we should stop
        if self.config.max_duration and self._current_time >= self.config.max_duration:
            self.stop()
            return False
        
        # Advance simulation time
        self._current_time += self.config.step_size
        
        # Call step callbacks
        for callback in self._step_callbacks:
            try:
                callback(self)
            except Exception as e:
                logger.error(f"Error in step callback: {e}")
        
        # Update statistics
        self._update_statistics()
        
        return True
    
    def _run_real_time(self):
        """Run simulation in real-time mode."""
        logger.info(f"Running in real-time mode with time scale {self.config.time_scale}")
        
        target_step_time = 0.01  # 10ms steps
        
        while self._running:
            step_start_time = time.time()
            
            # Check for pause
            if self._paused:
                self._pause_event.wait()
                step_start_time = time.time()  # Reset after pause
            
            # Check for stop
            if self._stop_event.is_set():
                break
            
            # Check max duration
            if self.config.max_duration and self._current_time >= self.config.max_duration:
                break
            
            # Advance simulation time
            self._current_time += target_step_time * self.config.time_scale
            
            # Call step callbacks
            for callback in self._step_callbacks:
                try:
                    callback(self)
                except Exception as e:
                    logger.error(f"Error in step callback: {e}")
            
            # Sleep to maintain real-time execution
            elapsed = time.time() - step_start_time
            sleep_time = target_step_time - elapsed
            if sleep_time > 0:
                time.sleep(sleep_time)
        
        self.stop()
    
    def _run_fast_time(self):
        """Run simulation in fast-time mode."""
        logger.info("Running in fast-time mode")
        
        while self._running:
            # Check for pause
            if self._paused:
                self._pause_event.wait()
            
            # Check for stop
            if self._stop_event.is_set():
                break
            
            # Check max duration
            if self.config.max_duration and self._current_time >= self.config.max_duration:
                break
            
            # Advance simulation time
            self._current_time += 0.001  # 1ms steps
            
            # Call step callbacks
            for callback in self._step_callbacks:
                try:
                    callback(self)
                except Exception as e:
                    logger.error(f"Error in step callback: {e}")
            
            # Small yield to prevent CPU spinning
            time.sleep(0.0001)
        
        self.stop()
    
    def _statistics_loop(self):
        """Statistics collection loop."""
        while self._running:
            time.sleep(self.config.statistics_interval)
            
            if not self._running:
                break
            
            self._update_statistics()
            
            # Call statistics callbacks
            for callback in self._stats_callbacks:
                try:
                    callback(self, self._simulation_stats.copy())
                except Exception as e:
                    logger.error(f"Error in statistics callback: {e}")
    
    def _update_statistics(self):
        """Update simulation statistics."""
        current_wall_time = time.time()
        wall_time_elapsed = current_wall_time - self._start_wall_time
        
        self._simulation_stats.update({
            "current_time": self._current_time,
            "wall_time_elapsed": wall_time_elapsed,
            "time_scale_achieved": self._current_time / wall_time_elapsed if wall_time_elapsed > 0 else 0.0,
            "components_running": sum(1 for c in self._components.values() if c._running),
            "total_messages": sum(c._messages_processed for c in self._components.values()),
            "total_commands": sum(c._commands_received for c in self._components.values()),
            "total_events": sum(c._events_emitted for c in self._components.values()),
        })
    
    def get_statistics(self) -> Dict[str, Any]:
        """Get current simulation statistics."""
        self._update_statistics()
        
        stats = self._simulation_stats.copy()
        stats["components"] = {
            name: component.get_statistics() 
            for name, component in self._components.items()
        }
        
        return stats
    
    def add_step_callback(self, callback: Callable[['AludaSimulator'], None]):
        """Add a callback to be called on each simulation step."""
        self._step_callbacks.append(callback)
    
    def add_statistics_callback(self, callback: Callable[['AludaSimulator', Dict[str, Any]], None]):
        """Add a callback to be called when statistics are updated."""
        self._stats_callbacks.append(callback)
    
    def execute_command(self, component_name: str, command_name: str, **kwargs):
        """Execute a command on a component."""
        component = self.get_component(component_name)
        component.execute_command(command_name, **kwargs)
    
    def get_telemetry(self, component_name: str, telemetry_name: str = None) -> Any:
        """Get telemetry from a component."""
        component = self.get_component(component_name)
        
        if telemetry_name:
            return component.get_telemetry(telemetry_name)
        else:
            return component.get_all_telemetry()
    
    def is_running(self) -> bool:
        """Check if simulation is running."""
        return self._running
    
    def is_paused(self) -> bool:
        """Check if simulation is paused."""
        return self._paused
    
    def get_current_time(self) -> float:
        """Get current simulation time."""
        return self._current_time
    
    def __enter__(self):
        """Context manager entry."""
        self.start()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.stop()