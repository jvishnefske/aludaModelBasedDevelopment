#!/usr/bin/env python3
# src/aluda/simulation/examples/thermostat_simulation.py
"""
Example simulation of a thermostat system using the Aluda simulation framework.
"""

import logging
import time
from typing import Optional

from pydantic import BaseModel

from ..base_component import (
    AludaComponentBase, ChannelDefinition, CommandDefinition, 
    TelemetryDefinition, StateMachineDefinition, StateDefinition,
    TransitionDefinition, ChannelTransportType, MessagePriority
)
from ..simulator import AludaSimulator, SimulationConfig, SimulationMode

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


# Message types (normally these would come from the generated AludaMessages)
class ThermostatSensorData(BaseModel):
    temperature_celsius: float
    humidity_percent: float
    timestamp: float


class ThermostatValveState(BaseModel):
    heating_valve_open: bool
    cooling_valve_open: bool
    timestamp: float


class ThermostatControlCmd(BaseModel):
    mode: str  # "HEAT", "COOL", "OFF"
    target_temperature_celsius: float


class ThermostatStateChanged(BaseModel):
    old_state: str
    new_state: str
    timestamp: float


# Simulated Thermostat Component
class SimulatedThermostat(AludaComponentBase):
    """Simulated thermostat component."""
    
    def __init__(self, name: str):
        super().__init__(name)
        
        # Define channels
        self.channels = {
            'sensorInput': ChannelDefinition(
                name='sensorInput',
                message_type=ThermostatSensorData,
                direction='input',
                transport_type=ChannelTransportType.IN_MEMORY_QUEUE
            ),
            'valveOutput': ChannelDefinition(
                name='valveOutput',
                message_type=ThermostatValveState,
                direction='output',
                transport_type=ChannelTransportType.IN_MEMORY_QUEUE
            ),
            'stateOutput': ChannelDefinition(
                name='stateOutput',
                message_type=ThermostatStateChanged,
                direction='output',
                transport_type=ChannelTransportType.IN_MEMORY_QUEUE
            )
        }
        
        # Define commands
        self.commands = {
            'setMode': CommandDefinition(
                name='setMode',
                args={'cmd': ThermostatControlCmd}
            )
        }
        
        # Define telemetry
        self.telemetry = {
            'current_temperature': TelemetryDefinition(
                name='current_temperature',
                data_type=float
            ),
            'target_temperature': TelemetryDefinition(
                name='target_temperature', 
                data_type=float
            ),
            'current_mode': TelemetryDefinition(
                name='current_mode',
                data_type=str
            )
        }
        
        # Define state machine
        self.state_machine = StateMachineDefinition(
            initial_state='Off',
            states=[
                StateDefinition(name='Off', entry_action='turn_off_all_valves'),
                StateDefinition(name='Heating', entry_action='turn_on_heating_valve'),
                StateDefinition(name='Cooling', entry_action='turn_on_cooling_valve')
            ],
            transitions=[
                TransitionDefinition(
                    from_state='Off', to_state='Heating', event='MODE_CHANGED_TO_HEAT',
                    condition='is_heat_required'
                ),
                TransitionDefinition(
                    from_state='Off', to_state='Cooling', event='MODE_CHANGED_TO_COOL',
                    condition='is_cool_required'
                ),
                TransitionDefinition(
                    from_state='Heating', to_state='Off', event='TEMP_JUST_RIGHT',
                    condition='is_heat_no_longer_required'
                ),
                TransitionDefinition(
                    from_state='Cooling', to_state='Off', event='TEMP_JUST_RIGHT',
                    condition='is_cool_no_longer_required'
                ),
                TransitionDefinition(
                    from_state='Heating', to_state='Off', event='MODE_CHANGED_TO_OFF'
                ),
                TransitionDefinition(
                    from_state='Cooling', to_state='Off', event='MODE_CHANGED_TO_OFF'
                )
            ]
        )
        
        # Thermostat-specific state
        self._current_temperature = 20.0
        self._target_temperature = 22.0
        self._current_mode = "OFF"
        self._heating_valve_open = False
        self._cooling_valve_open = False
    
    def _on_init(self):
        """Initialize thermostat."""
        self.update_telemetry('current_temperature', self._current_temperature)
        self.update_telemetry('target_temperature', self._target_temperature)
        self.update_telemetry('current_mode', self._current_mode)
    
    def handle_sensorInput(self, msg: ThermostatSensorData):
        """Handle sensor input."""
        self._current_temperature = msg.temperature_celsius
        self.update_telemetry('current_temperature', self._current_temperature)
        
        logger.info(f"Thermostat received sensor data: {msg.temperature_celsius}°C")
        
        # Check if we need to adjust based on current mode and temperature
        if self._current_mode == "HEAT":
            if self.is_heat_required():
                self.dispatch_state_machine_event("MODE_CHANGED_TO_HEAT")
            else:
                self.dispatch_state_machine_event("TEMP_JUST_RIGHT")
        elif self._current_mode == "COOL":
            if self.is_cool_required():
                self.dispatch_state_machine_event("MODE_CHANGED_TO_COOL")
            else:
                self.dispatch_state_machine_event("TEMP_JUST_RIGHT")
    
    def command_setMode(self, cmd: ThermostatControlCmd):
        """Handle setMode command."""
        self._current_mode = cmd.mode
        self._target_temperature = cmd.target_temperature_celsius
        
        self.update_telemetry('current_mode', self._current_mode)
        self.update_telemetry('target_temperature', self._target_temperature)
        
        logger.info(f"Thermostat mode set to {cmd.mode}, target: {cmd.target_temperature_celsius}°C")
        
        # Dispatch appropriate event
        if cmd.mode == "HEAT":
            self.dispatch_state_machine_event("MODE_CHANGED_TO_HEAT")
        elif cmd.mode == "COOL":
            self.dispatch_state_machine_event("MODE_CHANGED_TO_COOL")
        else:
            self.dispatch_state_machine_event("MODE_CHANGED_TO_OFF")
    
    # State machine condition methods
    def is_heat_required(self) -> bool:
        return self._current_temperature < (self._target_temperature - 1.0)
    
    def is_heat_no_longer_required(self) -> bool:
        return self._current_temperature >= self._target_temperature
    
    def is_cool_required(self) -> bool:
        return self._current_temperature > (self._target_temperature + 1.0)
    
    def is_cool_no_longer_required(self) -> bool:
        return self._current_temperature <= self._target_temperature
    
    # State machine action methods
    def turn_off_all_valves(self):
        self._heating_valve_open = False
        self._cooling_valve_open = False
        self._send_valve_state()
        logger.info("All valves turned off")
    
    def turn_on_heating_valve(self):
        self._heating_valve_open = True
        self._cooling_valve_open = False
        self._send_valve_state()
        logger.info("Heating valve turned on")
    
    def turn_on_cooling_valve(self):
        self._heating_valve_open = False
        self._cooling_valve_open = True
        self._send_valve_state()
        logger.info("Cooling valve turned on")
    
    def _send_valve_state(self):
        """Send valve state message."""
        valve_state = ThermostatValveState(
            heating_valve_open=self._heating_valve_open,
            cooling_valve_open=self._cooling_valve_open,
            timestamp=time.time()
        )
        self.send_message('valveOutput', valve_state)
    
    def _execute_transition(self, transition):
        """Override to emit state change events."""
        old_state = self.current_state
        super()._execute_transition(transition)
        
        # Emit state changed event
        state_changed = ThermostatStateChanged(
            old_state=old_state,
            new_state=self.current_state,
            timestamp=time.time()
        )
        self.send_message('stateOutput', state_changed)


