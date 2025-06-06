from pydantic import BaseModel
from typing import get_origin, get_args, List, Dict, Any, Type, Union
import inspect
from enum import Enum


class MessageGenerator:
    """
    Generates C++ struct definitions from AludaMessage Pydantic models.
    """

    def __init__(self):
        pass

    def python_type_to_cpp_type(self, py_type: Type[Any]) -> str:
        """Converts a Python type (or Pydantic field type) to a C++ type string."""
        # Handle Python's type hints generics
        origin = get_origin(py_type)
        args = get_args(py_type)

        if origin is list:
            if args:
                return f"std::vector<{self.python_type_to_cpp_type(args[0])}>"
            return "std::vector<void>"  # Should be handled by actual type
        elif origin is dict:
            if args and len(args) == 2:
                return f"std::map<{self.python_type_to_cpp_type(args[0])}, {self.python_type_to_cpp_type(args[1])}>"
            return "std::map<void, void>"  # Should be handled by actual type
        elif origin is Union:  # Handle Optional[Type] which is Union[Type, NoneType]
            # Assumes Optional is always `Union[X, NoneType]`
            non_none_args = [arg for arg in args if arg is not type(None)]
            if non_none_args:
                return self.python_type_to_cpp_type(non_none_args[0])
            return "void"  # Should not happen for Optional
        # Handle enums (assuming they are str enums in Python)
        elif inspect.isclass(py_type) and issubclass(py_type, Enum):
            return py_type.__name__  # Use the enum's name directly as C++ type

        # Basic type mapping
        if py_type is int:
            return "int32_t"  # Using fixed-width integers for embedded systems
        elif py_type is float:
            return "float"  # Default to float, could refine to double if specified
        elif py_type is str:
            return "std::string"
        elif py_type is bool:
            return "bool"
        elif py_type is None:
            return "void"

        # Handle nested BaseModel types
        elif inspect.isclass(py_type) and issubclass(py_type, BaseModel):
            return py_type.__name__  # Use the BaseModel's class name

        return "UNKNOWN_TYPE"  # Fallback

    def generate_message_struct(
        self, message_model: Type[BaseModel], namespace: str = "AludaMessages"
    ) -> Dict[str, str]:
        """
        Generates C++ header and source string for a single message struct.
        Returns a dictionary with 'header' and 'source' keys.
        """
        model_name = message_model.__name__
        header_content = []
        source_content = []

        # Header file content (.hpp)
        header_content.append(f"#ifndef ALUDA_MESSAGE_{model_name.upper()}_HPP")
        header_content.append(f"#define ALUDA_MESSAGE_{model_name.upper()}_HPP")
        header_content.append("")
        header_content.append("#include <cstdint>")  # For int32_t etc.
        header_content.append("#include <string>")  # For std::string
        header_content.append("#include <vector>")  # For std::vector
        header_content.append("#include <map>")  # For std::map
        header_content.append(
            '#include "AludaSerialization.hpp" // Custom serialization utilities'
        )
        header_content.append("#include <cstring>")  # For strcmp in enum helpers

        # Detect if any nested AludaMessage types are used for includes
        nested_message_types = []
        if not issubclass(message_model, Enum):
            for field_name, field_info in message_model.model_fields.items():
                if (
                    inspect.isclass(field_info.annotation)
                    and issubclass(field_info.annotation, BaseModel)
                    and field_info.annotation is not message_model
                ):  # Avoid self-inclusion if any
                    nested_message_types.append(field_info.annotation.__name__)
                # Handle lists of nested messages
                origin = get_origin(field_info.annotation)
                args = get_args(field_info.annotation)
                if (
                    origin is list
                    and args
                    and inspect.isclass(args[0])
                    and issubclass(args[0], BaseModel)
                ):
                    nested_message_types.append(args[0].__name__)

        for nested_msg in sorted(
            list(set(nested_message_types))
        ):  # Sort for consistent include order
            header_content.append(
                f'#include "{nested_msg}.hpp"'
            )  # Include nested AludaMessage types

        header_content.append("")

        if namespace:
            header_content.append(f"namespace {namespace} {{")
            header_content.append("")

        # Generate enum definition if the message_model is an Enum
        if issubclass(message_model, Enum):
            header_content.append(
                f"enum class {model_name} : int32_t {{"
            )  # Fixed underlying type
            enum_values = []
            for member in message_model:
                # Ensure values are raw strings or ints for C++ enum syntax
                value_repr = (
                    f'"{member.value}"'
                    if isinstance(member.value, str)
                    else str(member.value)
                )
                enum_values.append(f"    {member.name} = {value_repr}")
            header_content.append(",\n".join(enum_values))
            header_content.append("};")
            header_content.append("")
            # Add to_string helper for enums
            header_content.append(f"const char* to_string(const {model_name} val);")
            header_content.append(
                f"bool from_string(const char* str, {model_name}& val);"
            )
            header_content.append("")
        else:  # Regular BaseModel
            # Generate struct members
            header_content.append(f"struct {model_name} {{")
            for field_name, field_info in message_model.model_fields.items():
                cpp_type = self.python_type_to_cpp_type(field_info.annotation)
                header_content.append(f"    {cpp_type} {field_name};")
            header_content.append("")

            # Generate default constructor
            header_content.append(f"    {model_name}() = default;")
            # Generate parameterized constructor (makes initialization easier)
            constructor_params = []
            constructor_inits = []
            for field_name, field_info in message_model.model_fields.items():
                cpp_type = self.python_type_to_cpp_type(field_info.annotation)
                constructor_params.append(f"const {cpp_type}& {field_name}_arg")
                constructor_inits.append(f"{field_name}({field_name}_arg)")
            if constructor_params:
                header_content.append(
                    f"    explicit {model_name}({', '.join(constructor_params)}) : {', '.join(constructor_inits)} {{}}"
                )
            header_content.append("")

            # Declare serialization methods (to be implemented in actual .cpp)
            header_content.append(
                f"    void serialize(Aluda::Serialization::Serializer& serializer) const;"
            )
            header_content.append(
                f"    void deserialize(Aluda::Serialization::Deserializer& deserializer);"
            )
            header_content.append("};")
            header_content.append("")

        if namespace:
            header_content.append("} // namespace AludaMessages")
            header_content.append("")

        header_content.append(f"#endif // ALUDA_MESSAGE_{model_name.upper()}_HPP")

        # Source file content (.cpp)
        source_content.append(f'#include "{model_name}.hpp"')
        source_content.append("")

        if namespace:
            source_content.append(f"namespace {namespace} {{")
            source_content.append("")

        if issubclass(message_model, Enum):
            source_content.append(f"const char* to_string(const {model_name} val) {{")
            source_content.append(f"    switch(val) {{")
            for member in message_model:
                source_content.append(
                    f'        case {model_name}::{member.name}: return "{member.value}";'
                )  # Use string value
            source_content.append(f'        default: return "UNKNOWN_ENUM_VALUE";')
            source_content.append(f"    }}")
            source_content.append(f"}}")
            source_content.append("")
            source_content.append(
                f"bool from_string(const char* str, {model_name}& val) {{"
            )
            source_content.append(f"    if (!str) return false;")  # Null check
            for member in message_model:
                source_content.append(
                    f'    if (strcmp(str, "{member.value}") == 0) {{ val = {model_name}::{member.name}; return true; }}'
                )
            source_content.append(f"    return false;")
            source_content.append(f"}}")
            source_content.append("")
        else:  # Regular BaseModel
            source_content.append(
                f"void {model_name}::serialize(Aluda::Serialization::Serializer& serializer) const {{"
            )
            for field_name, _ in message_model.model_fields.items():
                source_content.append(f"    serializer << this->{field_name};")
            source_content.append(f"}}")
            source_content.append("")
            source_content.append(
                f"void {model_name}::deserialize(Aluda::Serialization::Deserializer& deserializer) {{"
            )
            for field_name, _ in message_model.model_fields.items():
                source_content.append(f"    deserializer >> this->{field_name};")
            source_content.append(f"}}")
            source_content.append("")

        if namespace:
            source_content.append(f"}} // namespace {namespace}")
            source_content.append("")

        return {
            "header": "\n".join(header_content),
            "source": "\n".join(source_content),
        }

    def generate_all_messages(
        self, message_models: List[Type[BaseModel]], output_dir: str
    ):
        """
        Generates C++ files for a list of message models.
        Assumes output_dir is where the generated .hpp and .cpp files will go.
        """
        print(f"Generating C++ message structs to {output_dir}...")
        import os

        os.makedirs(output_dir, exist_ok=True)

        for model in message_models:
            generated_code = self.generate_message_struct(model)
            header_path = os.path.join(output_dir, f"{model.__name__}.hpp")
            source_path = os.path.join(output_dir, f"{model.__name__}.cpp")

            with open(header_path, "w") as f:
                f.write(generated_code["header"])
            with open(source_path, "w") as f:
                f.write(generated_code["source"])
            print(f"  Generated {model.__name__}.hpp and {model.__name__}.cpp")
