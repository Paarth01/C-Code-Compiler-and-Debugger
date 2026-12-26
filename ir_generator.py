from ast_nodes import (
    Program, VarDeclaration, Assignment, BinaryOp, UnaryOp, Literal, Identifier, ASTNode,
    Block, IfStatement, WhileStatement, FunctionDeclaration, ReturnStatement, FunctionCall,
    StructDeclaration, StructAccess, ArrayAccess, ForStatement, BreakStatement, ContinueStatement, UpdateExpression
)

# Expression nodes push exactly one value. Used as a statement (`i++;`, `f();`), that
# value must be popped, or it is left on the shared operand stack and corrupts later code.
EXPRESSION_NODES = (
    BinaryOp, UnaryOp, Literal, Identifier, FunctionCall, UpdateExpression, ArrayAccess, StructAccess
)


def is_struct(type_str: str) -> bool:
    """A struct value (not a pointer to one). Code handles a struct through its address."""
    return type_str.startswith("STRUCT ") and not type_str.endswith('*')


class Instruction:
    def __init__(self, opcode: str, operand=None, line: int = 1):
        self.opcode = opcode
        self.operand = operand
        self.line = line

    def __repr__(self) -> str:
        if self.operand is not None:
            return f"{self.opcode} {self.operand}"
        return self.opcode