# Simulated Temperature Sensor
class SimulatedTemperatureSensor(AludaComponentBase):
    """Simulated temperature sensor."""
    
    def __init__(self, name: str, initial_temp: float = 20.0):
        super().__init__(name)
        
        self.channels = {
            'temperatureOutput': ChannelDefinition(
                name='temperatureOutput',
                message_type=ThermostatSensorData,
                direction='output',
                transport_type=ChannelTransportType.IN_MEMORY_QUEUE
            )
        }
        
        self.telemetry = {
            'temperature': TelemetryDefinition(
                name='temperature',
                data_type=float
            )
        }
        
        self._temperature = initial_temp
        self._temp_drift_rate = 0.1  # degrees per second
        self._external_influence = 0.0  # External heating/cooling influence
        
    def _on_init(self):
        self.update_telemetry('temperature', self._temperature)
    
    def simulate_step(self, dt: float):
        """Simulate temperature changes over time."""
        # Apply natural drift towards room temperature (20°C)
        room_temp = 20.0
        drift = (room_temp - self._temperature) * 0.01 * dt
        
        # Apply external influence (from heating/cooling)
        influence = self._external_influence * dt
        
        # Add some random noise
        import random
        noise = random.uniform(-0.05, 0.05) * dt
        
        # Update temperature
        self._temperature += drift + influence + noise
        self.update_telemetry('temperature', self._temperature)
        
        # Send sensor data
        sensor_data = ThermostatSensorData(
            temperature_celsius=self._temperature,
            humidity_percent=50.0,  # Fixed for simplicity
            timestamp=time.time()
        )
        self.send_message('temperatureOutput', sensor_data)
    
    def set_external_influence(self, influence: float):
        """Set external temperature influence (positive for heating, negative for cooling)."""
        self._external_influence = influence


