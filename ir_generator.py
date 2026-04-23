from ast_nodes import (
    Program, VarDeclaration, Assignment, BinaryOp, UnaryOp, Literal, Identifier, ASTNode,
    Block, IfStatement, WhileStatement, FunctionDeclaration, ReturnStatement, FunctionCall,
    StructDeclaration, StructAccess, ArrayAccess
)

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

    def emit(self, opcode: str, operand=None, line: int = 1) -> int:
        self.instructions.append(Instruction(opcode, operand, line))
        return len(self.instructions) - 1

    def generate(self, node: ASTNode) -> list:
        self._visit(node)
        
        # Implicitly execute 'main' entry point if natively defined
        if "main" in self.functions_ptr:
            self.emit("CALL", "main")
            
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

    def visit_Program(self, node: Program):
        for stmt in node.statements:
            self._visit(stmt)

    def visit_Block(self, node: Block):
        for stmt in node.statements:
            self._visit(stmt)

    def visit_IfStatement(self, node: IfStatement):
        self._visit(node.condition)
        
        # Placeholder for jump
        jmp_false_idx = self.emit("JMP_IF_FALSE", 0, node.line)
        self._visit(node.then_branch)
        
        jmp_idx = None
        if node.else_branch:
            jmp_idx = self.emit("JMP", 0, node.line)
            
        # Patch False jump to arrive here
        self.instructions[jmp_false_idx].operand = len(self.instructions)
        
        if node.else_branch:
            self._visit(node.else_branch)
            # Patch absolute jump to arrive here
            self.instructions[jmp_idx].operand = len(self.instructions)

    def visit_WhileStatement(self, node: WhileStatement):
        start_idx = len(self.instructions)
        self._visit(node.condition)
        
        jmp_false_idx = self.emit("JMP_IF_FALSE", 0, node.line)
        self._visit(node.body)
        
        self.emit("JMP", start_idx, node.line)
        self.instructions[jmp_false_idx].operand = len(self.instructions)

    def visit_FunctionDeclaration(self, node: FunctionDeclaration):
        # Functions shouldn't be executed sequentially. Skip over!
        skip_idx = self.emit("JMP", 0, node.line)
        
        self.functions_ptr[node.name] = len(self.instructions)
        
        # Prologue: Extract arguments off execution stack sequentially
        # Because stack pops LIFO, we pull parameters back-to-front
        for p_type, p_name in reversed(node.params):
            self.emit("STORE", p_name, node.line)
            
        # Compile body logic
        self._visit(node.body)
        self.emit("RET", line=node.line)
        
        self.instructions[skip_idx].operand = len(self.instructions)

    def visit_ReturnStatement(self, node: ReturnStatement):
        if node.value:
            self._visit(node.value)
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
            self.emit("ALLOC_VAR", line=node.line)
        else:
            alloc_size = getattr(node, 'alloc_size', 1)
            self.emit("LOAD_CONST", alloc_size, node.line)
            self.emit("ALLOC_VAR", line=node.line)
            
        self.emit("BIND_VAR", node.var_name, node.line)
        
        if node.value:
            self._visit(node.value)
            self.emit("STORE", node.var_name, node.line)

    def visit_StructDeclaration(self, node: StructDeclaration):
        pass # Pure semantic boundary mapping natively!

    def visit_Assignment(self, node: Assignment):
        self._visit(node.value)
        if isinstance(node.target, Identifier):
            self.emit("STORE", node.target.name, node.line)
        elif isinstance(node.target, UnaryOp) and node.target.op == '*':
            self._visit(node.target.right)
            self.emit("STORE_PTR", line=node.line)
        elif isinstance(node.target, ArrayAccess):
            self._visit(node.target.array_node)
            self._visit(node.target.index_node)
            self.emit("ADD", line=node.line)
            self.emit("STORE_PTR", line=node.line)
        elif isinstance(node.target, StructAccess):
            self._visit(node.target.object_node)
            if node.target.is_pointer:
                self.emit("LOAD_PTR", line=node.line)
            self.emit("LOAD_CONST", node.target.field_offset, node.line)
            self.emit("ADD", line=node.line)
            self.emit("STORE_PTR", line=node.line)
        else:
            raise Exception("IR Error: Unsupported assignment target.")

    def visit_BinaryOp(self, node: BinaryOp):
        self._visit(node.left)
        self._visit(node.right)
        
        op_map = {
            '+': 'ADD', '-': 'SUB', '*': 'MUL', '/': 'DIV',
            '==': 'EQ', '<': 'LT', '>': 'GT'
        }
        
        opcode = op_map.get(node.op)
        if not opcode:
            raise Exception(f"Compiler IR Error at line {node.line}: Unknown logic mapping '{node.op}'")
        self.emit(opcode, line=node.line)

    def visit_UnaryOp(self, node: UnaryOp):
        if node.op == '&':
            if isinstance(node.right, Identifier):
                self.emit("LOAD_ADDR", node.right.name, node.line)
            elif isinstance(node.right, ArrayAccess):
                self._visit(node.right.array_node)
                self._visit(node.right.index_node)
                self.emit("ADD", line=node.line)
            elif isinstance(node.right, StructAccess):
                self._visit(node.right.object_node)
                if node.right.is_pointer:
                    self.emit("LOAD_PTR", line=node.line)
                self.emit("LOAD_CONST", node.right.field_offset, node.line)
                self.emit("ADD", line=node.line)
            else:
                raise Exception("IR Error: Address-of requires identifier, array access, or struct access.")
        elif node.op == '*':
            self._visit(node.right)
            self.emit("LOAD_PTR", line=node.line)

    def visit_Literal(self, node: Literal):
        self.emit("LOAD_CONST", node.value, node.line)

    def visit_Identifier(self, node: Identifier):
        type_str = getattr(node, 'type_info', '')
        if '[' in type_str or type_str.startswith("STRUCT "):
            self.emit("LOAD_ADDR", node.name, node.line)
        else:
            self.emit("LOAD_VAR", node.name, node.line)

    def visit_ArrayAccess(self, node: ArrayAccess):
        self._visit(node.array_node)  
        self._visit(node.index_node)  
        self.emit("ADD", line=node.line)
        self.emit("LOAD_PTR", line=node.line)

    def visit_StructAccess(self, node: StructAccess):
        self._visit(node.object_node) 
        if node.is_pointer:
            self.emit("LOAD_PTR", line=node.line) 
        self.emit("LOAD_CONST", node.field_offset, node.line)
        self.emit("ADD", line=node.line)
        self.emit("LOAD_PTR", line=node.line)

def main(): pass
if __name__ == "__main__": main()
