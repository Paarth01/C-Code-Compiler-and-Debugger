"""
Syntactic Definitions separating Data Structures away from core Parsing algorithmic engines natively.
Establishes the hierarchical blueprints required by subsequent Optimization and Validation compilation layers.
"""
from typing import List, Optional

class ASTNode:
    """Core inheritance base ensuring telemetry lines trace smoothly downstream automatically."""
    def __init__(self, line: int = 1):
        self.line = line

    def get_tree_lines(self) -> List[str]:
        raise NotImplementedError

def format_tree(name: str, fields: List[tuple]) -> List[str]:
    """Universal graphing logic constructing explicit visual representations safely."""
    lines = [name]
    for i, (key, val) in enumerate(fields):
        is_last = (i == len(fields) - 1)
        prefix = "└── " if is_last else "├── "
        child_prefix = "    " if is_last else "│   "
        
        if isinstance(val, ASTNode):
            val_lines = val.get_tree_lines()
            if len(val_lines) == 1:
                lines.append(prefix + key + ": " + val_lines[0])
            else:
                lines.append(prefix + key + ": " + val_lines[0])
                for line in val_lines[1:]:
                    lines.append(child_prefix + line)
        else:
            lines.append(prefix + f"{key}: {val}")
    return lines

# === High Level Execution Groupings ===

class Program(ASTNode):
    def __init__(self, statements: List[ASTNode], line: int = 1):
        super().__init__(line)
        self.statements = statements

    def get_tree_lines(self):
        if not self.statements:
            return ["Program (Empty)"]
        fields = [(f"Stmt {i}", s) for i, s in enumerate(self.statements)]
        return format_tree("Program", fields)

class Block(ASTNode):
    def __init__(self, statements: List[ASTNode], line: int):
        super().__init__(line)
        self.statements = statements

    def get_tree_lines(self):
        fields = [(f"Stmt {i}", s) for i, s in enumerate(self.statements)]
        return format_tree("Block", fields)

# === Control Flow Definitions ===

class IfStatement(ASTNode):
    def __init__(self, condition: ASTNode, then_branch: ASTNode, else_branch: Optional[ASTNode], line: int):
        super().__init__(line)
        self.condition = condition
        self.then_branch = then_branch
        self.else_branch = else_branch

    def get_tree_lines(self):
        fields = [("Condition", self.condition), ("Then", self.then_branch)]
        if self.else_branch:
            fields.append(("Else", self.else_branch))
        return format_tree("IfStatement", fields)

class WhileStatement(ASTNode):
    def __init__(self, condition: ASTNode, body: ASTNode, line: int):
        super().__init__(line)
        self.condition = condition
        self.body = body

    def get_tree_lines(self):
        return format_tree("WhileStatement", [("Condition", self.condition), ("Body", self.body)])

class ForStatement(ASTNode):
    def __init__(self, init: Optional[ASTNode], condition: Optional[ASTNode], update: Optional[ASTNode], body: ASTNode, line: int):
        super().__init__(line)
        self.init = init
        self.condition = condition
        self.update = update
        self.body = body

    def get_tree_lines(self):
        fields = []
        if self.init: fields.append(("Init", self.init))
        if self.condition: fields.append(("Condition", self.condition))
        if self.update: fields.append(("Update", self.update))
        fields.append(("Body", self.body))
        return format_tree("ForStatement", fields)

class BreakStatement(ASTNode):
    def get_tree_lines(self):
        return ["BreakStatement"]

class ContinueStatement(ASTNode):
    def get_tree_lines(self):
        return ["ContinueStatement"]

# === Structural Memory Definitions ===

class VarDeclaration(ASTNode):
    def __init__(self, type_str: str, var_name: str, value: Optional[ASTNode], line: int, array_size_expr: Optional[ASTNode] = None):
        super().__init__(line)
        self.type_str = type_str     # Represents explicitly defined memory spaces (e.g., INT)
        self.var_name = var_name
        self.value = value
        self.array_size_expr = array_size_expr

    def get_tree_lines(self):
        type_rep = f"{self.type_str}[]" if self.array_size_expr else self.type_str
        fields = [("Type", type_rep), ("Variable", self.var_name)]
        if self.value:
            fields.append(("Value", self.value))
        return format_tree("VarDeclaration", fields)