# Simulated HVAC System
class SimulatedHVACSystem(AludaComponentBase):
    """Simulated HVAC system that responds to valve commands."""
    
    def __init__(self, name: str):
        super().__init__(name)
        
        self.channels = {
            'valveInput': ChannelDefinition(
                name='valveInput',
                message_type=ThermostatValveState,
                direction='input',
                transport_type=ChannelTransportType.IN_MEMORY_QUEUE
            )
        }
        
        self.telemetry = {
            'heating_active': TelemetryDefinition(name='heating_active', data_type=bool),
            'cooling_active': TelemetryDefinition(name='cooling_active', data_type=bool)
        }
        
        self._heating_active = False
        self._cooling_active = False
        self._connected_sensors = []  # List of sensors to influence
    
    def _on_init(self):
        self.update_telemetry('heating_active', self._heating_active)
        self.update_telemetry('cooling_active', self._cooling_active)
    
    def handle_valveInput(self, msg: ThermostatValveState):
        """Handle valve state changes."""
        self._heating_active = msg.heating_valve_open
        self._cooling_active = msg.cooling_valve_open
        
        self.update_telemetry('heating_active', self._heating_active)
        self.update_telemetry('cooling_active', self._cooling_active)
        
        logger.info(f"HVAC system: Heating={self._heating_active}, Cooling={self._cooling_active}")
        
        # Apply influence to connected sensors
        for sensor in self._connected_sensors:
            if self._heating_active:
                sensor.set_external_influence(2.0)  # +2°C per second
            elif self._cooling_active:
                sensor.set_external_influence(-2.0)  # -2°C per second
            else:
                sensor.set_external_influence(0.0)   # No influence
    
    def connect_sensor(self, sensor: SimulatedTemperatureSensor):
        """Connect a sensor to be influenced by this HVAC system."""
        self._connected_sensors.append(sensor)


def run_thermostat_simulation():
    """Run the thermostat simulation example."""
    print("Starting Thermostat Simulation Example")
    print("=" * 50)
    
    # Create simulation config
    config = SimulationConfig(
        mode=SimulationMode.REAL_TIME,
        time_scale=1.0,
        max_duration=30.0,  # 30 second simulation
        log_level="INFO",
        enable_statistics=True,
        statistics_interval=5.0
    )
    
    # Create simulator
    simulator = AludaSimulator(config)
    
    # Create components
    thermostat = SimulatedThermostat("Thermostat")
    sensor = SimulatedTemperatureSensor("TempSensor", initial_temp=18.0)  # Start cold
    hvac = SimulatedHVACSystem("HVAC")
    
    # Add components to simulation
    simulator.add_component(thermostat)
    simulator.add_component(sensor)
    simulator.add_component(hvac)
    
    # Connect components
    simulator.connect_components("TempSensor", "temperatureOutput", "Thermostat", "sensorInput")
    simulator.connect_components("Thermostat", "valveOutput", "HVAC", "valveInput")
    
    # Connect HVAC to sensor for physical simulation
    hvac.connect_sensor(sensor)
    
    # Add step callback for sensor simulation
    def simulation_step(sim: AludaSimulator):
        sensor.simulate_step(0.1)  # 100ms steps
    
    simulator.add_step_callback(simulation_step)
    
    # Add statistics callback
    def print_statistics(sim: AludaSimulator, stats: dict):
        print(f"\n--- Simulation Statistics (t={stats['current_time']:.1f}s) ---")
        print(f"Components running: {stats['components_running']}")
        print(f"Total messages: {stats['total_messages']}")
        print(f"Time scale achieved: {stats['time_scale_achieved']:.2f}x")
        
        # Print component telemetry
        for comp_name, comp_stats in stats['components'].items():
            comp = simulator.get_component(comp_name)
            telemetry = comp.get_all_telemetry()
            if telemetry:
                print(f"{comp_name} telemetry: {telemetry}")
        print("")
    
    simulator.add_statistics_callback(print_statistics)
    
    try:
        # Start simulation
        print("Initializing simulation...")
        simulator.initialize_all()
        
        print("Starting simulation...")
        simulator.start()
        
        # Wait a bit, then send a command
        time.sleep(2.0)
        print("Sending setMode command: HEAT, target 22°C")
        simulator.execute_command("Thermostat", "setMode", 
                                cmd=ThermostatControlCmd(mode="HEAT", target_temperature_celsius=22.0))
        
        # Wait for simulation to complete
        while simulator.is_running():
            time.sleep(1.0)
            
        print("Simulation completed!")
        
        # Print final statistics
        final_stats = simulator.get_statistics()
        print("\n--- Final Statistics ---")
        print(f"Simulation ran for {final_stats['current_time']:.1f} seconds")
        print(f"Wall time elapsed: {final_stats['wall_time_elapsed']:.1f} seconds") 
        print(f"Average time scale: {final_stats['time_scale_achieved']:.2f}x")
        print(f"Total messages processed: {final_stats['total_messages']}")
        
    except KeyboardInterrupt:
        print("\nSimulation interrupted by user")
        simulator.stop()
    
    except Exception as e:
        print(f"Error during simulation: {e}")
        simulator.stop()
        raise


if __name__ == "__main__":
    run_thermostat_simulation()