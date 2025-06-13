from aluda.transformer.cpp_ast_pydantic import (
    TranslationUnit,
    IncludeDirective,
    FunctionDecl,
    StructDecl,
    Declaration,
    Parameter,
    CompoundStmt,
    ExprStmt,
    IfStmt,
    ForStmt,
    WhileStmt,
    ReturnStmt,
    BreakStmt,
    ContinueStmt,
    CallExpr,
    Identifier,
    Literal,
    BinaryOp,
    UnaryOp,
    MemberExpr,
    InitializerList,
    TupleExpr,
    CppType,
    Expr,
    Stmt,
    DeclStmt,
    UnaryOpKind, # Import UnaryOpKind
)
from typing import Union, List, Optional


class CppPrinter:
    def __init__(self, indent_level: int = 0, indent_char: str = "    "):
        self.indent_level = indent_level
        self.indent_char = indent_char
        self.output_buffer: List[str] = []

    def _indent(self) -> str:
        return self.indent_char * self.indent_level

    def _add_line(self, line: str = ""):
        self.output_buffer.append(f"{self._indent()}{line}")

    def _visit(
        self,
        node: Union[
            Expr, Stmt, Declaration, FunctionDecl, StructDecl, IncludeDirective, CppType
        ],
    ) -> str:
        """Dispatches to the appropriate visit method."""
        if isinstance(node, TranslationUnit):
            return self.visit_TranslationUnit(node)
        elif isinstance(node, IncludeDirective):
            return self.visit_IncludeDirective(node)
        elif isinstance(node, FunctionDecl):
            # When _visit is called internally, it's usually for the body,
            # so we don't pass class_name here. The top-level call to generate_code
            # or visit_FunctionDecl directly should handle class_name.
            return self.visit_FunctionDecl(node)
        elif isinstance(node, StructDecl):
            return self.visit_StructDecl(node)
        elif isinstance(node, Declaration):
            return self.visit_Declaration(node)
        elif isinstance(node, Parameter):
            return self.visit_Parameter(node)
        elif isinstance(node, DeclStmt):
            return self.visit_DeclStmt(node)
        elif isinstance(node, CompoundStmt):
            return self.visit_CompoundStmt(node)
        elif isinstance(node, ExprStmt):
            return self.visit_ExprStmt(node)
        elif isinstance(node, IfStmt):
            return self.visit_IfStmt(node)
        elif isinstance(node, ForStmt):
            return self.visit_ForStmt(node)
        elif isinstance(node, WhileStmt):
            return self.visit_WhileStmt(node)
        elif isinstance(node, ReturnStmt):
            return self.visit_ReturnStmt(node)
        elif isinstance(node, BreakStmt):
            return self.visit_BreakStmt(node)
        elif isinstance(node, ContinueStmt):
            return self.visit_ContinueStmt(node)
        elif isinstance(node, CallExpr):
            return self.visit_CallExpr(node)
        elif isinstance(node, Identifier):
            return self.visit_Identifier(node)
        elif isinstance(node, Literal):
            return self.visit_Literal(node)
        elif isinstance(node, BinaryOp):
            return self.visit_BinaryOp(node)
        elif isinstance(node, UnaryOp):
            return self.visit_UnaryOp(node)
        elif isinstance(node, MemberExpr):
            return self.visit_MemberExpr(node)
        elif isinstance(node, InitializerList):
            return self.visit_InitializerList(node)
        elif isinstance(node, CppType):
            return str(node)  # Use the __str__ method of CppType
        elif isinstance(node, TupleExpr):
            return self.visit_TupleExpr(node)
        else:
            raise TypeError(f"Unknown AST node type: {type(node).__name__}")

    def visit_TranslationUnit(self, node: TranslationUnit) -> str:
        self.output_buffer = []  # Reset buffer

        for include_directive in node.includes:
            self._add_line(self._visit(include_directive))
        self._add_line()  # Empty line after includes

        for declaration in node.declarations:
            # Handles top-level declarations like functions and structs
            self._add_line(self._visit(declaration))
            self._add_line()  # Newline after each top-level declaration

        return "\n".join(self.output_buffer)

    def visit_IncludeDirective(self, node: IncludeDirective) -> str:
        if node.is_system_include:
            return f"#include <{node.filename}>"
        else:
            return f'#include "{node.filename}"'

    def visit_FunctionDecl(self, node: FunctionDecl, class_name: Optional[str] = None) -> str:
        """
        Visits a FunctionDecl node to generate its definition.
        Optionally prefixes the function name with a class_name for member functions.
        """
        params = ", ".join(self._visit(p) for p in node.parameters)
        
        # Handle static member function definition: only one class qualification
        # The template explicitly adds 'static' for declarations.
        # For definitions, we only add the class_name qualification.
        # The 'static' keyword should not be printed here again if it's a definition.
        func_name_full = f"{class_name}::{node.name}" if class_name else node.name

        func_sig = f"{self._visit(node.return_type)} {func_name_full}({params})"
        if node.is_const:
            func_sig += " const"
        if node.body:
            return func_sig + " " + self._visit(node.body)
        else:
            # This case should ideally not be hit when generating definitions
            # as definitions should always have a body.
            return func_sig + ";"

    def generate_function_declaration(self, node: FunctionDecl, class_name: Optional[str] = None) -> str:
        """
        Generates only the declaration of a FunctionDecl node.
        Optionally prefixes the function name with a class_name for member functions.
        """
        params = ", ".join(self._visit(p) for p in node.parameters)
        func_name_full = f"{class_name}::{node.name}" if class_name else node.name
        func_sig = f"{'static ' if node.is_static else ''}{self._visit(node.return_type)} {func_name_full}({params})"
        if node.is_const:
            func_sig += " const"
        return func_sig + ";"

    def visit_StructDecl(self, node: StructDecl) -> str:
        bases = ""
        if node.bases:
            bases = " : public " + ", public ".join(self._visit(b) for b in node.bases)
        self._add_line(f"struct {node.name}{bases} {{")
        self.indent_level += 1
        for field in node.fields:
            self._add_line(self._visit(field) + ";")
        for method in node.methods:
            self._add_line(self._visit(method))
        self.indent_level -= 1
        self._add_line("};")
        return ""  # Handled by _add_line calls

    def visit_Declaration(self, node: Declaration) -> str:
        decl_str = f"{self._visit(node.type)} {node.name}"
        if node.init:
            decl_str += f" = {self._visit(node.init)}"
        return decl_str

    def visit_Parameter(self, node: Parameter) -> str:
        param_str = f"{self._visit(node.type)} {node.name}"
        if node.default_value:
            param_str += f" = {self._visit(node.default_value)}"
        return param_str

    def visit_CompoundStmt(self, node: CompoundStmt) -> str:
        block_str = "{\n"
        self.indent_level += 1
        for stmt in node.body:
            if isinstance(stmt, str):  # Handle raw string comments
                block_str += f"{self._indent()}{stmt}\n"
            else:
                stmt_output = self._visit(stmt)
                if stmt_output:
                    lines = stmt_output.split("\n")
                    for line in lines:
                        if line.strip():  # Avoid extra indentation for empty lines
                            block_str += f"{self._indent()}{line}\n"
        self.indent_level -= 1
        block_str += self._indent() + "}"
        return block_str

    def visit_ExprStmt(self, node: ExprStmt) -> str:
        return self._visit(node.expr) + ";"

    def visit_IfStmt(self, node: IfStmt) -> str:
        cond_str = self._visit(node.condition)
        then_str = self._visit(node.then_branch)
        if_str = f"if ({cond_str}) {then_str}"
        if node.else_branch:
            else_str = self._visit(node.else_branch)
            if_str += f" else {else_str}"
        return if_str

    def visit_ForStmt(self, node: ForStmt) -> str:
        init_str = self._visit(node.init) if node.init else ""
        condition_str = self._visit(node.condition) if node.condition else ""
        increment_str = self._visit(node.increment) if node.increment else ""
        body_str = self._visit(node.body)
        return f"for ({init_str}; {condition_str}; {increment_str}) {body_str}"

    def visit_WhileStmt(self, node: WhileStmt) -> str:
        cond_str = self._visit(node.condition)
        body_str = self._visit(node.body)
        return f"while ({cond_str}) {body_str}"

    def visit_ReturnStmt(self, node: ReturnStmt) -> str:
        if node.value:
            return f"return {self._visit(node.value)};"
        return "return;"

    def visit_BreakStmt(self, node: BreakStmt) -> str:
        return "break;"

    def visit_ContinueStmt(self, node: ContinueStmt) -> str:
        return "continue;"

    def visit_CallExpr(self, node: CallExpr) -> str:
        callee_str = self._visit(node.callee)
        args_str = ", ".join(self._visit(arg) for arg in node.arguments)
        return f"{callee_str}({args_str})"

    def visit_Identifier(self, node: Identifier) -> str:
        return node.name

    def visit_Literal(self, node: Literal) -> str:
        if (
            node.literal_type == "raw_expr"
        ):  # For special cases like ternary operator string
            return node.value
        return node.value

    def visit_BinaryOp(self, node: BinaryOp) -> str:
        left_str = self._visit(node.left)
        right_str = self._visit(node.right)
        # Add parentheses for correct operator precedence potentially
        return f"({left_str} {node.op.value} {right_str})"

    def visit_UnaryOp(self, node: UnaryOp) -> str:
        operand_str = self._visit(node.operand)
        if node.is_postfix:
            return f"{operand_str}{node.op.value}" # Correct postfix printing
        return f"{node.op.value}{operand_str}"

    def visit_MemberExpr(self, node: MemberExpr) -> str:
        obj_str = self._visit(node.object)
        op = "->" if node.is_arrow else "."
        
        # Special handling for array-like access (e.g., `items[i]`)
        if node.member.startswith('[') and node.member.endswith(']'):
            return f"{obj_str}{node.member}" # Prints as `obj[index]`
        
        return f"{obj_str}{op}{node.member}"

    def visit_InitializerList(self, node: InitializerList) -> str:
        elements_str = ", ".join(self._visit(elem) for elem in node.elements)
        if node.context_type:
            # E.g., std::vector<int>{1, 2, 3}
            # CppType's __str__ will already add <Type> if templated
            return f"{str(node.context_type)}{{{elements_str}}}"
        return f"{{{elements_str}}}"

    def generate_code(self, node: Union[TranslationUnit, FunctionDecl, CompoundStmt, Stmt, Expr], class_name: Optional[str] = None) -> str:
        """
        Generates C++ code for a given AST node.
        Resets the internal buffer for each call to allow generating code snippets.
        """
        self.output_buffer = [] # Reset buffer for each generation call
        # The _visit method handles the actual recursive traversal and printing
        # Pass class_name if it's a FunctionDecl at the top level
        if isinstance(node, FunctionDecl):
            result = self.visit_FunctionDecl(node, class_name)
        else:
            result = self._visit(node)

        # If the node was a CompoundStmt or similar that uses _add_line,
        # the result of _visit might be empty, and the content is in the buffer.
        # Otherwise, _visit returns the string directly.
        if self.output_buffer:
            return "\n".join(self.output_buffer)
        else:
            return result

    def visit_DeclStmt(self, node: DeclStmt) -> str:
        # Generate code for declaration statement
        return self._visit(node.decl) + ";"

    def visit_TupleExpr(self, node: "TupleExpr") -> str:
        # This should ideally not be called directly for tuple unpacking,
        # as tuple unpacking is handled by visit_Assign.
        # If it's a standalone tuple literal, it might be used for std::make_tuple.
        elements_str = ", ".join(self._visit(elem) for elem in node.elements)
        return f"std::make_tuple({elements_str})"
