import toml
from typing import List
from aluda.models.component import Component  # Import Pydantic models


def parse_system_model(file_path: str) -> List[Component]:
    """
    Parses a TOML system model file and returns a list of Aluda Component models.
    """
    parsed_toml = toml.load(file_path)

    components_list: List[Component] = []

    raw_components_section = parsed_toml.get("components", {})
    if not isinstance(raw_components_section, dict):
        print(
            f"Warning: 'components' section in {file_path} is not a dictionary. No components parsed from this section."
        )
        return components_list

    for component_key, component_data in raw_components_section.items():
        if isinstance(component_data, dict):
            component_model = Component(**component_data)
            components_list.append(component_model)
        elif isinstance(component_data, list):
            for comp_data in component_data:
                component_model = Component(**comp_data)
                components_list.append(component_model)
        else:
            print(
                f"Warning: Expected dict or list of components for '{component_key}', got {type(component_data)}"
            )

    return components_list