class IRGenerator:
    def __init__(self):
        self.instructions = []
        self.functions_ptr = {} # name -> instruction index
        self.loop_break_stack = []
        self.loop_continue_stack = []
        # C block scope. The VM keeps one flat name -> address env per call, so each scope
        # maps a source name to the name used in the IR. scopes[0] is the global scope.
        self.scopes = [{}]
        self.frame_scopes = 1  # scopes that live as long as the current VM env (global, + function)

    def declare(self, name: str) -> str:
        """IR name for a new variable. A declaration in a nested block that hides a visible
        name (outer local, parameter or global) gets a fresh name such as "x#2", so the
        outer variable is untouched and its name refers to it again after the block."""
        internal = name
        if len(self.scopes) > self.frame_scopes and any(name in s for s in self.scopes):
            internal = f"{name}#{len(self.scopes) - 1}"
        self.scopes[-1][name] = internal
        return internal

    def resolve(self, name: str) -> str:
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return name

    def emit(self, opcode: str, operand=None, line: int = 1) -> int:
        self.instructions.append(Instruction(opcode, operand, line))
        return len(self.instructions) - 1

    def generate(self, node: ASTNode) -> list:
        self._visit(node)
        
        # Implicitly execute 'main' entry point if natively defined
        if "main" in self.functions_ptr:
            self.emit("CALL", "main")
            self.emit("POP")  # main's return value
            
        self.emit("HALT") # cleanly drops out
        
        # Linker Loop: Resolve forward-declared functional references into explicit integer targets
        for inst in self.instructions:
            if inst.opcode == "CALL" and isinstance(inst.operand, str):
                if inst.operand in self.functions_ptr:
                    inst.operand = self.functions_ptr[inst.operand]
                else:
                    raise Exception(f"Linker Error: Undefined function reference '{inst.operand}' at line {inst.line}.")
                    
        return self.instructions

    def _visit(self, node: ASTNode):
        method_name = 'visit_' + type(node).__name__
        visitor = getattr(self, method_name, self.generic_visit)
        visitor(node)

    def generic_visit(self, node: ASTNode):
        pass # Allow soft pass for unhandled endpoints currently

    def _visit_statement(self, node: ASTNode):
        """Visit a node in statement position, discarding the value of an expression."""
        self._visit(node)
        if isinstance(node, EXPRESSION_NODES):
            self.emit("POP", line=node.line)

    def visit_Program(self, node: Program):
        for stmt in node.statements:
            self._visit_statement(stmt)

    def visit_Block(self, node: Block):
        self.scopes.append({})
        for stmt in node.statements:
            self._visit_statement(stmt)
        self.scopes.pop()

    def visit_IfStatement(self, node: IfStatement):
        self._visit(node.condition)
        
        # Placeholder for jump
        jmp_false_idx = self.emit("JMP_IF_FALSE", 0, node.line)
        self._visit_statement(node.then_branch)
        
        jmp_idx = None
        if node.else_branch:
            jmp_idx = self.emit("JMP", 0, node.line)
            
        # Patch False jump to arrive here
        self.instructions[jmp_false_idx].operand = len(self.instructions)
        
        if node.else_branch:
            self._visit_statement(node.else_branch)
            # Patch absolute jump to arrive here
            self.instructions[jmp_idx].operand = len(self.instructions)

    def visit_WhileStatement(self, node: WhileStatement):
        start_idx = len(self.instructions)
        self.loop_continue_stack.append(start_idx)
        self._visit(node.condition)
        
        jmp_false_idx = self.emit("JMP_IF_FALSE", 0, node.line)
        self.loop_break_stack.append([])
        
        self._visit_statement(node.body)
        
        self.emit("JMP", start_idx, node.line)
        
        end_idx = len(self.instructions)
        self.instructions[jmp_false_idx].operand = end_idx
        for b_idx in self.loop_break_stack.pop():
            self.instructions[b_idx].operand = end_idx
            
        self.loop_continue_stack.pop()

    def visit_ForStatement(self, node: ForStatement):
        self.scopes.append({})  # a for-init declaration lives only as long as the loop
        if node.init:
            self._visit_statement(node.init)
            
        start_idx = len(self.instructions)
        
        jmp_false_idx = None
        if node.condition:
            self._visit(node.condition)
            jmp_false_idx = self.emit("JMP_IF_FALSE", 0, node.line)
            
        self.loop_break_stack.append([])
        self.loop_continue_stack.append([]) 
        
        self._visit_statement(node.body)
        
        update_idx = len(self.instructions)
        for c_idx in self.loop_continue_stack.pop():
            self.instructions[c_idx].operand = update_idx
            
        if node.update:
            self._visit_statement(node.update)
            
        self.emit("JMP", start_idx, node.line)
        
        end_idx = len(self.instructions)
        if jmp_false_idx is not None:
            self.instructions[jmp_false_idx].operand = end_idx
            
        for b_idx in self.loop_break_stack.pop():
            self.instructions[b_idx].operand = end_idx
        self.scopes.pop()

    def visit_BreakStatement(self, node: BreakStatement):
        if not self.loop_break_stack:
            raise Exception(f"Compiler Error at line {node.line}: 'break' statement not in loop")
        idx = self.emit("JMP", 0, node.line)
        self.loop_break_stack[-1].append(idx)

    def visit_ContinueStatement(self, node: ContinueStatement):
        if not self.loop_continue_stack:
            raise Exception(f"Compiler Error at line {node.line}: 'continue' statement not in loop")
        target = self.loop_continue_stack[-1]
        if isinstance(target, list):
            idx = self.emit("JMP", 0, node.line)
            target.append(idx)
        else:
            self.emit("JMP", target, node.line)

    def visit_FunctionDeclaration(self, node: FunctionDeclaration):
        # Functions shouldn't be executed sequentially. Skip over!
        skip_idx = self.emit("JMP", 0, node.line)
        
        self.functions_ptr[node.name] = len(self.instructions)

        # Parameters and the body's top-level declarations share one scope (as in C) and live
        # in the callee's own env, so hiding a global there needs no renaming.
        outer_frame_scopes = self.frame_scopes
        self.scopes.append({})
        self.frame_scopes = len(self.scopes)

        # Prologue: Extract arguments off execution stack sequentially
        # Because stack pops LIFO, we pull parameters back-to-front
        # Each parameter is bound in the callee's frame before the argument is stored, so a
        # parameter that shadows a global never writes the global.
        for p_type, p_name in reversed(node.params):
            name = self.declare(p_name)
            self.emit("LOAD_CONST", 1, node.line)
            self.emit("ALLOC_VAR", name, node.line)
            self.emit("BIND_VAR", name, node.line)
            self.emit("STORE", name, node.line)

        # Compile body logic. Falling off the end returns 0, so every call pushes exactly
        # one value (a call used as a statement then pops it).
        for stmt in node.body.statements:
            self._visit_statement(stmt)
        self.emit("LOAD_CONST", 0, node.line)
        self.emit("RET", line=node.line)

        self.scopes.pop()
        self.frame_scopes = outer_frame_scopes
        self.instructions[skip_idx].operand = len(self.instructions)

    def visit_ReturnStatement(self, node: ReturnStatement):
        if node.value:
            self._visit(node.value)
        else:
            self.emit("LOAD_CONST", 0, node.line)  # `return;` still yields one value
        self.emit("RET", line=node.line)

    def visit_FunctionCall(self, node: FunctionCall):
        for arg in node.args:
            self._visit(arg)
        
        if node.name == "printf":
            self.emit("PRINT", len(node.args), node.line)
            return
            
        if node.name == "malloc":
            self.emit("MALLOC", line=node.line)
            return
            
        if node.name == "free":
            self.emit("FREE", line=node.line)
            return
            
        # Since functions can be defined after call in C theoretically, we store string, 
        # But we'll map pointers directly via string if they are defined earlier
        if node.name in self.functions_ptr:
            dest = self.functions_ptr[node.name]
            self.emit("CALL", dest, node.line)
        else:
            self.emit("CALL", node.name, node.line) # Wait for VM to resolve late-bindings!

    def visit_VarDeclaration(self, node: VarDeclaration):
        if getattr(node, 'array_size_expr', None):
            self._visit(node.array_size_expr)
        else:
            self.emit("LOAD_CONST", getattr(node, 'alloc_size', 1), node.line)

        name = self.declare(node.var_name)  # in scope from here on, including its own initialiser
        self.emit("ALLOC_VAR", name, node.line)  # named, so a loop body's declaration reuses its cells
        self.emit("BIND_VAR", name, node.line)

        if node.value:
            self._visit(node.value)
            self.emit("STORE", name, node.line)

    def visit_StructDeclaration(self, node: StructDeclaration):
        pass # Pure semantic boundary mapping natively!

    def visit_Assignment(self, node: Assignment):
        self._visit(node.value)
        if isinstance(node.target, Identifier):
            self.emit("STORE", self.resolve(node.target.name), node.line)
        elif isinstance(node.target, UnaryOp) and node.target.op == '*':
            self._visit(node.target.right)
            self.emit("STORE_PTR", line=node.line)
        elif isinstance(node.target, ArrayAccess):
            self._visit(node.target.array_node)
            self._visit(node.target.index_node)
            self.emit("ADD", line=node.line)
            self.emit("STORE_PTR", line=node.line)
        elif isinstance(node.target, StructAccess):
            self._visit(node.target.object_node)  # the struct's address, for '.' and '->' alike
            self.emit("LOAD_CONST", node.target.field_offset, node.line)
            self.emit("ADD", line=node.line)
            self.emit("STORE_PTR", line=node.line)
        else:
            raise Exception("IR Error: Unsupported assignment target.")

    def visit_BinaryOp(self, node: BinaryOp):
        if node.op == '&&':
            self._visit(node.left)
            jmp_f1 = self.emit("JMP_IF_FALSE", 0, node.line)
            self._visit(node.right)
            jmp_f2 = self.emit("JMP_IF_FALSE", 0, node.line)
            self.emit("LOAD_CONST", 1, node.line)
            jmp_end = self.emit("JMP", 0, node.line)
            
            idx_f = len(self.instructions)
            self.instructions[jmp_f1].operand = idx_f
            self.instructions[jmp_f2].operand = idx_f
            self.emit("LOAD_CONST", 0, node.line)
            
            self.instructions[jmp_end].operand = len(self.instructions)
            return

        if node.op == '||':
            self._visit(node.left)
            jmp_f1 = self.emit("JMP_IF_FALSE", 0, node.line)
            self.emit("LOAD_CONST", 1, node.line)
            jmp_end = self.emit("JMP", 0, node.line)
            
            idx_f = len(self.instructions)
            self.instructions[jmp_f1].operand = idx_f
            
            self._visit(node.right)
            jmp_f2 = self.emit("JMP_IF_FALSE", 0, node.line)
            self.emit("LOAD_CONST", 1, node.line)
            jmp_end2 = self.emit("JMP", 0, node.line)
            
            idx_end2 = len(self.instructions)
            self.instructions[jmp_f2].operand = idx_end2
            self.emit("LOAD_CONST", 0, node.line)
            
            idx_final = len(self.instructions)
            self.instructions[jmp_end].operand = idx_final
            self.instructions[jmp_end2].operand = idx_final
            return

        self._visit(node.left)
        self._visit(node.right)
        
        op_map = {
            '+': 'ADD', '-': 'SUB', '*': 'MUL', '/': 'DIV',
            '==': 'EQ', '<': 'LT', '>': 'GT',
            '!=': 'NEQ', '<=': 'LTE', '>=': 'GTE'
        }
        
        opcode = op_map.get(node.op)
        if not opcode:
            raise Exception(f"Compiler IR Error at line {node.line}: Unknown logic mapping '{node.op}'")
        self.emit(opcode, line=node.line)

    def visit_UnaryOp(self, node: UnaryOp):
        if node.op == '!':
            self._visit(node.right)
            self.emit("NOT", line=node.line)
        elif node.op == '&':
            if isinstance(node.right, Identifier):
                self.emit("LOAD_ADDR", self.resolve(node.right.name), node.line)
            elif isinstance(node.right, ArrayAccess):
                self._visit(node.right.array_node)
                self._visit(node.right.index_node)
                self.emit("ADD", line=node.line)
            elif isinstance(node.right, StructAccess):
                self._visit(node.right.object_node)
                self.emit("LOAD_CONST", node.right.field_offset, node.line)
                self.emit("ADD", line=node.line)
            elif isinstance(node.right, UnaryOp) and node.right.op == '*':
                self._visit(node.right.right)  # &*p is p
            else:
                raise Exception("IR Error: Address-of requires identifier, array access, or struct access.")
        elif node.op == '*':
            self._visit(node.right)
            result = getattr(node, 'type_info', '') or ''
            if not (is_struct(result) or result.endswith('[]')):  # a struct or array is used through its address
                self.emit("LOAD_PTR", line=node.line)

    def visit_UpdateExpression(self, node: UpdateExpression):
        if isinstance(node.target, Identifier):
            self.emit("LOAD_ADDR", self.resolve(node.target.name), node.line)
        elif isinstance(node.target, UnaryOp) and node.target.op == '*':
            self._visit(node.target.right)
        elif isinstance(node.target, ArrayAccess):
            self._visit(node.target.array_node)
            self._visit(node.target.index_node)
            self.emit("ADD", line=node.line)
        elif isinstance(node.target, StructAccess):
            self._visit(node.target.object_node)
            self.emit("LOAD_CONST", node.target.field_offset, node.line)
            self.emit("ADD", line=node.line)
        else:
            raise Exception("IR Error: Unsupported update expression target.")
            
        opcode = "UPDATE_PREFIX" if node.is_prefix else "UPDATE_POSTFIX"
        operand = 1 if '++' in node.op else -1
        self.emit(opcode, operand, node.line)

    def visit_Literal(self, node: Literal):
        self.emit("LOAD_CONST", node.value, node.line)

    def visit_Identifier(self, node: Identifier):
        type_str = getattr(node, 'type_info', '')
        if '[' in type_str or is_struct(type_str):  # used through its address; a pointer's value is one
            self.emit("LOAD_ADDR", self.resolve(node.name), node.line)
        else:
            self.emit("LOAD_VAR", self.resolve(node.name), node.line)

    def visit_ArrayAccess(self, node: ArrayAccess):
        self._visit(node.array_node)  
        self._visit(node.index_node)  
        self.emit("ADD", line=node.line)
        self.emit("LOAD_PTR", line=node.line)

    def visit_StructAccess(self, node: StructAccess):
        self._visit(node.object_node)  # the struct's address: p for p.x, the pointer's value for q->x
        self.emit("LOAD_CONST", node.field_offset, node.line)
        self.emit("ADD", line=node.line)
        self.emit("LOAD_PTR", line=node.line)

def main(): pass
if __name__ == "__main__": main()
