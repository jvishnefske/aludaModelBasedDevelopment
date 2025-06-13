import inspect
from enum import Enum
from typing import Any, List, Type, Union, get_origin, get_args
from pathlib import Path

from pydantic import BaseModel, Field
from pydantic.fields import FieldInfo


class MessageGenerator:
    """
    Generates C++ struct definitions from AludaMessage Pydantic models.
    It also generates serialization/deserialization methods for these structs.
    """

    def __init__(self, output_base_dir: str):
        self.output_base_dir = Path(output_base_dir)

    def python_type_to_cpp_type(self, py_type: Type[Any]) -> str:
        """Converts a Python type to its corresponding C++ type string."""
        origin = get_origin(py_type)
        args = get_args(py_type)

        if origin is list:
            if not args:
                raise ValueError("List type must have a generic argument (e.g., List[int])")
            return f"std::vector<{self.python_type_to_cpp_type(args[0])}>"
        elif issubclass(py_type, str):
            return "std::string"
        elif issubclass(py_type, bool):
            return "bool"
        elif issubclass(py_type, int):
            return "int32_t" # Assuming int32_t for general purpose embedded
        elif issubclass(py_type, float):
            return "float"
        elif issubclass(py_type, Enum):
            return py_type.__name__ # Return the C++ enum class name
        elif issubclass(py_type, BaseModel):
            return py_type.__name__
        else:
            raise TypeError(f"Unsupported Python type for C++ conversion: {py_type}")

    def _generate_enum_definition(self, enum_type: Type[Enum]) -> str:
        """Generates C++ enum class definition and to_string/from_string helpers."""
        enum_name = enum_type.__name__
        cpp_code = []

        # Enum class definition
        cpp_code.append(f"enum class {enum_name} : int32_t {{") # Use int32_t as underlying type
        for member in enum_type:
            # Assuming Python enum member names are valid C++ identifiers.
            cpp_code.append(f"    {member.name},")
        cpp_code.append("};")
        cpp_code.append("")

        # to_string helper
        cpp_code.append(f"inline const char* to_string({enum_name} value) {{")
        cpp_code.append("    switch (value) {")
        for member in enum_type:
            # For str Enums, member.value is the string. For int enums, it's the int.
            # We want the string representation for to_string.
            cpp_code.append(f"        case {enum_name}::{member.name}: return \"{member.value}\";")
        cpp_code.append("        default: return \"Unknown\";")
        cpp_code.append("    }")
        cpp_code.append("}")
        cpp_code.append("")

        # from_string helper
        cpp_code.append(f"inline {enum_name} from_string(const std::string& s) {{")
        for member in enum_type:
            cpp_code.append(f"    if (s == \"{member.value}\") return {enum_name}::{member.name};")
        # Changed from throw std::runtime_error to std::cerr and std::abort()
        cpp_code.append(f"    std::cerr << \"Deserialization error: Unknown {enum_name} string: \" << s << \". Aborting.\" << std::endl;")
        cpp_code.append(f"    std::abort();")
        cpp_code.append(f"    return static_cast<{enum_name}>(0); // Should not be reached, but for compiler")
        cpp_code.append("}")
        cpp_code.append("")

        return "\n".join(cpp_code)

    def generate_message_struct(
        self, message_model: Type[BaseModel], namespace: str = "AludaMessages"
    ) -> str:
        """
        Generates the C++ struct definition for a given Pydantic message model,
        including serialization and deserialization methods.
        """
        struct_name = message_model.__name__
        cpp_code = []

        # Forward declarations for nested structs
        forward_declared_types = set()
        for field_name, field_info in message_model.model_fields.items():
            py_type = field_info.annotation
            origin = get_origin(py_type)
            args = get_args(py_type)

            if origin is list:
                if args and inspect.isclass(args[0]) and issubclass(args[0], BaseModel) and args[0].__name__ != struct_name:
                    if args[0].__name__ not in forward_declared_types:
                        cpp_code.append(f"struct {args[0].__name__};")
                        forward_declared_types.add(args[0].__name__)
            elif inspect.isclass(py_type) and issubclass(py_type, BaseModel) and py_type.__name__ != struct_name:
                if py_type.__name__ not in forward_declared_types:
                    cpp_code.append(f"struct {py_type.__name__};")
                    forward_declared_types.add(py_type.__name__)
        if forward_declared_types:
            cpp_code.append("")

        cpp_code.append(f"struct {struct_name} {{")

        # Member variables
        for field_name, field_info in message_model.model_fields.items():
            py_type = field_info.annotation
            cpp_type = self.python_type_to_cpp_type(py_type)
            cpp_code.append(f"    {cpp_type} {field_name};")
        cpp_code.append("};")
        cpp_code.append("")

        # Serialization function
        cpp_code.append(f"inline void serialize(Aluda::Serialization::Serializer& s, const {struct_name}& msg) {{")
        if not message_model.model_fields: # Handle EmptyModel specifically
            cpp_code.append("    (void)s; // Suppress unused parameter warning")
            cpp_code.append("    (void)msg; // Suppress unused parameter warning")
        for field_name, field_info in message_model.model_fields.items():
            py_type = field_info.annotation
            origin = get_origin(py_type)
            args = get_args(py_type)

            if origin is list:
                element_py_type = args[0]
                if issubclass(element_py_type, BaseModel):
                    cpp_code.append(f"    s.write_vector(msg.{field_name}, [](Aluda::Serialization::Serializer& s_inner, const auto& item) {{ serialize(s_inner, item); }});")
                elif issubclass(element_py_type, str):
                    cpp_code.append(f"    s.write_vector(msg.{field_name}, [](Aluda::Serialization::Serializer& s_inner, const auto& item) {{ s_inner.write_string(item); }});")
                elif issubclass(element_py_type, bool):
                    cpp_code.append(f"    s.write_vector(msg.{field_name}, [](Aluda::Serialization::Serializer& s_inner, const auto& item) {{ s_inner.write_bool(item); }});")
                elif issubclass(element_py_type, int):
                    cpp_code.append(f"    s.write_vector(msg.{field_name}, [](Aluda::Serialization::Serializer& s_inner, const auto& item) {{ s_inner.write_int32(item); }});")
                elif issubclass(element_py_type, float):
                    cpp_code.append(f"    s.write_vector(msg.{field_name}, [](Aluda::Serialization::Serializer& s_inner, const auto& item) {{ s_inner.write_float(item); }});")
                elif issubclass(element_py_type, Enum):
                    cpp_code.append(f"    s.write_vector(msg.{field_name}, [](Aluda::Serialization::Serializer& s_inner, const auto& item) {{ s_inner.write_string(to_string(item)); }});")
                else:
                    raise TypeError(f"Unsupported list element type for serialization: {element_py_type}")
            elif issubclass(py_type, str):
                cpp_code.append(f"    s.write_string(msg.{field_name});")
            elif issubclass(py_type, bool):
                cpp_code.append(f"    s.write_bool(msg.{field_name});")
            elif issubclass(py_type, int):
                cpp_code.append(f"    s.write_int32(msg.{field_name});")
            elif issubclass(py_type, float):
                cpp_code.append(f"    s.write_float(msg.{field_name});")
            elif issubclass(py_type, Enum):
                cpp_code.append(f"    s.write_string(to_string(msg.{field_name}));") # Serialize enum as its string representation
            elif issubclass(py_type, BaseModel):
                cpp_code.append(f"    serialize(s, msg.{field_name});")
            else:
                raise TypeError(f"Unsupported Python type for serialization: {py_type}")
        cpp_code.append("}")
        cpp_code.append("")

        # Deserialization function
        cpp_code.append(f"inline void deserialize(Aluda::Serialization::Deserializer& d, {struct_name}& msg) {{")
        if not message_model.model_fields: # Handle EmptyModel specifically
            cpp_code.append("    (void)d; // Suppress unused parameter warning")
            cpp_code.append("    (void)msg; // Suppress unused parameter warning")
        for field_name, field_info in message_model.model_fields.items():
            py_type = field_info.annotation
            origin = get_origin(py_type)
            args = get_args(py_type)

            if origin is list:
                element_py_type = args[0]
                if issubclass(element_py_type, BaseModel):
                    cpp_code.append(f"    d.read_vector(msg.{field_name}, [](Aluda::Serialization::Deserializer& d_inner, auto& item) {{ deserialize(d_inner, item); }});")
                elif issubclass(element_py_type, str):
                    cpp_code.append(f"    d.read_vector(msg.{field_name}, [](Aluda::Serialization::Deserializer& d_inner, auto& item) {{ item = d_inner.read_string(); }});")
                elif issubclass(element_py_type, bool):
                    cpp_code.append(f"    d.read_vector(msg.{field_name}, [](Aluda::Serialization::Deserializer& d_inner, auto& item) {{ item = d_inner.read_bool(); }});")
                elif issubclass(element_py_type, int):
                    cpp_code.append(f"    d.read_vector(msg.{field_name}, [](Aluda::Serialization::Deserializer& d_inner, auto& item) {{ item = d_inner.read_int32(); }});")
                elif issubclass(element_py_type, float):
                    cpp_code.append(f"    d.read_vector(msg.{field_name}, [](Aluda::Serialization::Deserializer& d_inner, auto& item) {{ item = d_inner.read_float(); }});")
                elif issubclass(element_py_type, Enum):
                    cpp_code.append(f"    d.read_vector(msg.{field_name}, [](Aluda::Serialization::Deserializer& d_inner, auto& item) {{ item = from_string(d_inner.read_string()); }});")
                else:
                    raise TypeError(f"Unsupported list element type for deserialization: {element_py_type}")
            elif issubclass(py_type, str):
                cpp_code.append(f"    msg.{field_name} = d.read_string();")
            elif issubclass(py_type, bool):
                cpp_code.append(f"    msg.{field_name} = d.read_bool();")
            elif issubclass(py_type, int):
                cpp_code.append(f"    msg.{field_name} = d.read_int32();")
            elif issubclass(py_type, float):
                cpp_code.append(f"    msg.{field_name} = d.read_float();")
            elif issubclass(py_type, Enum):
                cpp_code.append(f"    msg.{field_name} = from_string(d.read_string());") # Deserialize enum from its string representation
            elif issubclass(py_type, BaseModel):
                cpp_code.append(f"    deserialize(d, msg.{field_name});")
            else:
                raise TypeError(f"Unsupported Python type for deserialization: {py_type}")
        cpp_code.append("}")
        cpp_code.append("")

        return "\n".join(cpp_code)

    def generate_all_messages(
        self, all_types_to_generate: List[Type[Any]], output_dir: str
    ):
        """
        Generates C++ header and source files for all provided message models and enums.
        """
        base_output_path = Path(output_dir)
        
        # Define the new path for messages within a 'dependencies' subfolder
        messages_output_path = base_output_path / "dependencies"
        messages_output_path.mkdir(parents=True, exist_ok=True) # Ensure the new directory exists

        header_content = []
        source_content = [] # Source file will be mostly empty for inline functions

        header_content.append("#pragma once")
        header_content.append("#include <string>")
        header_content.append("#include <vector>")
        header_content.append("#include <cstdint>") # For int32_t
        header_content.append("#include <stdexcept>") # For from_string error (though we're replacing with abort)
        header_content.append("#include <iostream>") # For std::cerr in abort
        header_content.append("#include <cstdlib>") # For std::abort
        header_content.append("#include \"AludaSerialization.hpp\"")
        header_content.append("")
        header_content.append("namespace AludaMessages {")
        header_content.append("")

        source_content.append("#include \"AludaMessages.hpp\"")
        source_content.append("")
        source_content.append("namespace AludaMessages {")
        source_content.append("")

        # Separate enums and models for ordered generation
        enums_to_generate = [t for t in all_types_to_generate if inspect.isclass(t) and issubclass(t, Enum) and t is not Enum]
        models_to_generate = [t for t in all_types_to_generate if inspect.isclass(t) and issubclass(t, BaseModel) and t is not BaseModel]

        # Generate enums first
        for enum_type in enums_to_generate:
            header_content.append(self._generate_enum_definition(enum_type))

        # Generate models (structs)
        # To handle nested structs, we need to ensure inner structs are defined before outer ones.
        # For now, a simple iterative approach might work for shallow nesting, relying on forward declarations.
        for model_type in models_to_generate:
            header_content.append(self.generate_message_struct(model_type))

        header_content.append("} // namespace AludaMessages")
        source_content.append("} // namespace AludaMessages")

        # Write files to the new 'dependencies' subfolder
        (messages_output_path / "AludaMessages.hpp").write_text("\n".join(header_content))
        (messages_output_path / "AludaMessages.cpp").write_text("\n".join(source_content))
