from pydantic import BaseModel, Field, model_validator # Ensure model_validator is imported
from typing import List, Optional, Union, Any # Ensure Optional and Any are imported
from enum import Enum


class CppType(BaseModel):
    """Representation of a C++ type."""

    name: str  # e.g., "int", "std::string", "MyStruct"
    is_const: bool = False
    is_reference: bool = False
    is_pointer: bool = False
    is_array: bool = False
    array_size: Optional[str] = (
        None  # E.g., "10" for int arr[10], or None for dynamic array
    )
    template_args: List["CppType"] = Field(default_factory=list)  # For std::vector<int>

    def __str__(self) -> str:
        # String representation for C++ code generation
        result = self.name

        # Add template arguments if any (e.g., std::vector<int>)
        if self.template_args:
            args = ", ".join(str(arg) for arg in self.template_args)
            result += f"<{args}>"

        # Add const qualifier
        if self.is_const:
            result = f"const {result}"

        # Add pointer/reference
        if self.is_pointer:
            result += "*"
        if self.is_reference:
            result += "&"

        # Add array notation
        if self.is_array:
            if self.array_size:
                result += f"[{self.array_size}]"
            else:
                result += (
                    "[]"  # For dynamic arrays in C++ or when size is not known/fixed
                )

        return result


class BinaryOpKind(str, Enum):
    """Enumeration of binary operation types."""

    ADD = "+"
    SUBTRACT = "-"
    MULTIPLY = "*"
    DIVIDE = "/"
    MODULO = "%"
    BITWISE_AND = "&"
    BITWISE_OR = "|"
    BITWISE_XOR = "^"
    LOGICAL_AND = "&&"
    LOGICAL_OR = "||"
    EQUALITY = "=="
    INEQUALITY = "!="
    LESS_THAN = "<"
    LESS_EQUAL = "<="
    GREATER_THAN = ">"
    GREATER_EQUAL = ">="
    ASSIGN = "=" # Renamed from ASSIGNMENT to match common C++ usage
    ADD_ASSIGN = "+="
    SUBTRACT_ASSIGN = "-="
    MULTIPLY_ASSIGN = "*="
    DIVIDE_ASSIGN = "/="
    MODULO_ASSIGN = "%="
    BITWISE_AND_ASSIGN = "&="
    BITWISE_OR_ASSIGN = "|="
    BITWISE_XOR_ASSIGN = "^="
    LEFT_SHIFT = "<<"
    RIGHT_SHIFT = ">>"
    LEFT_SHIFT_ASSIGN = "<<="
    RIGHT_SHIFT_ASSIGN = ">>="


class UnaryOpKind(str, Enum):
    """Enumeration of unary operation types."""

    PLUS = "+"
    MINUS = "-"
    NOT = "!"
    BITWISE_NOT = "~"
    PRE_INCREMENT = "++"  # ++x
    PRE_DECREMENT = "--"  # --x
    POST_INCREMENT = "++"  # x++ (operator is after operand)
    POST_DECREMENT = "--"  # x-- (operator is after operand)
    ADDRESS_OF = "&"
    DEREFERENCE = "*"
    VOID_CAST = "(void)" # Added for (void) variable;


class Expr(BaseModel):
    """Base class for all expressions."""

    pass


class Identifier(Expr):
    """An identifier expression (variable name, function name, etc.)."""

    name: str


class Literal(Expr):
    """A literal value (number, string, etc.)."""

    value: str
    literal_type: Optional[str] = (
        None  # Like "int", "float", "string", "bool", "nullptr_t"
    )


class BinaryOp(Expr):
    """A binary operation expression."""

    op: BinaryOpKind
    left: Expr
    right: Expr


class UnaryOp(Expr):
    """A unary operation expression."""

    op: UnaryOpKind
    operand: Expr
    is_postfix: bool = (
        False  # Whether the operator is applied after the operand (x++) or before (++x)
    )


class CallExpr(Expr):
    """A function call expression."""

    callee: Expr  # Usually an Identifier, but could be more complex (e.g., MemberExpr)
    arguments: List[Expr] = Field(default_factory=list)


