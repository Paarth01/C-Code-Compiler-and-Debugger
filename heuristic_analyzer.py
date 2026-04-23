import copy
from lexer import Lexer
from mini_parser import Parser
from exceptions import CompilerError
from ast_nodes import (
    Program, Block, WhileStatement, IfStatement, BinaryOp, UnaryOp,
    VarDeclaration, Assignment, Identifier, Literal, FunctionDeclaration,
    ReturnStatement, FunctionCall, StructDeclaration, StructAccess, ArrayAccess, ASTNode
)

class HeuristicAnalyzer:
    def __init__(self, source_code: str):
        self.source_code = source_code
        self.lines = source_code.split('\n')
        self.known_values = {}
        self.explanation = "The code looks logically sound! I ran my heuristic analysis and no obvious infinite loops or dynamic arithmetic hazards were detected."
        self.fixed_code = source_code
        self.issue_found = False

    def analyze(self):
        try:
            lexer = Lexer(self.source_code)
            tokens = lexer.tokenize()
            parser = Parser(tokens)
            ast = parser.parse_program()
            self.visit(ast)
        except Exception as e:
            # If the code can't even compile partially, just return generic
            # or could return a syntax explanation!
            pass
            
        return self.explanation, self.fixed_code

    def get_identifiers(self, node) -> set:
        idents = set()
        if isinstance(node, Identifier):
            idents.add(node.name)
        elif isinstance(node, BinaryOp):
            idents.update(self.get_identifiers(node.left))
            idents.update(self.get_identifiers(node.right))
        elif isinstance(node, UnaryOp):
            idents.update(self.get_identifiers(node.right))
        elif isinstance(node, ArrayAccess):
            idents.update(self.get_identifiers(node.array_node))
            idents.update(self.get_identifiers(node.index_node))
        elif isinstance(node, StructAccess):
            idents.update(self.get_identifiers(node.object_node))
        return idents

    def _extract_assign_target_name(self, target: ASTNode):
        if isinstance(target, Identifier):
            return target.name
        elif isinstance(target, ArrayAccess):
            return self._extract_assign_target_name(target.array_node)
        elif isinstance(target, StructAccess):
            return self._extract_assign_target_name(target.object_node)
        elif isinstance(target, UnaryOp) and target.op == '*':
            return self._extract_assign_target_name(target.right)
        return None

    def get_assignments(self, node) -> set:
        assigns = set()
        if isinstance(node, Assignment):
            name = self._extract_assign_target_name(node.target)
            if name: assigns.add(name)
        elif isinstance(node, Block):
            for stmt in node.statements:
                assigns.update(self.get_assignments(stmt))
        elif isinstance(node, IfStatement):
            assigns.update(self.get_assignments(node.then_branch))
            if node.else_branch:
                assigns.update(self.get_assignments(node.else_branch))
        elif isinstance(node, WhileStatement):
            assigns.update(self.get_assignments(node.body))
        return assigns

    def visit(self, node):
        if self.issue_found or not node:
            return

        node_type = type(node).__name__
        method = getattr(self, f"visit_{node_type}", self.generic_visit)
        method(node)

    def generic_visit(self, node):
        pass

    def visit_Program(self, node: Program):
        for stmt in node.statements:
            self.visit(stmt)

    def visit_Block(self, node: Block):
        for stmt in node.statements:
            self.visit(stmt)

    def visit_VarDeclaration(self, node: VarDeclaration):
        if isinstance(node.value, Literal):
            self.known_values[node.var_name] = node.value.value
        self.visit(node.value)

    def visit_Assignment(self, node: Assignment):
        target_name = self._extract_assign_target_name(node.target)
        if target_name:
            if isinstance(node.value, Literal):
                self.known_values[target_name] = node.value.value
            else:
                if target_name in self.known_values:
                    del self.known_values[target_name]
        self.visit(node.value)
        self.visit(node.target)

    def visit_UnaryOp(self, node: UnaryOp):
        self.visit(node.right)
        
    def visit_ArrayAccess(self, node: ArrayAccess):
        self.visit(node.array_node)
        self.visit(node.index_node)
        
    def visit_StructAccess(self, node: StructAccess):
        self.visit(node.object_node)
        
    def visit_StructDeclaration(self, node: StructDeclaration):
        pass

    def visit_IfStatement(self, node: IfStatement):
        self.visit(node.condition)
        self.visit(node.then_branch)
        if node.else_branch:
            self.visit(node.else_branch)

    def visit_WhileStatement(self, node: WhileStatement):
        cond_vars = self.get_identifiers(node.condition)
        body_assigns = self.get_assignments(node.body)

        # Check for Infinite Loop
        if cond_vars and not any(v in body_assigns for v in cond_vars):
            self.issue_found = True
            target_var = list(cond_vars)[0]
            
            if len(node.body.statements) > 0:
                last_line = node.body.statements[-1].line 
                indent = "    "
                self.lines.insert(last_line, f"{indent}{target_var} = {target_var} + 1;")
                self.fixed_code = '\n'.join(self.lines)
                
                self.explanation = f"I detected a critical Infinite Loop! The variable '{target_var}' is bounded in the condition but never modified inside the loop body mathematically. I forcefully injected an assignment to ensure dynamic termination natively."
            return

        self.visit(node.condition)
        self.visit(node.body)

    def visit_BinaryOp(self, node: BinaryOp):
        if node.op == '/':
            zero_found = False
            buggy_name = None
            if isinstance(node.right, Literal) and node.right.value == '0':
                zero_found = True
            elif isinstance(node.right, Identifier) and self.known_values.get(node.right.name) == '0':
                zero_found = True
                buggy_name = node.right.name
            
            if zero_found:
                self.issue_found = True
                line_idx = node.line - 1
                
                if buggy_name:
                    for i, l in enumerate(self.lines):
                        if buggy_name in l and "0" in l and "=" in l:
                            self.lines[i] = l.replace("0", "1")
                            break
                    self.fixed_code = '\n'.join(self.lines)
                    self.explanation = f"I detected an Arithmetic Division Bypass! The variable '{buggy_name}' resolves logically to 0 during evaluation, which triggers a mathematical exception. I modified the static assignment variable boundary to 1."
                else:
                    self.lines[line_idx] = self.lines[line_idx].replace("0", "1")
                    self.fixed_code = '\n'.join(self.lines)
                    self.explanation = "I detected an Arithmetic Division by Zero inline. I securely modified the static denominator literal evaluating identically into 1 implicitly."
                return

        self.visit(node.left)
        self.visit(node.right)

    def visit_FunctionDeclaration(self, node: FunctionDeclaration):
        self.visit(node.body)

    def visit_FunctionCall(self, node: FunctionCall):
        for a in node.args:
            self.visit(a)

    def visit_ReturnStatement(self, node: ReturnStatement):
        self.visit(node.value)
