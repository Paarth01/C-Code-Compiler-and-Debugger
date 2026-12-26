"""
Rule-based checks behind the IDE's "Check Code" button. Not AI: two AST rules.

1. A while/for loop whose condition variables are never changed in the loop.
2. A division whose divisor is the constant 0, or a variable that still holds a literal 0.

analyze() returns (explanation, fixed_code). fixed_code is the source with one suggested
edit, or the source unchanged when no edit can be placed safely.
"""
import re

from lexer import Lexer
from mini_parser import Parser
from ast_nodes import (
    ASTNode, Program, Block, IfStatement, WhileStatement, ForStatement, BreakStatement,
    ContinueStatement, ReturnStatement, VarDeclaration, Assignment, UpdateExpression,
    UnaryOp, BinaryOp, Identifier, Literal, ArrayAccess, StructAccess, FunctionCall,
    FunctionDeclaration,
)

NO_ISSUES = ("No issues found by the rule-based checks (loops whose condition never changes, "
             "division by zero). They cover only these two patterns.")
COMPOUND = (Block, IfStatement, WhileStatement, ForStatement)


def walk(node, into_loops=True):
    """Yield node and every AST node below it. into_loops=False stops at nested loops, whose
    break/continue are their own."""
    if isinstance(node, ASTNode):
        yield node
        if into_loops or not isinstance(node, (WhileStatement, ForStatement)):
            for value in vars(node).values():
                for child in value if isinstance(value, list) else [value]:
                    yield from walk(child, into_loops)


def target_name(target):
    """`x`, `x[i]`, `x.f`, `x->f` and `*x` all name x."""
    while isinstance(target, (ArrayAccess, StructAccess, UnaryOp)):
        if isinstance(target, ArrayAccess):
            target = target.array_node
        elif isinstance(target, StructAccess):
            target = target.object_node
        else:
            target = target.right
    return target.name if isinstance(target, Identifier) else None


