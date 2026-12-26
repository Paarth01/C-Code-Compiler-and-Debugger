"""
Syntax Parser Module
====================
Constructs mathematical representations transforming a linear Token stream
into a navigable Abstract Syntax Tree (AST) utilizing standard LL(1) 
Top-Down Recursive Descent parsing principles.

Algorithms explicitly model operator precedence intrinsically scaling structural hierarchies identically to GCC behaviors natively.
"""

from typing import List
from tokens import Token, TokenType
from exceptions import ParseError

# Isolate internal structural representations securely targeting decoupled nodes.
from ast_nodes import (
    ASTNode, Program, Block, IfStatement, WhileStatement, FunctionDeclaration,
    ReturnStatement, FunctionCall, VarDeclaration, Assignment, BinaryOp, UnaryOp, Literal, Identifier,
    StructDeclaration, StructAccess, ArrayAccess, ForStatement, BreakStatement, ContinueStatement, UpdateExpression
)

class Parser:
    """
    LL(1) Recursive Descent Compiler Evaluator matching strictly standard C Precedence loops natively.
    """
    def __init__(self, tokens: List[Token]):
        self.tokens = tokens
        self.pos = 0

    def peek(self) -> Token:
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return Token(TokenType.EOF, "EOF", -1, -1)
        
    def previous(self) -> Token:
        return self.tokens[self.pos - 1]

    def advance(self) -> Token:
        if self.pos < len(self.tokens):
            self.pos += 1
        return self.previous()

    def match(self, *types: TokenType) -> bool:
        """Looks implicitly natively resolving matching evaluations conditionally checking boundaries."""
        for t in types:
            if self.peek().type == t:
                self.advance()
                return True
        return False

    def consume(self, type_: TokenType, message: str) -> Token:
        """Hard asserts a valid token structure expecting strict matching sequences cleanly."""
        if self.peek().type == type_:
            return self.advance()
        token = self.peek()
        error_msg = f"Syntax Error at line {token.line}, col {token.column}: {message}. " \
                    f"Found '{token.value}'."
        raise ParseError(error_msg)

    # --- Gateway Roots ---
    
    def parse_program(self) -> Program:
        """Root initialization branch spanning overarching memory boundaries natively."""
        statements = []
        while self.pos < len(self.tokens):
            statements.append(self.parse_statement_or_decl())
        return Program(statements, line=1)

    # --- Decoupling Subroutines ---
    
    def parse_statement_or_decl(self) -> ASTNode:
        """Evaluates explicitly isolating declarations towards frameworks globally."""
        if self.match(TokenType.STRUCT):
            ident_token = self.consume(TokenType.IDENTIFIER, "Expected struct name")
            if self.match(TokenType.LBRACE):
                fields = []
                while not self.match(TokenType.RBRACE):
                    self.consume(TokenType.INT, "Structs currently support 'int' or 'int*'")
                    f_type = "INT"
                    while self.match(TokenType.STAR): f_type += "*"
                    f_name = self.consume(TokenType.IDENTIFIER, "Expected field name").value
                    self.consume(TokenType.SEMICOLON, "Expected ';' after field declaration")
                    fields.append((f_type, f_name))
                self.consume(TokenType.SEMICOLON, "Expected ';' after struct definition")
                return StructDeclaration(ident_token.value, fields, line=ident_token.line)
            else:
                # struct variable declaration. e.g. struct Point p;
                type_str = f"STRUCT {ident_token.value}"
                var_ident = self.consume(TokenType.IDENTIFIER, "Expected variable name")
                return self.parse_var_declaration_tail(type_str, var_ident)

        if self.match(TokenType.INT):
            type_str = "INT"
            while self.match(TokenType.STAR):
                type_str += "*"
            ident_token = self.consume(TokenType.IDENTIFIER, "Expected identifier after type declaration")
            
            # Decouple Functions overriding explicit parameters
            if self.match(TokenType.LPAREN):
                return self.parse_function_declaration(type_str, ident_token)
            else:
                return self.parse_var_declaration_tail(type_str, ident_token)
                
        return self.parse_statement()

    def parse_statement(self) -> ASTNode:
        """Orchestrates loop boundaries, logic controls, and inline evaluations."""
        if self.match(TokenType.IF): return self.parse_if()
        if self.match(TokenType.WHILE): return self.parse_while()
        if self.match(TokenType.FOR): return self.parse_for()
        if self.match(TokenType.BREAK): return self.parse_break()
        if self.match(TokenType.CONTINUE): return self.parse_continue()
        if self.match(TokenType.RETURN): return self.parse_return()
        if self.match(TokenType.LBRACE): return self.parse_block()
        
        # Standalone generic operations or assignments testing limits natively
        expr = self.parse_expression()
        if self.match(TokenType.ASSIGN):
            val = self.parse_expression()
            self.consume(TokenType.SEMICOLON, "Expected ';' after assignment")
            return Assignment(expr, val, line=expr.line)
            
        self.consume(TokenType.SEMICOLON, "Expected ';' after expression")
        return expr

    # --- Scope Logic & Loops ---
    
    def parse_block(self) -> Block:
        """Consumes entire braced sequences natively aggregating instructions cleanly."""
        line_num = self.previous().line
        statements = []
        while not self.match(TokenType.RBRACE) and self.pos < len(self.tokens):
            statements.append(self.parse_statement_or_decl())
            
        if self.previous().type != TokenType.RBRACE:
            raise ParseError(f"Syntax Error: Unclosed block starting at line {line_num}.")
        return Block(statements, line=line_num)
        
    def parse_if(self) -> IfStatement:
        line_num = self.previous().line
        self.consume(TokenType.LPAREN, "Expected '(' after 'if'")
        condition = self.parse_expression()
        self.consume(TokenType.RPAREN, "Expected ')' after if condition")
        
        then_branch = self.parse_statement()
        else_branch = None
        if self.match(TokenType.ELSE):
            else_branch = self.parse_statement()
            
        return IfStatement(condition, then_branch, else_branch, line=line_num)

    def parse_while(self) -> WhileStatement:
        line_num = self.previous().line
        self.consume(TokenType.LPAREN, "Expected '(' after 'while'")
        condition = self.parse_expression()
        self.consume(TokenType.RPAREN, "Expected ')' after condition")
        body = self.parse_statement()
        return WhileStatement(condition, body, line=line_num)

    def parse_for(self) -> ForStatement:
        line_num = self.previous().line
        self.consume(TokenType.LPAREN, "Expected '(' after 'for'")
        
        init = None
        if not self.match(TokenType.SEMICOLON):
            init = self.parse_statement_or_decl()
            
        condition = None
        if not self.match(TokenType.SEMICOLON):
            condition = self.parse_expression()
            self.consume(TokenType.SEMICOLON, "Expected ';' after loop condition")
            
        update = None
        if not self.peek().type == TokenType.RPAREN:
            update = self.parse_expression()
            if self.match(TokenType.ASSIGN):  # `i = i + 1` is an assignment, not an expression, here
                update = Assignment(update, self.parse_expression(), line=update.line)
        self.consume(TokenType.RPAREN, "Expected ')' after for clauses")
        
        body = self.parse_statement()
        return ForStatement(init, condition, update, body, line=line_num)

    def parse_break(self) -> BreakStatement:
        line_num = self.previous().line
        self.consume(TokenType.SEMICOLON, "Expected ';' after break")
        return BreakStatement(line=line_num)

    def parse_continue(self) -> ContinueStatement:
        line_num = self.previous().line
        self.consume(TokenType.SEMICOLON, "Expected ';' after continue")
        return ContinueStatement(line=line_num)

    def parse_return(self) -> ReturnStatement:
        line_num = self.previous().line
        val = None
        if not self.peek().type == TokenType.SEMICOLON:
            val = self.parse_expression()
        self.consume(TokenType.SEMICOLON, "Expected ';' after return")
        return ReturnStatement(val, line=line_num)

    # --- Initialization Definitions ---
    
    def parse_function_declaration(self, return_type: str, ident_token: Token) -> FunctionDeclaration:
        """Handles formal bounds resolving explicit memory parameter payloads cleanly."""
        name = ident_token.value
        line_num = ident_token.line
        
        params = []
        if not self.peek().type == TokenType.RPAREN:
            while True:
                self.consume(TokenType.INT, "Functions currently only support 'int' or 'int*' parameters")
                p_type = "INT"
                while self.match(TokenType.STAR):
                    p_type += "*"
                p_name = self.consume(TokenType.IDENTIFIER, "Expected parameter name").value
                params.append((p_type, p_name))
                if not self.match(TokenType.COMMA):
                    break
                    
        self.consume(TokenType.RPAREN, "Expected ')' after parameters")
        self.consume(TokenType.LBRACE, "Expected '{' before function body")
        body = self.parse_block()
        
        return FunctionDeclaration(return_type, name, params, body, line=line_num)

    def parse_var_declaration_tail(self, type_str: str, ident_token: Token) -> VarDeclaration:
        name = ident_token.value
        line_num = ident_token.line
        array_size_expr = None
        if self.match(TokenType.LBRACKET):
            array_size_expr = self.parse_expression()
            self.consume(TokenType.RBRACKET, "Expected ']'")
            
        value = None
        if self.match(TokenType.ASSIGN):
            value = self.parse_expression()
        self.consume(TokenType.SEMICOLON, "Expected ';' after variable declaration")
        return VarDeclaration(type_str, name, value, line=line_num, array_size_expr=array_size_expr)

    # --- Evaluated Mathematical AST Logic Scaling (Precedence Traversing) ---
    # Standard precedence rules climb upwards resolving mathematically properly.
    
    def parse_expression(self) -> ASTNode:
        return self.parse_logical_or()

    def parse_logical_or(self) -> ASTNode:
        left = self.parse_logical_and()
        while self.match(TokenType.OR):
            op_t = self.previous()
            right = self.parse_logical_and()
            left = BinaryOp(left, op_t.value, right, line=op_t.line, col=op_t.column)
        return left

    def parse_logical_and(self) -> ASTNode:
        left = self.parse_equality()
        while self.match(TokenType.AND):
            op_t = self.previous()
            right = self.parse_equality()
            left = BinaryOp(left, op_t.value, right, line=op_t.line, col=op_t.column)
        return left
        
    def parse_equality(self) -> ASTNode:
        left = self.parse_relational()
        while self.match(TokenType.EQUALS, TokenType.NOT_EQUALS):
            op_t = self.previous()
            right = self.parse_relational()
            left = BinaryOp(left, op_t.value, right, line=op_t.line, col=op_t.column)
        return left
        
    def parse_relational(self) -> ASTNode:
        left = self.parse_additive()
        while self.match(TokenType.LESS, TokenType.GREATER, TokenType.LESS_EQUAL, TokenType.GREATER_EQUAL):
            op_t = self.previous()
            right = self.parse_additive()
            left = BinaryOp(left, op_t.value, right, line=op_t.line, col=op_t.column)
        return left

    def parse_additive(self) -> ASTNode:
        left = self.parse_multiplicative()
        while self.match(TokenType.PLUS, TokenType.MINUS):
            op_t = self.previous()
            right = self.parse_multiplicative()
            left = BinaryOp(left, op_t.value, right, line=op_t.line, col=op_t.column)
        return left

    def parse_multiplicative(self) -> ASTNode:
        left = self.parse_unary()
        while self.match(TokenType.STAR, TokenType.SLASH):
            op_t = self.previous()
            right = self.parse_unary()
            left = BinaryOp(left, op_t.value, right, line=op_t.line, col=op_t.column)
        return left

    def parse_unary(self) -> ASTNode:
        if self.match(TokenType.STAR):
            op_t = self.previous()
            return UnaryOp('*', self.parse_unary(), line=op_t.line)
        if self.match(TokenType.AMPERSAND):
            op_t = self.previous()
            return UnaryOp('&', self.parse_unary(), line=op_t.line)
        if self.match(TokenType.NOT):
            op_t = self.previous()
            return UnaryOp('!', self.parse_unary(), line=op_t.line)
        if self.match(TokenType.PLUS_PLUS):
            op_t = self.previous()
            return UpdateExpression(self.parse_unary(), '++', is_prefix=True, line=op_t.line)
        if self.match(TokenType.MINUS_MINUS):
            op_t = self.previous()
            return UpdateExpression(self.parse_unary(), '--', is_prefix=True, line=op_t.line)
        return self.parse_postfix()

    def parse_postfix(self) -> ASTNode:
        expr = self.parse_primary()
        while True:
            if self.match(TokenType.LBRACKET):
                index = self.parse_expression()
                self.consume(TokenType.RBRACKET, "Expected ']' after array index")
                expr = ArrayAccess(expr, index, line=expr.line)
            elif self.match(TokenType.DOT):
                field = self.consume(TokenType.IDENTIFIER, "Expected field name after '.'").value
                expr = StructAccess(expr, field, False, line=expr.line)
            elif self.match(TokenType.ARROW):
                field = self.consume(TokenType.IDENTIFIER, "Expected field name after '->'").value
                expr = StructAccess(expr, field, True, line=expr.line)
            elif self.match(TokenType.PLUS_PLUS):
                expr = UpdateExpression(expr, '++', is_prefix=False, line=self.previous().line)
            elif self.match(TokenType.MINUS_MINUS):
                expr = UpdateExpression(expr, '--', is_prefix=False, line=self.previous().line)
            else:
                break
        return expr

    def parse_primary(self) -> ASTNode:
        """Leaf Node generator matching endpoints, functions, and deeply enclosed contexts."""
        if self.match(TokenType.NUMBER):
            return Literal(self.previous().value, line=self.previous().line)
        if self.match(TokenType.STRING):
            # Keep the quotes: they mark the value as a string all the way to the VM, so "007"
            # or " 0" is never read as a number. (semantic.py and PRINT rely on them.)
            return Literal(f'"{self.previous().value}"', line=self.previous().line)
            
        if self.match(TokenType.IDENTIFIER):
            ident_t = self.previous()
            # Intercept functional sequences automatically bridging logic bounds
            if self.match(TokenType.LPAREN):
                args = []
                if not self.peek().type == TokenType.RPAREN:
                    while True:
                        args.append(self.parse_expression())
                        if not self.match(TokenType.COMMA): break
                self.consume(TokenType.RPAREN, "Expected ')' after function arguments")
                return FunctionCall(ident_t.value, args, line=ident_t.line)
                
            return Identifier(ident_t.value, line=ident_t.line)
            
        if self.match(TokenType.LPAREN):
            # Inner scopes mathematically recursively evaluated
            expr = self.parse_expression()
            self.consume(TokenType.RPAREN, "Expected ')' after expression")
            return expr
            
        token = self.peek()
        raise ParseError(f"Syntax Error at line {token.line}, col {token.column}: Expected expression. Found '{token.value}'.")