class StructDeclaration(ASTNode):
    def __init__(self, name: str, fields: List[tuple], line: int):
        super().__init__(line)
        self.name = name
        self.fields = fields # list of (type_str, field_name)
    def get_tree_lines(self):
        f = [("Name", self.name)]
        for t, n in self.fields:
            f.append((f"Field ({t})", str(n)))
        return format_tree("StructDeclaration", f)
        
class StructAccess(ASTNode):
    def __init__(self, object_node: ASTNode, field_name: str, is_pointer: bool, line: int):
        super().__init__(line)
        self.object_node = object_node
        self.field_name = field_name
        self.is_pointer = is_pointer # -> vs .
    def get_tree_lines(self):
        op = "->" if self.is_pointer else "."
        return format_tree(f"StructAccess({op}{self.field_name})", [("Object", self.object_node)])

class ArrayAccess(ASTNode):
    def __init__(self, array_node: ASTNode, index_node: ASTNode, line: int):
        super().__init__(line)
        self.array_node = array_node
        self.index_node = index_node
    def get_tree_lines(self):
        return format_tree("ArrayAccess", [("Array", self.array_node), ("Index", self.index_node)])

class Assignment(ASTNode):
    def __init__(self, target: ASTNode, value: ASTNode, line: int):
        super().__init__(line)
        self.target = target
        self.value = value

    def get_tree_lines(self):
        return format_tree("Assignment", [("Target", self.target), ("Value", self.value)])

# === Functional Boundaries ===

class FunctionDeclaration(ASTNode):
    def __init__(self, return_type: str, name: str, params: List[tuple], body: Block, line: int):
        super().__init__(line)
        self.return_type = return_type
        self.name = name
        self.params = params  # Handled as tuples bridging external types directly
        self.body = body

    def get_tree_lines(self):
        fields = [("Name", self.name), ("Return", self.return_type), 
                 ("Params", str(self.params)), ("Body", self.body)]
        return format_tree("FunctionDecl", fields)

class ReturnStatement(ASTNode):
    def __init__(self, value: Optional[ASTNode], line: int):
        super().__init__(line)
        self.value = value

    def get_tree_lines(self):
        fields = []
        if self.value:
            fields.append(("Value", self.value))
        return format_tree("Return", fields)

class FunctionCall(ASTNode):
    def __init__(self, name: str, args: List[ASTNode], line: int):
        super().__init__(line)
        self.name = name
        self.args = args

    def get_tree_lines(self):
        fields = [(f"Arg {i}", arg) for i, arg in enumerate(self.args)]
        return format_tree(f"Call({self.name})", fields)

# === Core Binary and Endpoint Math Types ===

class BinaryOp(ASTNode):
    def __init__(self, left: ASTNode, op: str, right: ASTNode, line: int, col: Optional[int] = None):
        super().__init__(line)
        self.left = left
        self.op = op
        self.right = right
        self.col = col  # column of the operator token, so a check can find this exact `/`

    def get_tree_lines(self):
        return format_tree(f"BinaryOp({self.op})", [("Left", self.left), ("Right", self.right)])

class UpdateExpression(ASTNode):
    def __init__(self, target: ASTNode, op: str, is_prefix: bool, line: int):
        super().__init__(line)
        self.target = target
        self.op = op
        self.is_prefix = is_prefix

    def get_tree_lines(self):
        t = "Prefix" if self.is_prefix else "Postfix"
        return format_tree(f"UpdateExp({self.op}, {t})", [("Target", self.target)])

class UnaryOp(ASTNode):
    def __init__(self, op: str, right: ASTNode, line: int):
        super().__init__(line)
        self.op = op
        self.right = right
        
    def get_tree_lines(self):
        return format_tree(f"UnaryOp({self.op})", [("Right", self.right)])

class Literal(ASTNode):
    def __init__(self, value: str, line: int):
        super().__init__(line)
        self.value = value
    def get_tree_lines(self): return [str(self.value)]

class Identifier(ASTNode):
    def __init__(self, name: str, line: int):
        super().__init__(line)
        self.name = name
    def get_tree_lines(self): return [str(self.name)]