class HeuristicAnalyzer:
    def __init__(self, source_code: str):
        self.source_code = source_code
        self.lines = source_code.split('\n')
        self.explanation = NO_ISSUES
        self.fixed_code = source_code
        self.issue_found = False
        self.known_zero = {}       # variable -> line of the `x = 0` that is still in effect
        self.address_taken = set() # variables that may change through a pointer
        self.globals = set()

    def analyze(self):
        try:
            ast = Parser(Lexer(self.source_code).tokenize()).parse_program()
            self.address_taken = {target_name(n.right) for n in walk(ast)
                                  if isinstance(n, UnaryOp) and n.op == '&'}
            self.visit(ast)
        except Exception as e:
            return f"Could not run the checks: {e}", self.source_code
        return self.explanation, self.fixed_code

    # --- reporting -----------------------------------------------------------------

    def _report(self, explanation, line_no=None, pattern=None, replacement=None):
        self.issue_found = True
        self.explanation = explanation
        if pattern and line_no and 1 <= line_no <= len(self.lines):
            old = self.lines[line_no - 1]
            new = re.sub(pattern, replacement, old, count=1)
            if new != old:
                self.lines[line_no - 1] = new
                self.fixed_code = '\n'.join(self.lines)
                self.explanation += f" Suggested change on line {line_no}: `{new.strip()}`."

    # --- traversal -----------------------------------------------------------------

    def visit(self, node):
        if self.issue_found or not isinstance(node, ASTNode):
            return
        getattr(self, f"visit_{type(node).__name__}", self.generic_visit)(node)

    def generic_visit(self, node):
        for value in vars(node).values():
            for child in value if isinstance(value, list) else [value]:
                self.visit(child)

    def visit_Program(self, node: Program):
        self.globals = {s.var_name for s in node.statements if isinstance(s, VarDeclaration)}
        self.generic_visit(node)

    def visit_FunctionDeclaration(self, node: FunctionDeclaration):
        self.known_zero = {}  # values from other functions (or globals set elsewhere) don't carry over
        self.visit(node.body)

    def _set(self, name, value, line):
        if name is None:
            return
        if isinstance(value, Literal) and value.value == '0' and name not in self.address_taken:
            self.known_zero[name] = line
        else:
            self.known_zero.pop(name, None)

    def visit_VarDeclaration(self, node: VarDeclaration):
        self.visit(node.value)
        self._set(node.var_name, node.value, node.line)

    def visit_Assignment(self, node: Assignment):
        self.visit(node.value)
        self.visit(node.target)
        plain = isinstance(node.target, Identifier)
        self._set(target_name(node.target), node.value if plain else None, node.line)

    def visit_UpdateExpression(self, node: UpdateExpression):
        self.visit(node.target)
        self.known_zero.pop(target_name(node.target), None)

    def visit_FunctionCall(self, node: FunctionCall):
        self.generic_visit(node)
        if node.name != 'printf':  # a call may change any global
            for g in self.globals:
                self.known_zero.pop(g, None)

    def _keep_unchanged(self, *states):
        """After a branch or loop, keep only zeros that every path left untouched."""
        self.known_zero = {k: v for k, v in states[0].items() if all(s.get(k) == v for s in states[1:])}

    def visit_IfStatement(self, node: IfStatement):
        self.visit(node.condition)
        before = dict(self.known_zero)
        self.visit(node.then_branch)
        after_then, self.known_zero = self.known_zero, dict(before)
        self.visit(node.else_branch)
        self._keep_unchanged(before, after_then, self.known_zero)

    def visit_WhileStatement(self, node: WhileStatement):
        self.visit(node.condition)
        if not self._infinite_loop(node, [node.body]):
            self._visit_loop(node.body)

    def visit_ForStatement(self, node: ForStatement):
        self.visit(node.init)
        self.visit(node.condition)
        if node.condition is None or not self._infinite_loop(node, [node.body, node.update]):
            self._visit_loop(node.body, node.update)

    def _visit_loop(self, *parts):
        before = dict(self.known_zero)
        for p in parts:
            self.visit(p)
        self._keep_unchanged(before, self.known_zero)  # the loop may run zero times

    # --- rule 1: loop condition never changes ---------------------------------------

    def _infinite_loop(self, loop, parts) -> bool:
        cond_vars = {n.name for n in walk(loop.condition) if isinstance(n, Identifier)}
        nodes = [n for p in parts for n in walk(p)] + list(walk(loop.condition))
        changed = {target_name(n.target) for n in nodes if isinstance(n, (Assignment, UpdateExpression))}
        own = [n for p in parts for n in walk(p, into_loops=False)]
        can_exit = (any(isinstance(n, ReturnStatement) for n in nodes)
                    or any(isinstance(n, BreakStatement) for n in own))
        calls = any(isinstance(n, FunctionCall) and n.name != 'printf' for n in nodes)
        if not cond_vars or cond_vars & (changed | self.address_taken) or can_exit or calls:
            return False

        names = ", ".join(f"'{v}'" for v in sorted(cond_vars))
        msg = (f"Possible infinite loop on line {loop.line}: the condition uses {names}, "
               f"but nothing in the loop changes {'it' if len(cond_vars) == 1 else 'them'}.")
        line_no, edit = self._loop_fix(loop)
        if edit:
            self.lines.insert(line_no, edit)
            self.fixed_code = '\n'.join(self.lines)
            msg += f" Suggested change: add `{edit.strip()}` at the end of the loop body (line {line_no + 1})."
        self._report(msg)
        return True

    def _loop_fix(self, loop):
        """A `x = x + 1;` (or - 1) line that moves `x < n` / `x > n` toward false, placed as the
        body's last statement. None when the direction or a safe position is unclear."""
        cond, body = loop.condition, loop.body
        if not (isinstance(cond, BinaryOp) and cond.op in ('<', '<=', '>', '>=')):
            return None, None
        up = cond.op in ('<', '<=')
        if isinstance(cond.left, Identifier):
            var, sign = cond.left.name, '+' if up else '-'
        elif isinstance(cond.right, Identifier):
            var, sign = cond.right.name, '-' if up else '+'
        else:
            return None, None
        if not (isinstance(body, Block) and body.statements) or isinstance(body.statements[-1], COMPOUND):
            return None, None
        if any(isinstance(n, ContinueStatement) for n in walk(body, into_loops=False)):
            return None, None  # a `continue` would skip a line added at the end of the body
        line_no = body.statements[-1].line
        text = self.lines[line_no - 1] if 1 <= line_no <= len(self.lines) else ''
        # Only when the last statement ends on its own line, so the new line lands inside the braces.
        if not text.rstrip().endswith(';') or '{' in text or '}' in text:
            return None, None
        indent = text[:len(text) - len(text.lstrip())]
        return line_no, f"{indent}{var} = {var} {sign} 1;"

    # --- rule 2: division by zero ---------------------------------------------------

    def visit_BinaryOp(self, node: BinaryOp):
        self.visit(node.left)
        self.visit(node.right)
        if node.op != '/' or self.issue_found:
            return
        right = node.right
        if isinstance(right, Literal) and right.value == '0':
            self._report(f"Division by zero on line {node.line}: the divisor is the constant 0.",
                         node.line, r'/\s*0\b', '/ 1')
        elif isinstance(right, Identifier) and right.name in self.known_zero:
            set_on = self.known_zero[right.name]
            name = re.escape(right.name)
            self._report(f"Possible division by zero on line {node.line}: '{right.name}' still holds "
                         f"the 0 assigned on line {set_on}.",
                         set_on, rf'\b{name}\s*=\s*0\b', f'{right.name} = 1')
