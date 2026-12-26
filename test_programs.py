"""
End-to-end tests: compile whole C programs (functions, loops, pointers, structs) and check
what they print. Each regression test names the bug it guards.
"""
import unittest

from ir_generator import IRGenerator
from lexer import Lexer
from mini_parser import Parser
from optimizer import ConstantFolder
from semantic import SemanticAnalyzer
from virtual_machine import VirtualMachine


def build(source: str) -> list:
    ast = ConstantFolder().optimize(Parser(Lexer(source).tokenize()).parse_program())
    SemanticAnalyzer().analyze(ast)
    return IRGenerator().generate(ast)


def run(source: str, max_steps: int = 100_000) -> VirtualMachine:
    vm = VirtualMachine(build(source))
    steps = 0
    while vm.step():
        steps += 1
        if steps > max_steps:
            raise AssertionError("program did not halt")
    return vm


def output(source: str) -> str:
    return "".join(run(source).stdout)


class TestStackDiscipline(unittest.TestCase):
    """Expression statements used to leave their value on the shared operand stack."""

    def test_for_loop_in_called_function_does_not_corrupt_printf(self):
        src = """
        int f() { int s = 0; for (int i = 0; i < 3; i++) { s = s + i; } return s + 3; }
        int main() { printf("%d", f()); return 0; }
        """
        self.assertEqual(output(src), "6")  # was "2"

    def test_programs_finish_with_an_empty_stack(self):
        src = """
        int g() { return 7; }
        int h() { }
        int main() {
            int i = 0;
            i++; ++i; g(); h(); printf("x");
            while (i < 5) i++;
            if (i == 5) g(); else h();
            for (i++; i < 9; i++) g();
            return 0;
        }
        """
        vm = run(src)
        self.assertEqual(vm.stack, [])
        self.assertEqual("".join(vm.stdout), "x")

    def test_function_without_return_value_yields_zero(self):
        src = "int h() { } int k() { return; } int main() { printf(\"%d %d\", h(), k()); return 0; }"
        self.assertEqual(output(src), "0 0")

    def test_printf_returns_the_number_of_characters(self):
        self.assertEqual(output('int main() { int n = printf("hello"); printf(" %d", n); return 0; }'), "hello 5")



class TestScopes(unittest.TestCase):
    """Assigning to a global inside a function used to create a new local instead."""

    def test_function_writes_a_global(self):
        src = "int g = 0; int setg() { g = 5; return 0; } int main() { setg(); printf(\"%d\", g); return 0; }"
        self.assertEqual(output(src), "5")  # was "0"

    def test_parameter_shadowing_a_global_leaves_the_global_alone(self):
        src = "int x = 1; int f(int x) { x = x + 10; return x; } int main() { printf(\"%d %d\", f(5), x); return 0; }"
        self.assertEqual(output(src), "15 1")

    def test_local_declaration_shadowing_a_global_leaves_the_global_alone(self):
        src = "int x = 1; int f() { int x = 3; x = 4; return x; } int main() { printf(\"%d %d\", f(), x); return 0; }"
        self.assertEqual(output(src), "4 1")

    def test_recursion_keeps_parameters_per_call(self):
        src = """
        int fact(int n) { if (n <= 1) return 1; return n * fact(n - 1); }
        int fib(int n) { if (n < 2) return n; return fib(n - 1) + fib(n - 2); }
        int main() { printf("%d %d", fact(5), fib(10)); return 0; }
        """
        self.assertEqual(output(src), "120 55")

    def test_address_of_a_parameter(self):
        src = "int f(int a) { int *p = &a; *p = 9; return a; } int main() { printf(\"%d\", f(1)); return 0; }"
        self.assertEqual(output(src), "9")


if __name__ == "__main__":
    unittest.main()
