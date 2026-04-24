"""
Lexical Structural Bindings.
Contains Enum Maps explicitly outlining the string values recognized natively across scanning boundaries.
"""
from enum import Enum

class TokenType(Enum):
    """Primary definition registry spanning keywords, logical boundaries, and dynamic mathematical limits."""
    # Data Boundaries
    NUMBER = "NUMBER"
    IDENTIFIER = "IDENTIFIER"
    STRING = "STRING"
    
    # Types & Keywords
    INT = "INT"
    STRUCT = "STRUCT"
    IF = "IF"
    ELSE = "ELSE"
    WHILE = "WHILE"
    FOR = "FOR"
    BREAK = "BREAK"
    CONTINUE = "CONTINUE"
    RETURN = "RETURN"
    
    # Operators
    ASSIGN = "ASSIGN"
    PLUS = "PLUS"
    MINUS = "MINUS"
    STAR = "STAR"
    SLASH = "SLASH"
    EQUALS = "EQUALS"
    NOT_EQUALS = "NOT_EQUALS"
    LESS = "LESS"
    LESS_EQUAL = "LESS_EQUAL"
    GREATER = "GREATER"
    GREATER_EQUAL = "GREATER_EQUAL"
    NOT = "NOT"
    AND = "AND"
    OR = "OR"
    PLUS_PLUS = "PLUS_PLUS"
    MINUS_MINUS = "MINUS_MINUS"
    AMPERSAND = "AMPERSAND"
    DOT = "DOT"
    ARROW = "ARROW"
    
    # Syntax Formations
    SEMICOLON = "SEMICOLON"
    LBRACE = "LBRACE"
    RBRACE = "RBRACE"
    LPAREN = "LPAREN"
    RPAREN = "RPAREN"
    LBRACKET = "LBRACKET"
    RBRACKET = "RBRACKET"
    COMMA = "COMMA"
    
    # Special / Meta Hooks
    INVALID = "INVALID"
    EOF = "EOF"

class Token:
    """Holds fundamental discrete string payload structures post-Regex stripping."""
    def __init__(self, type_: TokenType, value: str, line: int = 1, column: int = 1):
        self.type = type_
        self.value = value
        self.line = line
        self.column = column

    def __repr__(self):
        return f"Token({self.type.name}, '{self.value}', Ln:{self.line}, Col:{self.column})"
