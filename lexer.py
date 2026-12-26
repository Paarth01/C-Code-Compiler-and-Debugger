"""
Lexical Analyzer (Scanner / Tokenizer) Module
=============================================
This module represents the very first phase of the C compiler frontend.
It sweeps raw ASCII text files natively, extracting sequences safely mapping
character groupings down into explicit structured Token boundaries.

Future Scaling Hooks:
- Supports integrating native FLOAT numbers simply by catching '.' decimal evaluations.
- String sequences simply mandate `"` bounds tracking securely.
"""

from typing import List
from tokens import Token, TokenType
from exceptions import LexerError

DIGITS = "0123456789"  # not str.isdigit(), which also accepts '²' and other non-ASCII digits

class Lexer:
    """
    Evaluates linear characters and partitions substrings cleanly without abstract syntactic contextualization.
    """
    def __init__(self, source_code: str):
        self.source = source_code
        self.pos = 0          # Master character pointer
        self.line = 1         # Row telemetry tracking
        self.column = 1       # Offset bounds
    
    @property
    def current_char(self):
        if self.pos < len(self.source):
            return self.source[self.pos]
        return None
        
    def advance(self):
        """Steps mapping matrix forward dynamically evaluating explicit newline telemetry."""
        if self.current_char == '\n':
            self.line += 1
            self.column = 1
        else:
            self.column += 1
        self.pos += 1
        
    def skip_whitespace(self):
        while self.current_char is not None and self.current_char.isspace():
            self.advance()

    def skip_comment(self):
        while self.current_char is not None and self.current_char != '\n':
            self.advance()
            
    def number(self) -> Token:
        """
        Extracts contiguous numerical literals safely out of syntax.
        Expandable explicitly downstream towards FLOAT values checking.
        """
        start_col = self.column
        result = ""
        while self.current_char is not None and self.current_char in DIGITS:
            result += self.current_char
            self.advance()
        # As in C, a leading 0 makes the constant octal (010 == 8). The value is passed on in decimal.
        base = 8 if len(result) > 1 and result[0] == '0' else 10
        if base == 8 and any(c in '89' for c in result):
            raise LexerError(f"Lexical Error at line {self.line}, col {start_col}: invalid digit in octal constant '{result}'")
        try:
            value = str(int(result, base))
        except ValueError:  # beyond Python's int <-> str digit limit; the VM would fail on it later
            raise LexerError(f"Lexical Error at line {self.line}, col {start_col}: integer constant too large ({len(result)} digits)")
        return Token(TokenType.NUMBER, value, self.line, start_col)
        
    def string(self) -> Token:
        """
        Extracts contiguous text within double quotes.
        """
        start_col = self.column
        self.advance() # Skip the opening quote
        result = ""
        while self.current_char is not None and self.current_char != '"':
            if self.current_char == '\\':  # keep escapes raw for printf to decode; \" does not end the string
                result += self.current_char
                self.advance()
                if self.current_char is None:
                    break
            result += self.current_char
            self.advance()
            
        if self.current_char == '"':
            self.advance() # Skip closing quote
        else:
            raise LexerError(f"Lexical Error at line {self.line}, col {start_col}: unterminated string")
            
        return Token(TokenType.STRING, result, self.line, start_col)
        
    def identifier(self) -> Token:
        """
        Binds explicit Keyword logic or creates generalized standard string mappings linearly.
        """
        start_col = self.column
        result = ""
        while self.current_char is not None and (self.current_char.isalnum() or self.current_char == '_'):
            result += self.current_char
            self.advance()
            
        kwargs_map = {
            'int': TokenType.INT,
            'struct': TokenType.STRUCT,
            'if': TokenType.IF,
            'else': TokenType.ELSE,
            'while': TokenType.WHILE,
            'for': TokenType.FOR,
            'break': TokenType.BREAK,
            'continue': TokenType.CONTINUE,
            'return': TokenType.RETURN
        }
        
        token_type = kwargs_map.get(result, TokenType.IDENTIFIER)
        return Token(token_type, result, self.line, start_col)

    def tokenize(self) -> List[Token]:
        """
        Transmutes sequence text mapping straight into raw list payload securely evaluating limits universally.
        """
        tokens = []
        
        while self.current_char is not None:
            if self.current_char.isspace():
                self.skip_whitespace()
                continue
                
            if self.current_char in DIGITS:
                tokens.append(self.number())
                continue
                
            if self.current_char.isalpha() or self.current_char == '_':
                tokens.append(self.identifier())
                continue

            if self.current_char == '"':
                tokens.append(self.string())
                continue
                
            char = self.current_char
            start_col = self.column
            
            # --- Two-character operators evaluations ---
            if char == '/':
                self.advance()
                if self.current_char == '/':
                    self.advance()
                    self.skip_comment()
                    continue
                else:
                    tokens.append(Token(TokenType.SLASH, "/", self.line, start_col))
                    continue

            if char == '=':
                self.advance()
                if self.current_char == '=':
                    self.advance()
                    tokens.append(Token(TokenType.EQUALS, "==", self.line, start_col))
                else:
                    tokens.append(Token(TokenType.ASSIGN, "=", self.line, start_col))
                continue
                
            if char == '-':
                self.advance()
                if self.current_char == '>':
                    self.advance()
                    tokens.append(Token(TokenType.ARROW, "->", self.line, start_col))
                elif self.current_char == '-':
                    self.advance()
                    tokens.append(Token(TokenType.MINUS_MINUS, "--", self.line, start_col))
                else:
                    tokens.append(Token(TokenType.MINUS, "-", self.line, start_col))
                continue
                
            if char == '+':
                self.advance()
                if self.current_char == '+':
                    self.advance()
                    tokens.append(Token(TokenType.PLUS_PLUS, "++", self.line, start_col))
                else:
                    tokens.append(Token(TokenType.PLUS, "+", self.line, start_col))
                continue

            if char == '<':
                self.advance()
                if self.current_char == '=':
                    self.advance()
                    tokens.append(Token(TokenType.LESS_EQUAL, "<=", self.line, start_col))
                else:
                    tokens.append(Token(TokenType.LESS, "<", self.line, start_col))
                continue

            if char == '>':
                self.advance()
                if self.current_char == '=':
                    self.advance()
                    tokens.append(Token(TokenType.GREATER_EQUAL, ">=", self.line, start_col))
                else:
                    tokens.append(Token(TokenType.GREATER, ">", self.line, start_col))
                continue

            if char == '!':
                self.advance()
                if self.current_char == '=':
                    self.advance()
                    tokens.append(Token(TokenType.NOT_EQUALS, "!=", self.line, start_col))
                else:
                    tokens.append(Token(TokenType.NOT, "!", self.line, start_col))
                continue

            if char == '&':
                self.advance()
                if self.current_char == '&':
                    self.advance()
                    tokens.append(Token(TokenType.AND, "&&", self.line, start_col))
                else:
                    tokens.append(Token(TokenType.AMPERSAND, "&", self.line, start_col))
                continue

            if char == '|':
                self.advance()
                if self.current_char == '|':
                    self.advance()
                    tokens.append(Token(TokenType.OR, "||", self.line, start_col))
                else:
                    raise LexerError(f"Lexical Error at line {self.line}, col {start_col}: expected '||', found '|'")
                continue
                
            # --- Single Character Operands ---
            single_char_map = {
                '*': TokenType.STAR,
                ';': TokenType.SEMICOLON,
                '{': TokenType.LBRACE,
                '}': TokenType.RBRACE,
                '(': TokenType.LPAREN,
                ')': TokenType.RPAREN,
                '[': TokenType.LBRACKET,
                ']': TokenType.RBRACKET,
                ',': TokenType.COMMA,
                '.': TokenType.DOT,
            }
            
            if char in single_char_map:
                tokens.append(Token(single_char_map[char], char, self.line, start_col))
                self.advance()
                continue
                
            # Structural failure explicitly bounding unrecognized execution contexts dynamically.
            raise LexerError(f"Lexical Error at line {self.line}, col {start_col}: unexpected character '{char}'")

        return tokens
