"""
Rule-based checks behind the IDE's "Check Code" button. Not AI: two AST rules.

1. A while/for loop whose condition variables are never changed in the loop.
2. A division whose divisor is the constant 0, or a variable that still holds a literal 0.

analyze() returns (explanation, fixed_code). fixed_code is the source with one suggested
edit, or the source unchanged when no edit can be placed safely.
"""
import operator
from contextlib import contextmanager

from lexer import Lexer
from mini_parser import Parser
from tokens import TokenType
from virtual_machine import wrap32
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


def names(node):
    return {n.name for n in walk(node) if isinstance(n, Identifier)}


COMPARE = {'==': operator.eq, '!=': operator.ne, '<': operator.lt, '<=': operator.le,
           '>': operator.gt, '>=': operator.ge}


def nonzero_when(test, truth):
    """Variables that cannot be 0 when `test` evaluates to truth."""
    if isinstance(test, Identifier):
        return {test.name} if truth else set()
    if isinstance(test, UnaryOp) and test.op == '!':
        return nonzero_when(test.right, not truth)
    if not isinstance(test, BinaryOp):
        return set()
    if (test.op, truth) in (('&&', True), ('||', False)):  # both sides had that value
        return nonzero_when(test.left, truth) | nonzero_when(test.right, truth)
    if test.op in COMPARE:  # `d != 0`, `d > 0`, `5 == d`: would `d = 0` give the other result?
        for var, lit, zero_first in ((test.left, test.right, True), (test.right, test.left, False)):
            if isinstance(var, Identifier) and isinstance(lit, Literal) and lit.value.isdigit():
                k = wrap32(int(lit.value))  # as Mini C loads it: 4294967296 is 0
                if COMPARE[test.op](*((0, k) if zero_first else (k, 0))) != truth:
                    return {var.name}
    return set()


def is_zero_literal(node):
    """A number literal whose value is 0 once loaded as a 32-bit int (0, or 4294967296)."""
    return isinstance(node, Literal) and node.value.isdigit() and wrap32(int(node.value)) == 0


def always_leaves(node):
    """True when every path through node ends in return, break or continue."""
    if isinstance(node, (ReturnStatement, BreakStatement, ContinueStatement)):
        return True
    if isinstance(node, Block):
        return any(always_leaves(s) for s in node.statements)
    if isinstance(node, IfStatement):
        return always_leaves(node.then_branch) and always_leaves(node.else_branch)
    return False


