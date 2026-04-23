"""
Central Exception Hierarchy tracking compilation breakdowns universally.
Categorizes structural errors securely for the Debugger and CLI layers.
"""

class CompilerError(Exception):
    """Base framework error allowing blanket programmatic crash interception."""
    pass

class LexerError(CompilerError):
    """Raised natively when scanning unrecognized sequence characters."""
    pass

class ParseError(CompilerError):
    """Raised natively when structural validation blocks fail to map symbols synchronously."""
    pass

class SemanticError(CompilerError):
    """Raised when logical bounds (types, arity, scope shadowing) contradict strictly."""
    pass

class VMError(CompilerError):
    """Raised during active execution processing mathematically or internally."""
    pass
