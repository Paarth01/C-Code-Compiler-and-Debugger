"""
Semantic Analysis Module
========================
Evaluates logical constraints post-syntax framing. Intercepts type violations,
arity mismatches, and undefined closure accesses cleanly before passing validated
execution arrays sequentially onto the Bytecode linking generators.
"""

from exceptions import SemanticError
from ast_nodes import (
    Program, VarDeclaration, Assignment, BinaryOp, UnaryOp, Literal, Identifier, ASTNode,
    Block, IfStatement, WhileStatement, FunctionDeclaration, ReturnStatement, FunctionCall,
    StructDeclaration, StructAccess, ArrayAccess, ForStatement, BreakStatement, ContinueStatement, UpdateExpression
)

def decay(type_str):
    """An array used as a value is a pointer to its first element (INT[] -> INT*)."""
    return type_str[:-2] + '*' if type_str and type_str.endswith('[]') else type_str


def is_string(node):
    return isinstance(node, Literal) and str(node.value).startswith('"')


class SymbolTable:
    """
    Simulates environment encapsulation pushing explicit hierarchical variables arrays.
    """
    def __init__(self, enclosing=None):
        self.symbols = {}
        self.enclosing = enclosing

    def define(self, name: str, type_str: str, line: int):
        if name in self.symbols:
            raise SemanticError(f"Semantic Error at line {line}: Duplicate declaration of variable '{name}'.")
        self.symbols[name] = type_str

    def lookup(self, name: str, line: int) -> str:
        """Trace hierarchies vertically simulating explicit lexical bounding logic contexts."""
        if name in self.symbols:
            return self.symbols[name]
        if self.enclosing is not None:
            return self.enclosing.lookup(name, line)
        raise SemanticError(f"Semantic Error at line {line}: Undeclared variable '{name}'.")


