# src/aluda/codegen/message_generator.py
import inspect
from enum import Enum
from typing import Any, List, Type, Union, get_origin, get_args
from pathlib import Path
from jinja2 import Environment, FileSystemLoader # NEW IMPORT

from pydantic import BaseModel, Field

# NEW IMPORTS for CppPrinter and AST nodes
from aluda.codegen.cpp_printer import CppPrinter
from aluda.transformer.cpp_ast_pydantic import (
    CppType, FunctionDecl, Parameter, CompoundStmt, ExprStmt,
    CallExpr, MemberExpr, Identifier, Literal, BinaryOp, UnaryOp,
    InitializerList, StructDecl, BinaryOpKind, UnaryOpKind, Declaration
)


class MessageGenerator:
    """
    Generates C++ struct definitions from AludaMessage Pydantic models.
    It also generates serialization/deserialization methods for these structs.
    """

    def __init__(self, output_base_dir: str, template_dir: str): # template_dir added
        self.output_base_dir = Path(output_base_dir)
        self.cpp_printer = CppPrinter() # Initialize CppPrinter
        self.template_env = Environment( # Initialize Jinja2 environment
            loader=FileSystemLoader(template_dir), trim_blocks=True, lstrip_blocks=True
        )
        self.messages_hpp_template = self.template_env.get_template("aluda_messages.hpp.j2")
        self.messages_cpp_template = self.template_env.get_template("aluda_messages.cpp.j2")

    def python_type_to_cpp_type(self, py_type: Type[Any]) -> str:
        """Converts a Python type to its corresponding C++ type string."""
        origin = get_origin(py_type)
        args = get_args(py_type)

        if origin is list:
            if not args:
                raise ValueError("List type must have a generic argument (e.g., List[int])")
            return f"std::vector<{self.python_type_to_cpp_type(args[0])}>"
        elif issubclass(py_type, Enum): # Moved Enum check before str
            return py_type.__name__ # Return the C++ enum class name
        elif issubclass(py_type, str):
            return "std::string"
        elif issubclass(py_type, bool):
            return "bool"
        elif issubclass(py_type, int):
            return "int32_t" # Assuming int32_t for general purpose embedded
        elif issubclass(py_type, float):
            return "float"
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
        # FIX: Add 'inline' keyword to prevent multiple definition errors if included in multiple TUs.
        cpp_code.append(f"inline std::string to_string({enum_name} value) {{")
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

    # NEW HELPER METHODS for serialization/deserialization
    def _get_serializer_write_method(self, cpp_type: str) -> str:
        if cpp_type == "float":
            return "write_float"
        elif cpp_type == "int32_t":
            return "write_int32"
        elif cpp_type == "bool":
            return "write_bool"
        elif cpp_type == "std::string":
            return "write_string"
        elif cpp_type.startswith("std::vector<"):
            return "write_vector"
        # For custom types (other AludaMessages structs), use write_custom
        return "write_custom"

    def _get_deserializer_read_method(self, cpp_type: str) -> str:
        if cpp_type == "float":
            return "read_float"
        elif cpp_type == "int32_t":
            return "read_int32"
        elif cpp_type == "bool":
            return "read_bool"
        elif cpp_type == "std::string":
            return "read_string"
        elif cpp_type.startswith("std::vector<"):
            return "read_vector"
        # For custom types (other AludaMessages structs), use read_custom
        return "read_custom"

    def _get_cbor_encode_method(self, cpp_type: str) -> str:
        """Get the appropriate CBOR encoder method for a given C++ type."""
        if cpp_type == "float":
            return "encode_float"
        elif cpp_type == "double":
            return "encode_double"
        elif cpp_type == "int32_t":
            return "encode_int"
        elif cpp_type == "bool":
            return "encode_bool"
        elif cpp_type == "std::string":
            return "encode_string"
        elif cpp_type.startswith("std::vector<"):
            # Extract element type and use appropriate vector encoder
            if "std::vector<float>" in cpp_type:
                return "encode_vector"  # This uses the specialized template method
            elif "std::vector<int32_t>" in cpp_type:
                return "encode_vector"  # This uses the specialized template method
            elif "std::vector<std::string>" in cpp_type:
                return "encode_vector"  # This uses the specialized template method
            else:
                return "encode_custom_vector"
        # For custom types (other AludaMessages structs), use custom encoding
        return "encode_custom"

    def _get_cbor_decode_method(self, cpp_type: str) -> str:
        """Get the appropriate CBOR decoder method for a given C++ type."""
        if cpp_type == "float":
            return "decode_float"
        elif cpp_type == "double":
            return "decode_double"
        elif cpp_type == "int32_t":
            return "decode_int"
        elif cpp_type == "bool":
            return "decode_bool"
        elif cpp_type == "std::string":
            return "decode_string"
        elif cpp_type.startswith("std::vector<"):
            # Extract element type and use appropriate vector decoder
            if "std::vector<float>" in cpp_type:
                return "decode_float_vector"
            elif "std::vector<int32_t>" in cpp_type:
                return "decode_int_vector"  
            elif "std::vector<std::string>" in cpp_type:
                return "decode_string_vector"
            else:
                return "decode_custom_vector"
        # For custom types (other AludaMessages structs), use custom decoding
        return "decode_custom"

    def _generate_cbor_field_decode_switch(self, fields: dict) -> str:
        """Generate C++ switch statement for CBOR field decoding."""
        switch_cases = []
        for field_name, field_type in fields.items():
            py_type = field_type
            cpp_field_type = self.python_type_to_cpp_type(py_type)
            decode_method = self._get_cbor_decode_method(cpp_field_type)
            
            if get_origin(py_type) is list:
                element_py_type = get_args(py_type)[0]
                if issubclass(element_py_type, BaseModel):
                    decode_logic = f"""{{
            size_t array_size = decoder.decode_array_header();
            msg.{field_name}.clear();
            msg.{field_name}.reserve(array_size);
            for (size_t j = 0; j < array_size; ++j) {{
                {self.python_type_to_cpp_type(element_py_type)} item;
                decode_cbor(decoder, item);
                msg.{field_name}.push_back(item);
            }}
        }}"""
                else:
                    # For primitive vector types, use the appropriate method
                    decode_logic = f"msg.{field_name} = decoder.{decode_method}();"
            elif issubclass(py_type, Enum):
                decode_logic = f"msg.{field_name} = from_string(decoder.decode_string());"
            elif issubclass(py_type, BaseModel):
                decode_logic = f"decode_cbor(decoder, msg.{field_name});"
            else:
                decode_logic = f"msg.{field_name} = decoder.{decode_method}();"
                
            switch_cases.append(f"""if (field_name == "{field_name}") {{
            {decode_logic}
        }}""")
        
        # Add catch-all for unknown fields
        if switch_cases:
            switch_cases.append("""{
            decoder.skip_item(); // Skip unknown field
        }""")
            return " else ".join(switch_cases[:-1]) + " else " + switch_cases[-1]
        else:
            return "decoder.skip_item(); // Skip unknown field"

    def generate_message_struct(
        self, message_model: Type[BaseModel], namespace: str = "AludaMessages"
    ) -> tuple[str, str, str, str, str, str, str, str, str]: # Returns (struct_hpp, serialize_decl_hpp, deserialize_decl_hpp, serialize_def_cpp, deserialize_def_cpp, cbor_serialize_decl_hpp, cbor_deserialize_decl_hpp, cbor_serialize_def_cpp, cbor_deserialize_def_cpp)
        struct_name = message_model.__name__
        fields = {}
        for field_name, field_info in message_model.model_fields.items():
            fields[field_name] = field_info.annotation

        # Generate C++ struct definition (AST)
        members = []
        for field_name, field_type in fields.items():
            cpp_type = self.python_type_to_cpp_type(field_type)
            members.append(Declaration(name=field_name, type=CppType(name=cpp_type))) # Changed 'cpp_type' to 'type'

        struct_decl = StructDecl(name=struct_name, fields=members) # Changed 'members' to 'fields'
        struct_hpp_str = self.cpp_printer.generate_code(struct_decl)

        # Generate serialization function (AST)
        serialize_params = [
            Parameter(name="s", type=CppType(name="Aluda::Serialization::Serializer", is_reference=True)),
            Parameter(name="msg", type=CppType(name=struct_name, is_const=True, is_reference=True))
        ]
        serialize_body_stmts = []
        if not message_model.model_fields: # Handle EmptyModel specifically
            serialize_body_stmts.append(ExprStmt(expr=UnaryOp(op=UnaryOpKind.VOID_CAST, operand=Identifier(name="s"))))
            serialize_body_stmts.append(ExprStmt(expr=UnaryOp(op=UnaryOpKind.VOID_CAST, operand=Identifier(name="msg"))))
        else:
            for field_name, field_type in fields.items():
                py_type = field_type # Use py_type for type checking
                cpp_field_type = self.python_type_to_cpp_type(py_type)
                write_method = self._get_serializer_write_method(cpp_field_type)

                if get_origin(py_type) is list: # Check if it's a list (std::vector)
                    element_py_type = get_args(py_type)[0]
                    if issubclass(element_py_type, BaseModel):
                        lambda_body = "serialize(s_inner, item);"
                    elif issubclass(element_py_type, Enum):
                        lambda_body = "s_inner.write_string(to_string(item));"
                    else:
                        # For primitive types in vector, use direct write method
                        primitive_write_method = self._get_serializer_write_method(self.python_type_to_cpp_type(element_py_type))
                        lambda_body = f"s_inner.{primitive_write_method}(item);"

                    serialize_body_stmts.append(
                        ExprStmt(
                            expr=CallExpr(
                                callee=MemberExpr(object=Identifier(name="s"), member=write_method),
                                arguments=[
                                    MemberExpr(object=Identifier(name="msg"), member=field_name),
                                    Literal(value=f"[](Aluda::Serialization::Serializer& s_inner, const auto& item) {{ {lambda_body} }}", literal_type="raw_expr")
                                ]
                            )
                        )
                    )
                elif issubclass(py_type, Enum):
                    # Enums are serialized as strings
                    serialize_body_stmts.append(
                        ExprStmt(
                            expr=CallExpr(
                                callee=MemberExpr(object=Identifier(name="s"), member="write_string"),
                                arguments=[CallExpr(callee=Identifier(name="to_string"), arguments=[MemberExpr(object=Identifier(name="msg"), member=field_name)])]
                            )
                        )
                    )
                else:
                    serialize_body_stmts.append(
                        ExprStmt(
                            expr=CallExpr(
                                callee=MemberExpr(object=Identifier(name="s"), member=write_method),
                                arguments=[MemberExpr(object=Identifier(name="msg"), member=field_name)]
                            )
                        )
                    )
        
        # Serialization function declaration (for HPP)
        serialize_func_decl_hpp = FunctionDecl(
            name="serialize",
            return_type=CppType(name="void"),
            parameters=serialize_params,
            body=None, # No body for declaration
            is_inline=True # Mark as inline
        )
        serialize_decl_hpp_str = self.cpp_printer.generate_function_declaration(serialize_func_decl_hpp)

        # Serialization function definition (for CPP)
        serialize_func_def_cpp = FunctionDecl(
            name="serialize",
            return_type=CppType(name="void"),
            parameters=serialize_params,
            body=CompoundStmt(body=serialize_body_stmts),
            is_inline=True # Mark as inline
        )
        serialize_def_cpp_str = self.cpp_printer.generate_code(serialize_func_def_cpp)

        # Generate deserialization function (AST)
        deserialize_params = [
            Parameter(name="d", type=CppType(name="Aluda::Serialization::Deserializer", is_reference=True)),
            Parameter(name="msg", type=CppType(name=struct_name, is_reference=True))
        ]
        deserialize_body_stmts = []
        if not message_model.model_fields: # Handle EmptyModel specifically
            deserialize_body_stmts.append(ExprStmt(expr=UnaryOp(op=UnaryOpKind.VOID_CAST, operand=Identifier(name="d"))))
            deserialize_body_stmts.append(ExprStmt(expr=UnaryOp(op=UnaryOpKind.VOID_CAST, operand=Identifier(name="msg"))))
        else:
            for field_name, field_type in fields.items():
                py_type = field_type # Use py_type for type checking
                cpp_field_type = self.python_type_to_cpp_type(py_type)
                read_method = self._get_deserializer_read_method(cpp_field_type)

                if get_origin(py_type) is list: # Check if it's a list (std::vector)
                    element_py_type = get_args(py_type)[0]
                    if issubclass(element_py_type, BaseModel):
                        lambda_body = "deserialize(d_inner, item);"
                    elif issubclass(element_py_type, Enum):
                        lambda_body = "item = from_string(d_inner.read_string());"
                    else:
                        # For primitive types in vector, use direct read method
                        primitive_read_method = self._get_deserializer_read_method(self.python_type_to_cpp_type(element_py_type))
                        lambda_body = f"item = d_inner.{primitive_read_method}();"

                    deserialize_body_stmts.append(
                        ExprStmt(
                            expr=CallExpr(
                                callee=MemberExpr(object=Identifier(name="d"), member=read_method),
                                arguments=[
                                    MemberExpr(object=Identifier(name="msg"), member=field_name),
                                    Literal(value=f"[](Aluda::Serialization::Deserializer& d_inner, auto& item) {{ {lambda_body} }}", literal_type="raw_expr")
                                ]
                            )
                        )
                    )
                elif issubclass(py_type, Enum):
                    # Enums are deserialized from strings
                    deserialize_body_stmts.append(
                        ExprStmt(
                            expr=BinaryOp(
                                left=MemberExpr(object=Identifier(name="msg"), member=field_name),
                                op=BinaryOpKind.ASSIGN,
                                right=CallExpr(callee=Identifier(name="from_string"), arguments=[CallExpr(callee=MemberExpr(object=Identifier(name="d"), member="read_string"), arguments=[])])
                            )
                        )
                    )
                else:
                    deserialize_body_stmts.append(
                        ExprStmt(
                            expr=BinaryOp(
                                left=MemberExpr(object=Identifier(name="msg"), member=field_name),
                                op=BinaryOpKind.ASSIGN,
                                right=CallExpr(callee=MemberExpr(object=Identifier(name="d"), member=read_method), arguments=[])
                            )
                        )
                    )
        
        # Deserialization function declaration (for HPP)
        deserialize_func_decl_hpp = FunctionDecl(
            name="deserialize",
            return_type=CppType(name="void"),
            parameters=deserialize_params,
            body=None, # No body for declaration
            is_inline=True # Mark as inline
        )
        deserialize_decl_hpp_str = self.cpp_printer.generate_function_declaration(deserialize_func_decl_hpp)

        # Deserialization function definition (for CPP)
        deserialize_func_def_cpp = FunctionDecl(
            name="deserialize",
            return_type=CppType(name="void"),
            parameters=deserialize_params,
            body=CompoundStmt(body=deserialize_body_stmts),
            is_inline=True # Mark as inline
        )
        deserialize_def_cpp_str = self.cpp_printer.generate_code(deserialize_func_def_cpp)

        # Generate CBOR serialization function
        cbor_serialize_params = [
            Parameter(name="encoder", type=CppType(name="Aluda::CborSupport::CborEncoder", is_reference=True)),
            Parameter(name="msg", type=CppType(name=struct_name, is_const=True, is_reference=True))
        ]
        cbor_serialize_body_stmts = []
        if not message_model.model_fields: # Handle EmptyModel specifically
            cbor_serialize_body_stmts.append(ExprStmt(expr=UnaryOp(op=UnaryOpKind.VOID_CAST, operand=Identifier(name="encoder"))))
            cbor_serialize_body_stmts.append(ExprStmt(expr=UnaryOp(op=UnaryOpKind.VOID_CAST, operand=Identifier(name="msg"))))
            # For empty structs, encode an empty map
            cbor_serialize_body_stmts.append(
                ExprStmt(
                    expr=CallExpr(
                        callee=MemberExpr(object=Identifier(name="encoder"), member="encode_map_header"),
                        arguments=[Literal(value="0", literal_type="int")]
                    )
                )
            )
        else:
            # Encode as CBOR map with field count
            field_count = len(message_model.model_fields)
            cbor_serialize_body_stmts.append(
                ExprStmt(
                    expr=CallExpr(
                        callee=MemberExpr(object=Identifier(name="encoder"), member="encode_map_header"),
                        arguments=[Literal(value=str(field_count), literal_type="int")]
                    )
                )
            )
            
            for field_name, field_type in fields.items():
                py_type = field_type
                cpp_field_type = self.python_type_to_cpp_type(py_type)
                encode_method = self._get_cbor_encode_method(cpp_field_type)

                # Encode field name as key
                cbor_serialize_body_stmts.append(
                    ExprStmt(
                        expr=CallExpr(
                            callee=MemberExpr(object=Identifier(name="encoder"), member="encode_string"),
                            arguments=[Literal(value=f'"{field_name}"', literal_type="str")]
                        )
                    )
                )
                
                # Encode field value
                if get_origin(py_type) is list: # Check if it's a list (std::vector)
                    element_py_type = get_args(py_type)[0]
                    if issubclass(element_py_type, BaseModel):
                        # For vectors of custom types, encode array header then serialize each element
                        cbor_serialize_body_stmts.append(
                            ExprStmt(
                                expr=CallExpr(
                                    callee=MemberExpr(object=Identifier(name="encoder"), member="encode_array_header"),
                                    arguments=[CallExpr(callee=MemberExpr(object=MemberExpr(object=Identifier(name="msg"), member=field_name), member="size"), arguments=[])]
                                )
                            )
                        )
                        # Use range-based for loop to encode each element
                        cbor_serialize_body_stmts.append(
                            ExprStmt(
                                expr=Literal(value=f"for (const auto& item : msg.{field_name}) {{ encode_cbor(encoder, item); }}", literal_type="raw_expr")
                            )
                        )
                    else:
                        # For vectors of primitive types, use built-in vector encoding
                        cbor_serialize_body_stmts.append(
                            ExprStmt(
                                expr=CallExpr(
                                    callee=MemberExpr(object=Identifier(name="encoder"), member=encode_method),
                                    arguments=[MemberExpr(object=Identifier(name="msg"), member=field_name)]
                                )
                            )
                        )
                elif issubclass(py_type, Enum):
                    # Enums are encoded as strings
                    cbor_serialize_body_stmts.append(
                        ExprStmt(
                            expr=CallExpr(
                                callee=MemberExpr(object=Identifier(name="encoder"), member="encode_string"),
                                arguments=[CallExpr(callee=Identifier(name="to_string"), arguments=[MemberExpr(object=Identifier(name="msg"), member=field_name)])]
                            )
                        )
                    )
                elif issubclass(py_type, BaseModel):
                    # For custom message types, call recursive encoding
                    cbor_serialize_body_stmts.append(
                        ExprStmt(
                            expr=CallExpr(
                                callee=Identifier(name="encode_cbor"),
                                arguments=[Identifier(name="encoder"), MemberExpr(object=Identifier(name="msg"), member=field_name)]
                            )
                        )
                    )
                else:
                    cbor_serialize_body_stmts.append(
                        ExprStmt(
                            expr=CallExpr(
                                callee=MemberExpr(object=Identifier(name="encoder"), member=encode_method),
                                arguments=[MemberExpr(object=Identifier(name="msg"), member=field_name)]
                            )
                        )
                    )

        # CBOR serialization function declaration (for HPP)
        cbor_serialize_func_decl_hpp = FunctionDecl(
            name="encode_cbor",
            return_type=CppType(name="void"),
            parameters=cbor_serialize_params,
            body=None, # No body for declaration
            is_inline=True # Mark as inline
        )
        cbor_serialize_decl_hpp_str = self.cpp_printer.generate_function_declaration(cbor_serialize_func_decl_hpp)

        # CBOR serialization function definition (for CPP)
        cbor_serialize_func_def_cpp = FunctionDecl(
            name="encode_cbor",
            return_type=CppType(name="void"),
            parameters=cbor_serialize_params,
            body=CompoundStmt(body=cbor_serialize_body_stmts),
            is_inline=True # Mark as inline
        )
        cbor_serialize_def_cpp_str = self.cpp_printer.generate_code(cbor_serialize_func_def_cpp)

        # Generate CBOR deserialization function
        cbor_deserialize_params = [
            Parameter(name="decoder", type=CppType(name="Aluda::CborSupport::CborDecoder", is_reference=True)),
            Parameter(name="msg", type=CppType(name=struct_name, is_reference=True))
        ]
        cbor_deserialize_body_stmts = []
        if not message_model.model_fields: # Handle EmptyModel specifically
            cbor_deserialize_body_stmts.append(ExprStmt(expr=UnaryOp(op=UnaryOpKind.VOID_CAST, operand=Identifier(name="decoder"))))
            cbor_deserialize_body_stmts.append(ExprStmt(expr=UnaryOp(op=UnaryOpKind.VOID_CAST, operand=Identifier(name="msg"))))
            # For empty structs, just decode the empty map header
            cbor_deserialize_body_stmts.append(
                ExprStmt(
                    expr=CallExpr(
                        callee=MemberExpr(object=Identifier(name="decoder"), member="decode_map_header"),
                        arguments=[]
                    )
                )
            )
        else:
            # Decode CBOR map header
            cbor_deserialize_body_stmts.append(
                ExprStmt(
                    expr=Literal(
                        value="size_t field_count = decoder.decode_map_header();",
                        literal_type="raw_expr"
                    )
                )
            )
            
            # Use a loop to read key-value pairs
            cbor_deserialize_body_stmts.append(
                ExprStmt(
                    expr=Literal(
                        value=f"""for (size_t i = 0; i < field_count; ++i) {{
        std::string field_name = decoder.decode_string();
        {self._generate_cbor_field_decode_switch(fields)}
    }}""",
                        literal_type="raw_expr"
                    )
                )
            )

        # CBOR deserialization function declaration (for HPP)
        cbor_deserialize_func_decl_hpp = FunctionDecl(
            name="decode_cbor",
            return_type=CppType(name="void"),
            parameters=cbor_deserialize_params,
            body=None, # No body for declaration
            is_inline=True # Mark as inline
        )
        cbor_deserialize_decl_hpp_str = self.cpp_printer.generate_function_declaration(cbor_deserialize_func_decl_hpp)

        # CBOR deserialization function definition (for CPP)
        cbor_deserialize_func_def_cpp = FunctionDecl(
            name="decode_cbor",
            return_type=CppType(name="void"),
            parameters=cbor_deserialize_params,
            body=CompoundStmt(body=cbor_deserialize_body_stmts),
            is_inline=True # Mark as inline
        )
        cbor_deserialize_def_cpp_str = self.cpp_printer.generate_code(cbor_deserialize_func_def_cpp)

        return (struct_hpp_str,
                serialize_decl_hpp_str, deserialize_decl_hpp_str,
                serialize_def_cpp_str, deserialize_def_cpp_str,
                cbor_serialize_decl_hpp_str, cbor_deserialize_decl_hpp_str,
                cbor_serialize_def_cpp_str, cbor_deserialize_def_cpp_str)

    def generate_all_messages(self, all_types_to_generate: List[Type[Any]], output_dir: str):
        """
        Generates C++ header and source files for all provided message models and enums.
        """
        base_output_path = Path(output_dir)
        
        # Define the new path for messages within a 'dependencies' subfolder
        messages_output_path = base_output_path / "dependencies"
        messages_output_path.mkdir(parents=True, exist_ok=True) # Ensure the new directory exists

        all_enum_definitions = []
        all_struct_definitions = []
        all_message_names = [] # For struct forward declarations
        all_serialize_declarations = [] # For serialize/deserialize function forward declarations
        all_deserialize_declarations = []
        all_serialization_implementations = []
        all_deserialization_implementations = []
        all_cbor_serialize_declarations = []
        all_cbor_deserialize_declarations = []
        all_cbor_serialization_implementations = []
        all_cbor_deserialization_implementations = []

        # Separate enums and models for ordered generation
        enums_to_generate = [t for t in all_types_to_generate if inspect.isclass(t) and issubclass(t, Enum) and t is not Enum]
        models_to_generate = [t for t in all_types_to_generate if inspect.isclass(t) and issubclass(t, BaseModel) and t is not BaseModel]

        # Generate enums first
        for enum_type in enums_to_generate:
            all_enum_definitions.append(self._generate_enum_definition(enum_type))

        # Generate models (structs)
        for model_type in models_to_generate:
            (struct_hpp,
             serialize_decl_hpp, deserialize_decl_hpp,
             serialize_def_cpp, deserialize_def_cpp,
             cbor_serialize_decl_hpp, cbor_deserialize_decl_hpp,
             cbor_serialize_def_cpp, cbor_deserialize_def_cpp) = self.generate_message_struct(model_type)
            
            all_struct_definitions.append(struct_hpp)
            all_message_names.append(model_type.__name__) # For struct forward declarations
            all_serialize_declarations.append(serialize_decl_hpp)
            all_deserialize_declarations.append(deserialize_decl_hpp)
            all_serialization_implementations.append(serialize_def_cpp)
            all_deserialization_implementations.append(deserialize_def_cpp)
            all_cbor_serialize_declarations.append(cbor_serialize_decl_hpp)
            all_cbor_deserialize_declarations.append(cbor_deserialize_decl_hpp)
            all_cbor_serialization_implementations.append(cbor_serialize_def_cpp)
            all_cbor_deserialization_implementations.append(cbor_deserialize_def_cpp)
            
        # Render the combined header file
        hpp_content = self.messages_hpp_template.render(
            enum_definitions=all_enum_definitions,
            struct_definitions=all_struct_definitions,
            message_names=all_message_names, # For struct forward declarations
            serialize_declarations=all_serialize_declarations,
            deserialize_declarations=all_deserialize_declarations,
            cbor_serialize_declarations=all_cbor_serialize_declarations,
            cbor_deserialize_declarations=all_cbor_deserialize_declarations
        )
        (messages_output_path / "AludaMessages.hpp").write_text(hpp_content)
        print(f"Generated AludaMessages.hpp in {messages_output_path}")

        # Render the combined source file
        cpp_content = self.messages_cpp_template.render(
            serialization_implementations=all_serialization_implementations,
            deserialization_implementations=all_deserialization_implementations,
            cbor_serialization_implementations=all_cbor_serialization_implementations,
            cbor_deserialization_implementations=all_cbor_deserialization_implementations
        )
        (messages_output_path / "AludaMessages.cpp").write_text(cpp_content)
        print(f"Generated AludaMessages.cpp in {messages_output_path}")
