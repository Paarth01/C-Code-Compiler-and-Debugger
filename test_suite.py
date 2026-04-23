import unittest

from lexer import Lexer
from mini_parser import Parser
from semantic import SemanticAnalyzer
from ir_generator import IRGenerator
from virtual_machine import VirtualMachine
from exceptions import LexerError, ParseError, SemanticError, VMError

def compile_and_run(source_code):
    """Utility wrapper passing raw code directly down into evaluated hardware memory."""
    lexer = Lexer(source_code)
    tokens = lexer.tokenize()
    
    parser = Parser(tokens)
    ast = parser.parse_program()
    
    from optimizer import ConstantFolder
    folder = ConstantFolder()
    op_ast = folder.optimize(ast)
    
    analyzer = SemanticAnalyzer()
    analyzer.analyze(op_ast)
    
    generator = IRGenerator()
    instructions = generator.generate(op_ast)
    
    vm = VirtualMachine(instructions)
    vm.execute()
    return vm.global_memory

class TestMiniCCompiler(unittest.TestCase):

    # 1. Valid Program Testing
    def test_valid_basic_arithmetic(self):
        code = "int a = 10; int b = 5; int result = a + b * 2;"
        memory = compile_and_run(code)
        self.assertEqual(memory['result'], 20)
        self.assertEqual(memory['a'], 10)
        self.assertEqual(memory['b'], 5)

    def test_valid_chained_assignment(self):
        code = "int x = 100; x = x - 50; x = x / 2;"
        memory = compile_and_run(code)
        self.assertEqual(memory['x'], 25)

    # 2. Syntax/Lexical Errors Testing
    def test_lexical_error_untracked_symbol(self):
        code = "int a = 5; # invalid"
        with self.assertRaises(LexerError) as context:
            compile_and_run(code)
        self.assertIn("Lexical Error", str(context.exception))

    def test_syntax_error_missing_semicolon(self):
        code = "int a = 5"
        with self.assertRaises(ParseError) as context:
            compile_and_run(code)
        self.assertIn("Expected ';'", str(context.exception))

    def test_syntax_error_mismatched_parens(self):
        code = "int a = (5 + 2;"
        with self.assertRaises(ParseError) as context:
            compile_and_run(code)
        self.assertIn("Expected ')'", str(context.exception))

    # 3. Semantic Validation Testing (Environment/Scope Mapping)
    def test_semantic_error_undeclared_variable(self):
        code = "a = 5;"
        with self.assertRaises(SemanticError) as context:
            compile_and_run(code)
        self.assertIn("Undeclared variable", str(context.exception))

    def test_semantic_error_duplicate_declaration(self):
        code = "int a = 5; int a = 10;"
        with self.assertRaises(SemanticError) as context:
            compile_and_run(code)
        self.assertIn("Duplicate declaration", str(context.exception))

    def test_runtime_error_uninitialized_operation(self):
        code = "int a; int b = a + 5;"
        with self.assertRaises(VMError) as context:
            compile_and_run(code)
        self.assertIn("not found natively in memory scopes.", str(context.exception))

    # 4. Runtime Integrity Tests
    def test_runtime_error_divide_by_zero(self):
        code = "int a = 5; int b = 0; int result = a / b;"
        with self.assertRaises(VMError) as context:
            compile_and_run(code)
        self.assertIn("explicit zero bounds.", str(context.exception))

    # 5. Edge Constraints Testing
    def test_edge_case_complex_nested_math(self):
        # Emulating standard precedence rules strictly testing recursive boundaries
        code = "int a = 10 - 2 * (3 + 1);" # 10 - 2 * 4 = 10 - 8 = 2
        memory = compile_and_run(code)
        self.assertEqual(memory['a'], 2)

    def test_edge_case_empty_program(self):
        code = ""
        memory = compile_and_run(code)
        self.assertEqual(memory, {})

    def test_edge_case_extreme_whitespace(self):
        code = '''
            int 
               a 
                 = 
                 5
                 ; 
        '''
        memory = compile_and_run(code)
        self.assertEqual(memory['a'], 5)

if __name__ == '__main__':
    # Stream test data smoothly displaying results graphically automatically 
    unittest.main(verbosity=2)
