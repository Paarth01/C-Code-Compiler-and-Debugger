"""
Optimizer Module
================
A natively extensible abstract traversal pass minimizing hardware execution burdens laterally.
It resolves explicit constant arithmetic at compile-time intercepting logic trees safely.

Future Extensibility Hooks:
- Dead Code Elimination (trimming un-reachably pathed branch ASTs post 'return').
"""

from ast_nodes import BinaryOp, Literal, Identifier, ASTNode
from virtual_machine import c_div, wrap32

class ConstantFolder:
    """AST Traverse pass mathematically trimming pre-computable literals prior to IR scaling."""
    def optimize(self, node: ASTNode) -> ASTNode:
        method_name = 'visit_' + type(node).__name__
        visitor = getattr(self, method_name, self.generic_visit)
        return visitor(node)

    def generic_visit(self, node: ASTNode):
        """Fold inside every child node (function bodies, blocks, loops, calls, ...)."""
        for name, value in vars(node).items():
            if isinstance(value, ASTNode):
                setattr(node, name, self.optimize(value))
            elif isinstance(value, list):
                setattr(node, name, [self.optimize(v) if isinstance(v, ASTNode) else v for v in value])
        return node

    # Only a BinaryOp folds into a Literal, and a BinaryOp is never an lvalue, so generic_visit
    # can fold inside assignment targets (`a[1 + 1] = 5`) and array sizes without breaking them.

    def visit_BinaryOp(self, node: BinaryOp):
        node.left = self.optimize(node.left)
        node.right = self.optimize(node.right)

        # Trims explicitly static integer logic loops saving runtime calculation parameters
        if isinstance(node.left, Literal) and isinstance(node.right, Literal):
            try:
                # Wrapped as LOAD_CONST wraps them, so folding never changes the result (2147483648 / 2).
                left_val = wrap32(int(node.left.value))
                right_val = wrap32(int(node.right.value))
                if node.op == '+': return Literal(str(wrap32(left_val + right_val)), line=node.line)
                elif node.op == '-': return Literal(str(wrap32(left_val - right_val)), line=node.line)
                elif node.op == '*': return Literal(str(wrap32(left_val * right_val)), line=node.line)
                elif node.op == '/':
                    if right_val != 0:
                        return Literal(str(c_div(left_val, right_val)), line=node.line)
            except Exception:
                pass # Bypass failures allowing runtime handling cleanly

        return node

    def visit_Literal(self, node: Literal): return node
    def visit_Identifier(self, node: Identifier): return node
