import toml
from typing import List, Dict, Any
from aluda.models.component import Component  # Import Pydantic models


def parse_system_model(file_path: str) -> List[Component]:
    """
    Parses a TOML system model file and returns a list of Aluda Component models.
    """
    try:
        parsed_toml = toml.load(file_path)
    except FileNotFoundError:
        print(f"Error: System model file not found at {file_path}")
        raise
    except toml.TomlDecodeError as e:
        print(f"Error: Could not decode TOML from file {file_path}: {e}")
        raise
    except Exception as e:
        print(f"An unexpected error occurred while parsing TOML: {e}")
        raise

    components_list: List[Component] = []

    raw_components_section = parsed_toml.get("components", {})
    if not isinstance(raw_components_section, dict):
        print(
            f"Warning: 'components' section in {file_path} is not a dictionary. No components parsed from this section."
        )
        return components_list

    for component_type_key, component_data in raw_components_section.items():
        if isinstance(component_data, dict):
            try:
                component_model = Component(**component_data)
                components_list.append(component_model)
            except Exception as e:
                print(
                    f"Error validating component data for '{component_data.get('name', 'Unknown')}': {e}"
                )
                raise
        elif isinstance(component_data, list):
            for comp_data in component_data:
                try:
                    component_model = Component(**comp_data)
                    components_list.append(component_model)
                except Exception as e:
                    print(
                        f"Error validating component data for '{comp_data.get('name', 'Unknown')}': {e}"
                    )
                    raise
        else:
            print(
                f"Warning: Expected dict or list of components for '{component_type_key}', got {type(component_data)}"
            )

    return components_list