class MemberExpr(Expr):
    """A member access expression like a.b or a->b or a[index]."""

    object: Expr
    member: Optional[str] = None  # Optional: used for obj.member or obj->member
    is_arrow: bool = False        # True for -> access, False for . access
    is_array_access: bool = False # True for obj[index] access
    index: Optional[Expr] = None  # Optional: used for obj[index]

    @model_validator(mode="after")
    def check_member_or_index_logic(self) -> "MemberExpr":
        if self.is_array_access:
            if self.index is None:
                raise ValueError("index must be provided for array access (e.g., obj[index])")
            if self.member is not None:
                # Member field should not be used for array access.
                # If it was somehow populated, it might be an error or old pattern.
                # For now, we'll raise if it's set, to catch unexpected states.
                # Alternatively, one could clear it: self.member = None
                raise ValueError("member field must not be provided for array access")
        else:  # Dot or arrow member access (obj.member or obj->member)
            if self.member is None:
                raise ValueError("member must be provided for attribute access (e.g., obj.member or obj->member)")
            if self.index is not None:
                raise ValueError("index field must not be provided for attribute access")
        return self


class InitializerList(Expr):
    """An initializer list like {1, 2, 3}."""

    elements: List[Expr] = Field(default_factory=list)
    # The type of the initializer list context (e.g. `std::vector<int>{1, 2, 3}`)
    context_type: Optional[CppType] = None


class TupleExpr(Expr):
    """A tuple expression like (x, y)."""

    elements: List[Expr] = Field(default_factory=list)


class Stmt(BaseModel):
    """Base class for all statements."""

    pass


class ExprStmt(Stmt):
    """An expression statement."""

    expr: Expr


class CompoundStmt(Stmt):
    """A compound statement (block)."""

    body: List[Stmt] = Field(default_factory=list)


class DeclStmt(Stmt):
    """A declaration statement."""

    decl: "Declaration"


class IfStmt(Stmt):
    """An if statement."""

    condition: Expr
    then_branch: Stmt  # Must be a CompoundStmt or another Stmt
    else_branch: Optional[Stmt] = None  # Can be an IfStmt (elif) or CompoundStmt


class ForStmt(Stmt):
    """A for loop statement."""

    init: Optional[Union[Expr, "Declaration"]] = (
        None  # init can be an expression or a declaration
    )
    condition: Optional[Expr] = None
    increment: Optional[Expr] = None
    body: Stmt  # Must be a CompoundStmt or another Stmt


class WhileStmt(Stmt):
    """A while loop statement."""

    condition: Expr
    body: Stmt  # Must be a CompoundStmt or another Stmt


class DoStmt(Stmt):
    """A do-while loop statement."""

    body: Stmt
    condition: Expr


class ReturnStmt(Stmt):
    """A return statement."""

    value: Optional[Expr] = None


class BreakStmt(Stmt):
    """A break statement."""

    pass


class ContinueStmt(Stmt):
    """A continue statement."""

    pass


class Declaration(BaseModel):
    """A variable or function declaration."""

    name: str
    type: CppType
    init: Optional[Expr] = None  # Initial value if any


class Parameter(BaseModel):
    """A function parameter."""

    name: str
    type: CppType
    default_value: Optional[Expr] = None


class FunctionDecl(BaseModel):
    """A function declaration."""

    name: str
    return_type: CppType
    parameters: List[Parameter] = Field(default_factory=list)
    is_const: bool = False
    is_virtual: bool = False
    is_static: bool = False
    is_inline: bool = False
    body: Optional[CompoundStmt] = (
        None  # None if this is just a declaration (e.g., in a header)
    )


class StructDecl(BaseModel):
    """A struct declaration."""

    name: str
    fields: List[Declaration] = Field(default_factory=list)
    methods: List[FunctionDecl] = Field(default_factory=list)
    bases: List[CppType] = Field(
        default_factory=list
    )  # Base classes specified with their type


class ClassDecl(StructDecl):
    """A class declaration, which extends StructDecl with additional features like access specifiers."""

    # This class extends struct with access specifiers, for MVP we can use StructDecl base for simplicity
    pass


class IncludeDirective(BaseModel):
    """An #include directive."""

    filename: str  # e.g., "iostream" or "my_header.h"
    is_system_include: bool  # True for <filename>, False for "filename"


class TranslationUnit(BaseModel):
    """Represents a C++ translation unit (equivalent to a .cpp or .h file)."""

    includes: List[IncludeDirective] = []  # Added includes field
    declarations: List[Union[FunctionDecl, ClassDecl, StructDecl, Declaration]] = (
        []
    )  # Added StructDecl and Declaration
