"""
End-to-end tests: compile whole C programs (functions, loops, pointers, structs) and check
what they print. Each regression test names the bug it guards.
"""
import contextlib
import io
import threading
import unittest

from debugger import DebuggerCLI
from exceptions import VMError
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


def debug(source: str, *commands: str, timeout: float = 5.0) -> tuple:
    """Run debugger commands; fail (instead of hanging the suite) if they don't return."""
    dbg = DebuggerCLI(VirtualMachine(build(source)))
    buf = io.StringIO()

    def go():
        with contextlib.redirect_stdout(buf):
            for c in commands:
                dbg.onecmd(c)

    t = threading.Thread(target=go, daemon=True)
    t.start()
    t.join(timeout)
    if t.is_alive():
        raise AssertionError(f"debugger commands {commands} did not return")
    return dbg, buf.getvalue()


class TestHaltAndDebugger(unittest.TestCase):
    """HALT left ip on itself, so the debugger's `while ip < len` loop spun forever."""

    SRC = 'int main() { printf("hi %d\\n", 7); return 0; }'

    def test_halt_moves_ip_past_the_end(self):
        vm = run(self.SRC)
        self.assertEqual(vm.ip, len(vm.instructions))

    def test_debugger_run_finishes_and_shows_program_output(self):
        dbg, out = debug(self.SRC, "run")  # used to hang
        self.assertIn("hi 7", out)
        self.assertIn("Completed cleanly", out)
        self.assertEqual(dbg.vm.ip, len(dbg.vm.instructions))

    def test_debugger_continue_from_a_breakpoint(self):
        at = next(i for i, ins in enumerate(build(self.SRC)) if ins.opcode == "PRINT")
        _, out = debug(self.SRC, f"break {at}", "run", "continue", "continue")
        hit, rest = out.split("Breakpoint Hit", 1)
        self.assertNotIn("hi 7", hit)  # nothing printed before the breakpoint
        self.assertEqual(rest.count("hi 7"), 1)
        self.assertIn("Completed cleanly", rest)
        self.assertIn("already finished", rest)

    def test_stepping_to_the_end(self):
        n = len(build(self.SRC))
        _, out = debug(self.SRC, *["step"] * (n + 1))
        self.assertIn("hi 7", out)
        self.assertIn("already finished", out)


class TestFoldingAndDivision(unittest.TestCase):
    """The folder skipped function bodies, and `/` rounded toward -inf instead of toward zero."""

    def test_constants_inside_functions_are_folded(self):
        ops = [i.opcode for i in build("int main() { int a = 2 + 3 * 4; printf(\"%d\", a); return 0; }")]
        self.assertNotIn("ADD", ops)  # was folded only at the top level
        self.assertNotIn("MUL", ops)

    def test_folding_reaches_nested_statements(self):
        src = "int main() { int s = 0; for (int i = 0; i < 2 * 2; i++) { if (i == 1 + 1) s = s + 10 * 10; } printf(\"%d\", s); return 0; }"
        ops = [i.opcode for i in build(src)]
        self.assertNotIn("MUL", ops)
        self.assertEqual(output(src), "100")

    def test_runtime_division_truncates_toward_zero(self):
        src = "int main() { int a = 0 - 5; int b = 2; int c = 7; int d = 0 - 2; printf(\"%d %d %d %d\", a / b, c / d, a / d, c / b); return 0; }"
        self.assertEqual(output(src), "-2 -3 2 3")  # was "-3 -4 2 3"

    def test_folded_division_truncates_toward_zero(self):
        self.assertEqual(output("int main() { printf(\"%d %d\", (0 - 7) / 2, 7 / (0 - 2)); return 0; }"), "-3 -3")

    def test_string_operands_do_not_crash_the_folder(self):
        from ast_nodes import BinaryOp, Literal
        node = BinaryOp(Literal('"a"', line=1), '+', Literal("1", line=1), line=1)
        self.assertIs(ConstantFolder().optimize(node), node)


class TestForUpdate(unittest.TestCase):
    """`for (...; ...; i = i + 1)` was a ParseError: the update slot took only expressions."""

    def test_assignment_in_for_update(self):
        src = "int main() { int s = 0; int i; for (i = 0; i < 10; i = i + 2) { s = s + i; } printf(\"%d %d\", s, i); return 0; }"
        vm = run(src)
        self.assertEqual("".join(vm.stdout), "20 10")
        self.assertEqual(vm.stack, [])

    def test_assignment_through_a_pointer_in_for_update(self):
        src = "int main() { int i = 0; int *p = &i; for (; i < 3; *p = *p + 1) { } printf(\"%d\", i); return 0; }"
        self.assertEqual(output(src), "3")


class TestStepLimit(unittest.TestCase):
    """An infinite loop used to hang /run, the debugger and the CLI forever."""

    def test_vm_raises_after_max_steps(self):
        vm = VirtualMachine(build("int main() { while (1) { } return 0; }"), max_steps=1000)
        with self.assertRaises(VMError):
            vm.execute()
        self.assertEqual(vm.steps, 1001)

    def test_debugger_run_reports_the_limit(self):
        _, out = debug("int main() { int i = 0; while (1) { i = i + 1; } return 0; }", "run", timeout=30)
        self.assertIn("stopped after 1000000 steps", out)


class TestInt32(unittest.TestCase):
    """ints were unbounded Python ints: no C wrap-around, and a squaring loop made single steps take minutes."""

    def test_arithmetic_wraps_like_gcc(self):
        src = """
        int main() {
            int big = 2147483647; int x = 4294967295; int m = 0 - 2147483647 - 1;
            int i = 0; int v = 3;
            while (i < 40) { v = v * v + 1; i++; }
            printf("%d %d %d %d %d %d", big + 1, x, m / (0 - 1), 65536 * 65536, 2147483647 + 1, v);
            return 0;
        }
        """
        # gcc 6.3 -O0 on x86 prints the same (m / -1 traps there; Mini C wraps it).
        self.assertEqual(output(src).split(), ["-2147483648", "-1", "-2147483648", "0", "-2147483648", "833855397"])

    def test_squaring_loop_finishes_quickly(self):
        import time
        start = time.time()
        vm = run("int main() { int v = 3; int i = 0; while (i < 200) { v = v * v; i++; } return 0; }")
        self.assertLess(time.time() - start, 5)
        self.assertEqual(vm.stack, [])


if __name__ == "__main__":
    unittest.main()