class SemanticAnalyzer:
    """
    Pass evaluates strict explicit architectural definitions guarding executing traces safely.
    """
    def __init__(self):
        self.current_scope = SymbolTable()
        self.functions = {} # Maps signature mappings: name -> {'rTYPE': 'INT', 'params_len': int}
        self.structs = {} # name -> {'fields': {'x': {'type':'INT', 'offset': 0}}, 'size': 1}

    def analyze(self, node: ASTNode):
        method_name = 'visit_' + type(node).__name__
        visitor = getattr(self, method_name, self.generic_visit)
        return visitor(node)

    def generic_visit(self, node: ASTNode):
        raise Exception(f"No visit_{type(node).__name__} registered in SemanticAnalyzer.")

    # --- Evaluated Trees ---

    def visit_Program(self, node: Program):
        for stmt in node.statements:
            self.analyze(stmt)
        return node 

    def visit_Block(self, node: Block):
        previous_scope = self.current_scope
        # Shadow internal logical parameters locally cleanly!
        self.current_scope = SymbolTable(enclosing=previous_scope)
        for stmt in node.statements:
            self.analyze(stmt)
        self.current_scope = previous_scope # Pop natively

    def visit_IfStatement(self, node: IfStatement):
        self.analyze(node.condition)
        self.analyze(node.then_branch)
        if node.else_branch:
            self.analyze(node.else_branch)

    def visit_WhileStatement(self, node: WhileStatement):
        self.analyze(node.condition)
        self.analyze(node.body)

    def visit_ForStatement(self, node: ForStatement):
        previous_scope = self.current_scope
        self.current_scope = SymbolTable(enclosing=previous_scope)  # `for (int i ...)`: i ends with the loop
        if node.init:
            self.analyze(node.init)
        if node.condition:
            self.analyze(node.condition)
        if node.update:
            self.analyze(node.update)
        self.analyze(node.body)
        self.current_scope = previous_scope

    def visit_BreakStatement(self, node: BreakStatement):
        pass

    def visit_ContinueStatement(self, node: ContinueStatement):
        pass

    def visit_UpdateExpression(self, node: UpdateExpression):
        var_type = self.analyze(node.target)
        return var_type

    # --- Functional Routines ---

    def visit_FunctionDeclaration(self, node: FunctionDeclaration):
        if node.name in self.functions:
            raise SemanticError(f"Semantic Error at line {node.line}: Function '{node.name}' already defined.")
        
        self.functions[node.name] = {'rTYPE': node.return_type, 'params_len': len(node.params)}
        previous_scope = self.current_scope
        
        # Explicit standard functional mapping
        self.current_scope = SymbolTable(enclosing=previous_scope)
        for p_type, p_name in node.params:
            self.current_scope.define(p_name, p_type, node.line)
            
        for stmt in node.body.statements:
            self.analyze(stmt)
            
        self.current_scope = previous_scope

    def visit_ReturnStatement(self, node: ReturnStatement):
        if node.value:
            self.analyze(node.value)

    def visit_FunctionCall(self, node: FunctionCall):
        if node.name == "printf":
            if not (node.args and is_string(node.args[0])):
                raise SemanticError(f"Semantic Error at line {node.line}: printf needs a string literal as its first argument (the format).")
            for a in node.args[1:]:
                self.analyze(a)
            return "INT"
        if node.name in ("malloc", "free"):
            if len(node.args) != 1:
                raise SemanticError(f"Semantic Error at line {node.line}: Function '{node.name}' expects 1 argument.")
            self.analyze(node.args[0])
            return "INT*" if node.name == "malloc" else "INT"
            
        if node.name not in self.functions:
            raise SemanticError(f"Semantic Error at line {node.line}: Attempted to invoke undefined function '{node.name}'.")
            
        defined_arity = self.functions[node.name]['params_len']
        if len(node.args) != defined_arity:
            raise SemanticError(f"Semantic Error at line {node.line}: Function '{node.name}' expects {defined_arity} arguments.")
            
        for a in node.args:
            self.analyze(a)
            
        return self.functions[node.name]['rTYPE']

    # --- Definitions and Mathematics ---

    def visit_VarDeclaration(self, node: VarDeclaration):
        node.alloc_size = 1
        is_struct = node.type_str.startswith("STRUCT ") and not node.type_str.endswith('*')
        if is_struct and getattr(node, 'array_size_expr', None):
            raise SemanticError(f"Semantic Error at line {node.line}: Arrays of structs are not supported.")
        if is_struct and node.value:
            raise SemanticError(f"Semantic Error at line {node.line}: Initialising a struct from another value is not supported; assign its fields one by one.")
        if getattr(node, 'array_size_expr', None):
            size_type = self.analyze(node.array_size_expr)
            if size_type != 'INT': raise SemanticError("Array size must be INT.")
        elif node.type_str.startswith("STRUCT "):
            s_name = node.type_str.split(" ")[1]
            if s_name not in self.structs:
                raise SemanticError(f"Semantic Error at line {node.line}: Undefined struct '{s_name}'.")
            node.alloc_size = self.structs[s_name]['size']
                
        if node.value:
            expr_type = self.analyze(node.value)
        
        type_rep = f"{node.type_str}[]" if getattr(node, 'array_size_expr', None) else node.type_str
        self.current_scope.define(node.var_name, type_rep, node.line)

    def visit_StructDeclaration(self, node: StructDeclaration):
        if node.name in self.structs:
            raise SemanticError(f"Semantic Error at line {node.line}: Struct '{node.name}' already defined.")
        
        offset, fields = 0, {}
        for f_type, f_name in node.fields:
            if f_name in fields:
                raise SemanticError(f"Semantic Error at line {node.line}: Duplicate field '{f_name}'.")
            fields[f_name] = {'type': f_type, 'offset': offset}
            offset += 1
            
        self.structs[node.name] = {'fields': fields, 'size': offset}

    def visit_Assignment(self, node: Assignment):
        if not isinstance(node.target, (Identifier, UnaryOp, ArrayAccess, StructAccess)):
            raise SemanticError(f"Semantic Error at line {node.line}: Invalid assignment target.")
        if isinstance(node.target, UnaryOp) and node.target.op != '*':
            raise SemanticError(f"Semantic Error at line {node.line}: Cannot assign to address-of expression.")
            
        var_type = self.analyze(node.target)
        if var_type and var_type.startswith("STRUCT ") and not var_type.endswith('*'):
            raise SemanticError(f"Semantic Error at line {node.line}: Assigning a whole struct is not supported; assign its fields one by one.")
        expr_type = decay(self.analyze(node.value))
        null = var_type and var_type.endswith('*') and isinstance(node.value, Literal) and str(node.value.value) == "0"
        # malloc returns void* in C, which converts to any pointer type
        any_ptr = var_type and var_type.endswith('*') and isinstance(node.value, FunctionCall) and node.value.name == "malloc"
        if expr_type and expr_type != var_type and not (null or any_ptr):  # `p = 0` is C's null pointer constant
             raise SemanticError(f"Semantic Error at line {node.line}: Type mismatch out of bounds. Expected {var_type}, got {expr_type}.")

    def visit_BinaryOp(self, node: BinaryOp):
        left_type = decay(self.analyze(node.left)) or 'INT'
        right_type = decay(self.analyze(node.right)) or 'INT'
        left_ptr, right_ptr = left_type.endswith('*'), right_type.endswith('*')
        if node.op in ('+', '-') and (left_ptr or right_ptr):
            ptr_type = left_type if left_ptr else right_type
            if ptr_type.startswith('STRUCT ') and ptr_type.count('*') == 1:
                # The VM steps pointers by one cell, which is right only for int and pointer targets.
                raise SemanticError(f"Semantic Error at line {node.line}: Pointer arithmetic on '{ptr_type}' is not supported.")
            if not (left_ptr and right_ptr) and (node.op == '+' or left_ptr):
                return ptr_type  # pointer +/- int
        return 'INT'  # pointer - pointer, comparisons, logic and int arithmetic

    def visit_UnaryOp(self, node: UnaryOp):
        right_type = self.analyze(node.right)
        if node.op == '!':
            return 'INT'
        if not right_type: return None
        if node.op == '&':
            return right_type + '*'
        elif node.op == '*':
            node.type_info = right_type[:-1] if right_type.endswith('*') else 'INT'  # the IR treats a struct differently
            return node.type_info
        return right_type

    def visit_ArrayAccess(self, node: ArrayAccess):
        arr_type = self.analyze(node.array_node)
        idx_type = self.analyze(node.index_node)
        if idx_type != 'INT': raise SemanticError(f"Array index must be INT.")
        if not arr_type: return 'INT'

        if arr_type.endswith('*'): elem_type = arr_type[:-1]
        elif '[' in arr_type: elem_type = arr_type.split('[')[0]
        else: return 'INT'
        if elem_type.startswith("STRUCT ") and not elem_type.endswith('*'):
            raise SemanticError(f"Semantic Error at line {node.line}: Arrays of structs are not supported.")
        return elem_type
        
    def visit_StructAccess(self, node: StructAccess):
        obj_type = self.analyze(node.object_node)
        if not obj_type: return 'INT'
        
        s_name = obj_type.replace('STRUCT ', '').replace('*', '').split('[')[0].strip()
        if s_name not in self.structs:
            raise SemanticError(f"Semantic Error at line {node.line}: Unknown struct '{s_name}'.")
            
        if node.is_pointer != (obj_type.count('*') == 1):  # gcc rejects both mix-ups
            want = "'->' needs a pointer to a struct (use '.')" if node.is_pointer else "'.' needs a struct (use '->' on a pointer)"
            raise SemanticError(f"Semantic Error at line {node.line}: {want}.")

        if node.field_name not in self.structs[s_name]['fields']:
            raise SemanticError(f"Semantic Error at line {node.line}: Unknown field '{node.field_name}' in struct '{s_name}'.")
            
        field_info = self.structs[s_name]['fields'][node.field_name]
        node.field_offset = field_info['offset']
        return field_info['type']

    def visit_Literal(self, node: Literal):
        if is_string(node):  # printf's format never gets here (visit_FunctionCall); Mini C has no char*
            raise SemanticError(f"Semantic Error at line {node.line}: String literals are only supported as printf's format string.")
        return 'INT'
        
    def visit_Identifier(self, node: Identifier):
        type_str = self.current_scope.lookup(node.name, node.line)
        node.type_info = type_str
        return type_str