def global_writes(node, local):
    """Names node assigns or ++/--es while they still mean the global. local: the names the
    enclosing scopes have declared so far (a scope's own set grows as its declarations run)."""
    if isinstance(node, (Block, ForStatement)):
        local = set(local)
    out = set()
    if isinstance(node, (Assignment, UpdateExpression)) and target_name(node.target) not in local:
        out.add(target_name(node.target))
    for value in vars(node).values():
        for child in value if isinstance(value, list) else [value]:
            if isinstance(child, ASTNode):
                out |= global_writes(child, local)
    if isinstance(node, VarDeclaration):
        local.add(node.var_name)  # in scope from here on, after its own initialiser
    return out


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
        self.guarded = set()       # variables a test (`if (x != 0)`, `x && ...`) has shown are not 0 here
        self.address_taken = set() # variables that may change through a pointer
        self.globals = set()       # globals a call may change
        self.const_zero = {}       # global -> line of its `= 0`, for globals nothing ever changes
        self.scopes = [{}]         # per open scope: name declared in it -> its outer (known_zero line, guarded)
        self.loop_exits = []       # per enclosing loop: the (guarded, known_zero) at each break / continue

    def analyze(self):
        try:
            self.tokens = Lexer(self.source_code).tokenize()
            ast = Parser(self.tokens).parse_program()
            self.address_taken = {target_name(n.right) for n in walk(ast)
                                  if isinstance(n, UnaryOp) and n.op == '&'}
            self.visit(ast)
        except Exception as e:
            return f"Could not run the checks: {e}", self.source_code
        return self.explanation, self.fixed_code

    # --- reporting -----------------------------------------------------------------

    def _report(self, explanation, zero=None):
        """zero: the NUMBER token `0` to turn into 1, or None to suggest no edit."""
        self.issue_found = True
        self.explanation = explanation
        if zero:
            i, c = zero.line - 1, zero.column - 1
            self.lines[i] = self.lines[i][:c] + '1' + self.lines[i][c + 1:]
            self.fixed_code = '\n'.join(self.lines)
            self.explanation += f" Suggested change on line {zero.line}: `{self.lines[i].strip()}`."

    def _kind(self, i):
        return self.tokens[i].type if 0 <= i < len(self.tokens) else None

    def _zero_token(self, fits):
        """The NUMBER token at index i with fits(i) whose source text is exactly `0`, if there is
        exactly one. Checks the text, not token.value, so a normalised value like `00` -> `0` is skipped."""
        hits = []
        for i, t in enumerate(self.tokens):
            text = self.lines[t.line - 1][t.column - 1:t.column + 1] if 0 < t.line <= len(self.lines) else ''
            if t.type == TokenType.NUMBER and text[:1] == '0' and not text[1:2].isdigit() and fits(i):
                hits.append(t)
        return hits[0] if len(hits) == 1 else None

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
        decls = [s for s in node.statements if isinstance(s, VarDeclaration)]
        written = set()
        for s in node.statements:
            params = {name for _, name in s.params} if isinstance(s, FunctionDeclaration) else set()
            written |= global_writes(s, params)
        self.const_zero = {s.var_name: s.line for s in decls
                           if is_zero_literal(s.value)
                           and s.var_name not in written | self.address_taken}
        self.globals = {s.var_name for s in decls} - set(self.const_zero)
        self.generic_visit(node)

    def visit_FunctionDeclaration(self, node: FunctionDeclaration):
        # Defining a function runs nothing: check its body on its own state, then restore ours.
        # Inside, only the never-changed zero globals are known (unless a parameter shadows them).
        saved = self.known_zero, self.guarded
        params = {name for _, name in node.params}
        self.known_zero = {g: line for g, line in self.const_zero.items() if g not in params}
        self.guarded = set()
        self.visit(node.body)
        self.known_zero, self.guarded = saved

    def _set(self, name, value, line):
        if name is None:
            return
        if is_zero_literal(value) and name not in self.address_taken:
            self.known_zero[name] = line
            self.guarded = self.guarded - {name}  # a 0 assigned after the test is not ruled out by it
        else:
            self.known_zero.pop(name, None)

    @contextmanager
    def _scope(self):
        """A block or for loop: at its end, the names it declared get their outer state back."""
        self.scopes.append({})
        yield
        declared = self.scopes.pop()
        self.guarded = self._unshadow(declared, self.guarded, self.known_zero)
        # a break/continue state saved inside this scope leaves it too: unshadow it the same way
        for exits in self.loop_exits:
            for snap in exits['break'] + exits['continue']:
                if snap[2] > len(self.scopes):
                    snap[0], snap[2] = self._unshadow(declared, snap[0], snap[1]), len(self.scopes)

    @staticmethod
    def _unshadow(declared, guarded, known_zero):
        """Give the names a scope declared their outer state back; returns the new guarded set."""
        for name, (line, was_guarded) in declared.items():
            if line is None:
                known_zero.pop(name, None)
            else:
                known_zero[name] = line
            guarded = (guarded | {name}) if was_guarded else (guarded - {name})
        return guarded

    def visit_Block(self, node: Block):
        with self._scope():
            self.generic_visit(node)

    def visit_VarDeclaration(self, node: VarDeclaration):
        self.visit(node.value)
        name = node.var_name
        self.scopes[-1].setdefault(name, (self.known_zero.get(name), name in self.guarded))
        self._set(name, node.value, node.line)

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
        if node.name != 'printf':  # a call may change any global, also one a block shadows here
            for g in self.globals:
                self.known_zero.pop(g, None)
                for scope in self.scopes:
                    if g in scope:
                        scope[g] = (None, scope[g][1])

    def _keep_unchanged(self, *states):
        """After a branch or loop, keep only zeros that every path left untouched."""
        self.known_zero = {k: v for k, v in states[0].items() if all(s.get(k) == v for s in states[1:])}

    def _visit_guarded(self, nonzero, *parts):
        """Visit parts that run only where the variables in nonzero cannot be 0."""
        saved = self.guarded
        self.guarded = saved | nonzero
        for p in parts:
            self.visit(p)
        self.guarded = saved

    def visit_IfStatement(self, node: IfStatement):
        cond = node.condition
        self.visit(cond)
        before, saved = dict(self.known_zero), self.guarded
        # Each branch starts from what its test proves; the code after the if sees what holds at
        # the end of every branch that falls through (one ending in return/break/continue does not),
        # so `if (d == 0) return;` guards what follows, and `d = 0` in a branch undoes a guard.
        ends = []
        for branch, truth in ((node.then_branch, True), (node.else_branch, False)):
            self.known_zero, self.guarded = dict(before), saved | nonzero_when(cond, truth)
            self.visit(branch)
            if not always_leaves(branch):
                ends.append((self.guarded, self.known_zero))
        if not ends:  # both branches leave: nothing after the if runs from here
            self.known_zero, self.guarded = before, saved
            return
        self.guarded, self.known_zero = ends[0]
        for guarded, zeros in ends[1:]:
            self.guarded = self.guarded & guarded
            self._keep_unchanged(self.known_zero, zeros)

    def visit_WhileStatement(self, node: WhileStatement):
        self.visit(node.condition)
        if not self._infinite_loop(node, [node.body]):
            self._visit_loop(node.condition, node.body)

    def visit_BreakStatement(self, node: BreakStatement):
        if self.loop_exits:  # this state reaches the code after the loop
            self.loop_exits[-1]['break'].append([self.guarded, dict(self.known_zero), len(self.scopes)])

    def visit_ContinueStatement(self, node: ContinueStatement):
        if self.loop_exits:  # this state reaches the for-update and the next test
            self.loop_exits[-1]['continue'].append([self.guarded, dict(self.known_zero), len(self.scopes)])

    def visit_ForStatement(self, node: ForStatement):
        with self._scope():  # a declaration in the init ends with the loop
            self.visit(node.init)
            self.visit(node.condition)
            if node.condition is None or not self._infinite_loop(node, [node.body, node.update]):
                self._visit_loop(node.condition, node.body, node.update)

    def _visit_loop(self, condition, body, update=None):
        before, saved = dict(self.known_zero), self.guarded
        self.guarded = saved | nonzero_when(condition, True)
        self.loop_exits.append({'break': [], 'continue': []})
        self.visit(body)
        exits = self.loop_exits.pop()
        # the update runs after the body's end (if any path reaches it) and after each `continue`
        reach = ([] if always_leaves(body) else [(self.guarded, self.known_zero)]) + exits['continue']
        if reach:
            self.guarded, self.known_zero = reach[0][0], reach[0][1]
            for guarded, zeros, *_ in reach[1:]:
                self.guarded = self.guarded & guarded
                self._keep_unchanged(self.known_zero, zeros)
            self.visit(update)
        else:  # every pass leaves through break/return: the update never runs
            self.known_zero = dict(before)
        self.guarded = saved
        # after the loop: it ran zero times, or ended at the test, or left through a `break`
        self._keep_unchanged(before, self.known_zero, *(snap[1] for snap in exits['break']))

    # --- rule 1: loop condition never changes ---------------------------------------

    def _infinite_loop(self, loop, parts) -> bool:
        cond_vars = names(loop.condition)
        nodes = [n for p in parts for n in walk(p)] + list(walk(loop.condition))
        changed = {target_name(n.target) for n in nodes if isinstance(n, (Assignment, UpdateExpression))}
        own = [n for p in parts for n in walk(p, into_loops=False)]
        can_exit = (any(isinstance(n, ReturnStatement) for n in nodes)
                    or any(isinstance(n, BreakStatement) for n in own))
        calls = any(isinstance(n, FunctionCall) and n.name != 'printf' for n in nodes)
        # memory read through *p, a[i], s.f or p->f can be changed through another name for it, but
        # only by a write to memory: through *q, q[i], q.f, q->f, or to a variable whose address is taken
        reads_memory = any(isinstance(n, (ArrayAccess, StructAccess)) or (isinstance(n, UnaryOp) and n.op == '*')
                           for n in walk(loop.condition))
        writes_memory = any(isinstance(n, (Assignment, UpdateExpression)) and
                            (not isinstance(n.target, Identifier) or n.target.name in self.address_taken)
                            for n in nodes)
        indirect = reads_memory and writes_memory
        if not cond_vars or cond_vars & (changed | self.address_taken) or can_exit or calls or indirect:
            return False

        listed = ", ".join(f"'{v}'" for v in sorted(cond_vars))
        msg = (f"Possible infinite loop on line {loop.line}: the condition uses {listed}, "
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
            var, sign, other = cond.left.name, '+' if up else '-', cond.right
        elif isinstance(cond.right, Identifier):
            var, sign, other = cond.right.name, '-' if up else '+', cond.left
        else:
            return None, None
        if var in names(other):  # `x <= x`: changing x moves both sides
            return None, None
        if not (isinstance(body, Block) and body.statements) or isinstance(body.statements[-1], COMPOUND):
            return None, None
        if any(isinstance(s, VarDeclaration) and s.var_name == var for s in body.statements):
            return None, None  # the added line would change the body's own `int var`, not the condition's
        if any(isinstance(n, ContinueStatement) for n in walk(body, into_loops=False)):
            return None, None  # a `continue` would skip a line added at the end of the body
        line_no = body.statements[-1].line
        text = self.lines[line_no - 1] if 1 <= line_no <= len(self.lines) else ''
        # Only when the last statement ends on its own line (its last token there is the `;`, so a
        # `;` inside a comment does not count) and no brace shares it, so the line lands inside the body.
        on_line = [t.type for t in self.tokens if t.line == line_no]
        if not on_line or on_line[-1] != TokenType.SEMICOLON or {TokenType.LBRACE, TokenType.RBRACE} & set(on_line):
            return None, None
        indent = text[:len(text) - len(text.lstrip())]
        return line_no, f"{indent}{var} = {var} {sign} 1;"

    # --- rule 2: division by zero ---------------------------------------------------

    def visit_BinaryOp(self, node: BinaryOp):
        self.visit(node.left)
        if node.op in ('&&', '||'):  # the right side runs only when the left side was true (&&) / false (||)
            self._visit_guarded(nonzero_when(node.left, node.op == '&&'), node.right)
        else:
            self.visit(node.right)
        if node.op != '/' or self.issue_found:
            return
        right, toks, kind = node.right, self.tokens, self._kind
        if is_zero_literal(right):
            # only the `0` token right after this division's own `/`: not `(0)`, `00` or another `/ 0`
            zero = self._zero_token(lambda i: kind(i - 1) == TokenType.SLASH
                                    and (toks[i - 1].line, toks[i - 1].column) == (node.line, node.col))
            shown = "0" if right.value == "0" else f"{right.value}, which is 0 as a 32-bit int"
            self._report(f"Division by zero on line {node.line}: the divisor is the constant {shown}.", zero)
        elif isinstance(right, Identifier) and right.name in self.known_zero and right.name not in self.guarded:
            set_on = self.known_zero[right.name]

            def fits(i):  # `name = 0;` / `int name = 0;` on line set_on, not a field like `a.name = 0;`
                return (kind(i - 1) == TokenType.ASSIGN and kind(i - 2) == TokenType.IDENTIFIER
                        and toks[i - 2].value == right.name and toks[i - 2].line == set_on
                        and kind(i - 3) not in (TokenType.DOT, TokenType.ARROW)
                        and kind(i + 1) in (TokenType.SEMICOLON, TokenType.RPAREN))
            self._report(f"Possible division by zero on line {node.line}: '{right.name}' still holds "
                         f"the 0 assigned on line {set_on}.", self._zero_token(fits))
