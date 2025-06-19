def turn_off_all_valves():
    # Placeholder: In C++, this would call `this->send_valveOutput(ThermostatValveState(...))`
    # and `this->log_ValveStatus(...)`
    # print("ACTION: Turning off all valves.")
    pass


def turn_on_heating_valve():
    # print("ACTION: Turning on heating valve.")
    pass


def turn_off_heating_valve():
    # print("ACTION: Turning off heating valve.")
    pass


def turn_on_cooling_valve():
    # print("ACTION: Turning on cooling valve.")
    pass


def turn_off_cooling_valve():
    # print("ACTION: Turning off cooling valve.")
    pass


def is_heat_required(
    current_temp: float, target_temp: float, current_mode: str
) -> bool:
    # Example logic: Heat required if mode is HEAT and current temp is below target with a hysteresis
    HEAT_HYSTERESIS = 0.5  # degrees Celsius
    return current_mode == "HEAT" and current_temp < (target_temp - HEAT_HYSTERESIS)


def is_cool_required(
    current_temp: float, target_temp: float, current_mode: str
) -> bool:
    # Example logic: Cool required if mode is COOL and current temp is above target with a hysteresis
    COOL_HYSTERESIS = 0.5  # degrees Celsius
    return current_mode == "COOL" and current_temp > (target_temp + COOL_HYSTERESIS)


def is_heat_no_longer_required(current_temp: float, target_temp: float) -> bool:
    # Example logic: Heating is no longer required if current temp meets or exceeds target
    return current_temp >= target_temp


def is_cool_no_longer_required(current_temp: float, target_temp: float) -> bool:
    # Example logic: Cooling is no longer required if current temp meets or falls below target
    return current_temp <= target_temp


def is_temp_dangerously_high(current_temp: float, target_temp: float) -> bool:
    # Safety condition: shut off if temperature exceeds target by a certain margin
    DANGER_MARGIN = 5.0
    return current_temp > (target_temp + DANGER_MARGIN)


def is_temp_dangerously_low(current_temp: float, target_temp: float) -> bool:
    # Safety condition: shut off if temperature falls below target by a certain margin
    DANGER_MARGIN = 5.0
    return current_temp < (target_temp - DANGER_MARGIN)


def log_mode_transition(old_mode: str, new_mode: str):
    # print(f"ACTION: Mode transition from {old_mode} to {new_mode}")
    pass  # Placeholder for logging


def log_temp_triggered_action(event_type: str, current_temp: float):
    # print(f"ACTION: Temperature event '{event_type}' at {current_temp}C.")
    pass  # Placeholder for logging


def handle_thermostat_event_internal(
    event_name: str,
    current_state: str,
    current_temp: float,
    target_temp: float,
    current_mode: str,
    CUSTOM_STATIC_SM_TRANSITIONS,
) -> str:
    # This function is conceptual. Aluda will generate a C++ version.
    # It must return the new state.

    # This Python defines the *behavior* for the C++ generator.

    new_state = current_state

    # Example: Iterate through defined transitions for the current state and event
    for (
        transition_def
    ) in (
        CUSTOM_STATIC_SM_TRANSITIONS
    ):  # Aluda injects the SM definition as a global/static constant
        if (
            transition_def.from_state == current_state
            and transition_def.event == event_name
        ):
            condition_met = True
            if transition_def.condition:
                # Call the condition function that corresponds to the string name
                # These `condition_func`s receive relevant context from the component.
                if transition_def.condition == "is_heat_required":
                    condition_met = is_heat_required(
                        current_temp, target_temp, current_mode
                    )
                elif transition_def.condition == "is_cool_required":
                    condition_met = is_cool_required(
                        current_temp, target_temp, current_mode
                    )
                elif transition_def.condition == "is_heat_no_longer_required":
                    condition_met = is_heat_no_longer_required(
                        current_temp, target_temp
                    )
                elif transition_def.condition == "is_cool_no_longer_required":
                    condition_met = is_cool_no_longer_required(
                        current_temp, target_temp
                    )
                elif transition_def.condition == "is_temp_dangerously_high":
                    condition_met = is_temp_dangerously_high(current_temp, target_temp)
                elif transition_def.condition == "is_temp_dangerously_low":
                    condition_met = is_temp_dangerously_low(current_temp, target_temp)
                # Add more conditions here as needed
                else:
                    # Handle unknown condition or error
                    print(
                        f"ERROR: Unknown condition '{transition_def.condition}' encountered."
                    )
                    condition_met = False

            if condition_met:
                # Execute exit action of current state (conceptual call for C++ generation)
                # This would be part of the generated state machine transition logic
                # if transition_def.exit_action:
                #    # Call exit action from python_logic functions
                #    eval(transition_def.exit_action)()

                # Execute transition action (conceptual call for C++ generation)
                if transition_def.action:
                    if transition_def.action == "log_mode_transition":
                        log_mode_transition(current_state, transition_def.to_state)
                    elif transition_def.action == "log_temp_triggered_action":
                        log_temp_triggered_action(event_name, current_temp)
                    # Add more actions here

                new_state = transition_def.to_state

                # Execute entry action of new state (conceptual call for C++ generation)
                # This would be part of the generated state machine transition logic
                # if find_state_by_name(new_state).entry_action:
                #    # Call entry action from python_logic functions
                #    eval(find_state_by_name(new_state).entry_action)()

                return new_state  # Successfully handled, return new state

    return current_state  # No valid transition, remains in current state
