# src/aluda/codegen/cpp_printer.py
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
    BinaryOpKind, # Import BinaryOpKind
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
        
        # For definitions, qualify with class_name if provided.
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
        
        FIX: Do not add class_name qualification for declarations *inside* a class.
             The `class_name` parameter here indicates that the declaration is for a member
             function, and thus the qualification is not needed in the header.
        """
        params = ", ".join(self._visit(p) for p in node.parameters)
        
        # If class_name is provided, it means this is a member function declaration
        # within the class scope, so no qualification is needed.
        # Otherwise, it's a global function, so just use node.name.
        # The `is_static` flag is handled by the `static_keyword`.
        func_name_to_declare = node.name 

        static_keyword = "static " if node.is_static else ""
        inline_keyword = "inline " if node.is_inline else ""
        func_sig = f"{static_keyword}{inline_keyword}{self._visit(node.return_type)} {func_name_to_declare}({params})"
        if node.is_const:
            func_sig += " const"
        return func_sig + ";"

    def visit_StructDecl(self, node: StructDecl) -> str:
        # This method is now used to generate the struct definition string directly
        # for inclusion in the Jinja2 template.
        # It should not use _add_line as it's not writing to the main buffer.
        output = []
        bases = ""
        if node.bases:
            bases = " : public " + ", public ".join(str(b) for b in node.bases)
        output.append(f"struct {node.name}{bases} {{")
        
        # Fields
        for field in node.fields:
            output.append(f"    {self.visit_Declaration(field)};")
        
        # Methods (if any, though for messages, they are global serialize/deserialize)
        for method in node.methods:
            # When generating methods inside a struct/class, we use generate_function_declaration
            # without passing class_name, as the qualification is not needed here.
            output.append(f"    {self.generate_function_declaration(method)}")

        output.append("};")
        return "\n".join(output)

    def visit_Declaration(self, node: Declaration) -> str:
        decl_str = f"{self._visit(node.type)} {node.name}"
        if node.init:
            # Special handling for empty initializer lists with 'auto'
            # This is a heuristic to work around limitations in the Python-to-CPP AST transformer
            # which might not provide a specific type for empty lists.
            # The python_to_cpp.py now provides context_type for empty lists,
            # so this specific 'auto' check might become less critical, but keeping it
            # for robustness if 'auto' still appears with empty lists.
            if isinstance(node.init, InitializerList) and not node.init.elements and node.type.name == "auto":
                # If the type is 'auto' and init is an empty InitializerList,
                # assume std::vector<float> as a default.
                decl_str += f" = std::vector<float>{{}}"
            else:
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
            stmt_output = self._visit(stmt)
            if stmt_output:
                lines = stmt_output.split("\n")
                for line in lines:
                    if line.strip():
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
        """
        Visits a ForStmt node. Handles both traditional for loops and range-based for loops.
        """
        body_str = self._visit(node.body)
        
        # Check if it's a range-based for loop (condition and increment are None)
        if node.condition is None and node.increment is None and node.init:
            # The 'init' for a range-based for loop is a Declaration representing the range variable
            # e.g., Declaration(name="pair", type=CppType(name="const auto", is_reference=True), init=dict_obj)
            range_var_decl = node.init
            range_var_type = self._visit(range_var_decl.type) # e.g., "const auto&"
            range_var_name = range_var_decl.name # e.g., "pair"
            collection_expr = self._visit(range_var_decl.init) # e.g., "my_dict"
            
            return f"for ({range_var_type} {range_var_name} : {collection_expr}) {body_str}"
        else:
            # Traditional for loop
            init_str = self._visit(node.init) if node.init else ""
            condition_str = self._visit(node.condition) if node.condition else ""
            increment_str = self._visit(node.increment) if node.increment else ""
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
        if node.literal_type == "raw_expr":
            return node.value
        return node.value

    def visit_BinaryOp(self, node: BinaryOp) -> str:
        left_str = self._visit(node.left)
        right_str = self._visit(node.right)
        
        # Heuristic for signed/unsigned comparison warnings
        # This is a workaround for the transformer not generating size_t for loop indices.
        # A proper fix requires modifying src/aluda/transformer/python_to_cpp.py
        if node.op in [BinaryOpKind.LESS_THAN, BinaryOpKind.LESS_EQUAL, BinaryOpKind.GREATER_THAN, BinaryOpKind.GREATER_EQUAL]: # Corrected enum member names
            # Check if one side is a .size() call and the other is an int32_t
            is_left_size = isinstance(node.left, CallExpr) and isinstance(node.left.callee, MemberExpr) and node.left.callee.member == "size"
            is_right_size = isinstance(node.right, CallExpr) and isinstance(node.right.callee, MemberExpr) and node.right.callee.member == "size"
            
            # This check is simplified and might not cover all cases, but targets the common loop pattern.
            # It assumes the int32_t is on the left.
            # We'll cast the size() result to int32_t for comparison.
            if is_right_size and "int32_t" in left_str: # Crude check for int32_t
                right_str = f"static_cast<int32_t>({right_str})"
            elif is_left_size and "int32_t" in right_str: # Crude check for int32_t
                left_str = f"static_cast<int32_t>({left_str})"

        return f"({left_str} {node.op.value} {right_str})"

    def visit_UnaryOp(self, node: UnaryOp) -> str:
        operand_str = self._visit(node.operand)
        if node.op == UnaryOpKind.VOID_CAST:
            return f"{node.op.value}{operand_str}" # Prints as (void)operand
        if node.is_postfix:
            return f"{operand_str}{node.op.value}" # Correct postfix printing
        return f"{node.op.value}{operand_str}"

    def visit_MemberExpr(self, node: MemberExpr) -> str:
        obj_str = self._visit(node.object)
        op = "->" if node.is_arrow else "."
        
        # Special handling for array-like access (e.g., `items.at(i)`)
        # The transformer now generates `member="at(index)"` for list access
        if node.is_array_access:
            return f"{obj_str}[{self._visit(node.index)}]" # Use _visit for index expression
        elif node.member.startswith('at(') and node.member.endswith(')'):
            return f"{obj_str}.{node.member}" # Prints as `obj.at(index)`
        elif node.member.startswith('[') and node.member.endswith(']'): # For direct array access
            return f"{obj_str}{node.member}"
        
        return f"{obj_str}{op}{node.member}"

    def visit_InitializerList(self, node: InitializerList) -> str:
        elements_str = ", ".join(self._visit(elem) for elem in node.elements)
        # If context_type is provided, it means the type is explicitly known (e.g., std::vector<int>{...})
        if node.context_type:
            return f"{str(node.context_type)}{{{elements_str}}}"
        # If no context_type, just print the brace-enclosed list.
        # The calling context (e.g., visit_Declaration) might add the type.
        return f"{{{elements_str}}}"

    def generate_code(self, node: Union[TranslationUnit, FunctionDecl, CompoundStmt, Stmt, Expr, StructDecl], class_name: Optional[str] = None) -> str:
        """
        Generates C++ code for a given AST node.
        Resets the internal buffer for each call to allow generating code snippets.
        """
        self.output_buffer = []
        if isinstance(node, TranslationUnit):
            result = self.visit_TranslationUnit(node)
        elif isinstance(node, FunctionDecl):
            result = self.visit_FunctionDecl(node, class_name)
        elif isinstance(node, StructDecl): # Handle StructDecl directly for message generation
            result = self.visit_StructDecl(node)
        else:
            result = self._visit(node)

        if self.output_buffer:
            return "\n".join(self.output_buffer)
        else:
            return result

    def visit_DeclStmt(self, node: DeclStmt) -> str:
        return self._visit(node.decl) + ";"

    def visit_TupleExpr(self, node: "TupleExpr") -> str:
        elements_str = ", ".join(self._visit(elem) for elem in node.elements)
        return f"std::make_tuple({elements_str})"
