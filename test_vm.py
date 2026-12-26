"""VM and debugger tests: memory layout, faults, breakpoints, step limits. Each test names the bug it guards."""
import _thread
import contextlib
import io
import os
import signal
import subprocess
import sys
import tempfile
import threading
import unittest

from cli import MiniC_CLI
from debugger import DebuggerCLI
from exceptions import VMError
from ir_generator import Instruction
from test_programs import build, debug
from virtual_machine import STACK_BASE, VirtualMachine


def execute(source: str) -> VirtualMachine:
    vm = VirtualMachine(build(source))
    vm.execute()
    return vm


class TestStackAndHeap(unittest.TestCase):
    """Stack cells started at 1000 and grew, never freed, into the heap at 5000, silently overwriting malloc'd data."""

    def test_heap_survives_many_block_locals(self):
        src = """
        int main() {
            int *p = malloc(8); p[0] = 111;
            int i;
            for (i = 0; i < 5000; i++) { int t = i; }
            printf("%d", p[0]);
            return 0;
        }
        """
        self.assertEqual("".join(execute(src).stdout), "111")  # was 3998

    def test_heap_survives_many_calls_and_deep_recursion(self):
        src = """
        int id(int v) { return v; }
        int down(int n) { if (n == 0) return 0; return down(n - 1); }
        int main() {
            int *p = malloc(1); *p = 42;
            int s = 0; int i;
            for (i = 0; i < 4500; i++) { s = s + id(1); }
            down(4500);
            printf("%d %d", s, *p);
            return 0;
        }
        """
        self.assertEqual("".join(execute(src).stdout), "4500 42")  # was "4500 1"

    def test_return_frees_the_callees_cells(self):
        src = "int f(int a) { int b[10]; return a; } int main() { int i; for (i = 0; i < 100; i++) { f(i); } return 0; }"
        vm = VirtualMachine(build(src))
        vm.execute()
        self.assertLess(vm.next_stack_addr, 1100)  # each call used to leak 11 cells

    def test_a_loop_body_declaration_reuses_its_cells(self):
        # Every pass took new cells until main returned, so this hit "stack overflow" after 999 passes.
        src = """
        int main() {
            int s = 0; int i; int n;
            for (i = 0; i < 2000; i++) { int buf[1000]; buf[0] = i; s = s + buf[0]; if (i == 3) continue; }
            i = 0;
            while (i < 3000) { int t = 1; for (int j = 0; j < 1; j++) { int u = j; } s = s + t; i++; if (i == 2999) break; }
            for (n = 1; n < 4; n++) { int a[n]; int b = 100; a[n - 1] = n; s = s + b + a[n - 1]; }
            printf("%d", s);
            return 0;
        }
        """
        vm, peak = VirtualMachine(build(src)), 0
        while vm.step():
            peak = max(peak, vm.next_stack_addr)
        self.assertEqual("".join(vm.stdout), "2002305")  # gcc; a grown array (a[n]) gets new cells, so b keeps 100
        self.assertLess(peak, STACK_BASE + 1100)

    def test_stack_overflow_is_an_error_not_corruption(self):
        vm = VirtualMachine(build("int main() { int a[100000000]; return 0; }"))  # stack starts at 1000, heap at 100,000,000
        with self.assertRaisesRegex(VMError, "stack overflow"):
            vm.execute()

    def test_runaway_recursion_ends_in_stack_overflow(self):
        # Frames without locals never reached the cell limit: the CLI (no step limit) grew without bound.
        vm = VirtualMachine(build("int f() { return f(); } int main() { return f(); }"), max_steps=300_000, trace_limit=0)
        with self.assertRaisesRegex(VMError, r"line 1: stack overflow: more than 100000 nested calls"):
            vm.execute()
        self.assertEqual(len(vm.call_stack), 100_000)
        deep = "int down(int n) { if (n == 0) return 0; return down(n - 1) + 1; } int main() { printf(\"%d\", down(20000)); return 0; }"
        self.assertEqual("".join(execute(deep).stdout), "20000")

    def test_malloc_of_a_negative_size_is_null(self):
        # It moved the heap pointer back, so the next malloc'd block overwrote main's x.
        src = "int main() { int x = 5; int *p = malloc(0 - 99999000); int *q = malloc(1); *q = 77; printf(\"%d %d\", x, p == 0); return 0; }"
        self.assertEqual("".join(execute(src).stdout), "5 1")  # gcc

    def test_a_global_array_of_a_million_ints(self):
        # Globals share the region below the heap, which started at 1,000,000: this was a "stack overflow".
        src = "int a[1000000]; int main() { a[999999] = 7; printf(\"%d\", a[999999]); return 0; }"
        self.assertEqual("".join(execute(src).stdout), "7")
        with self.assertRaisesRegex(VMError, r"line 1: out of memory for global variables \(variables would run into the heap"):
            execute("int a[100000000]; int main() { return 0; }")


DIV0 = 'int main() { int z = 0; printf("before\\n"); printf("%d\\n", 10 / z); printf("after\\n"); return 0; }'


class TestFaults(unittest.TestCase):
    """After a runtime error the VM stayed 'runnable', and the next step re-ran the half-done instruction (bogus underflow)."""

    def test_a_fault_is_sticky(self):
        vm = VirtualMachine(build(DIV0))
        with self.assertRaisesRegex(VMError, "divide by explicit zero") as first:
            vm.execute()
        ip, stack = vm.ip, list(vm.stack)
        self.assertEqual(stack[-2:], [10, 0])  # the operands are still there to inspect
        for again in (vm.step, vm.continue_execution):
            with self.assertRaises(VMError) as later:
                again()
            self.assertIs(later.exception, first.exception)  # was "Math Error underflow Operator 'DIV'"
        self.assertEqual((vm.ip, vm.stack, vm.stdout), (ip, stack, ["before\n"]))

    def test_a_python_error_in_the_vm_is_a_vm_error(self):
        # An IndexError escaped the CLI debugger as a traceback, and the output before it was lost.
        ir = [Instruction("LOAD_CONST", '"before\\n"'), Instruction("PRINT", 1), Instruction("POP"),
              Instruction("PRINT", 0, line=3), Instruction("HALT")]  # printf with no format
        vm = VirtualMachine(ir)
        with self.assertRaisesRegex(VMError, r"^Runtime Error at line 3: internal error: IndexError") as first:
            vm.execute()
        with self.assertRaises(VMError) as later:
            vm.step()
        self.assertIs(later.exception, first.exception)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            dbg = DebuggerCLI(VirtualMachine(ir))
            dbg.onecmd("run")
            dbg.onecmd("step")
        out = buf.getvalue()
        self.assertLess(out.index("before"), out.index("VM Runtime Dump"))
        self.assertEqual(out.count("internal error: IndexError"), 2)

    def test_debugger_repeats_the_fault(self):
        _, out = debug(DIV0, "run", "continue", "step")
        self.assertEqual(out.count("divide by explicit zero"), 3)
        self.assertNotIn("underflow", out)


class TestBreakpoints(unittest.TestCase):
    """continue always stepped over a breakpoint at the current ip, so one on the first instruction was never hit."""

    SRC = 'int a = 5; int b = a + 2 * 3; printf("%d\\n", b);'

    def test_breakpoint_on_the_first_instruction_is_hit_once(self):
        vm = VirtualMachine(build(self.SRC))
        vm.breakpoints = {0, 3}
        self.assertEqual((vm.continue_execution(), vm.ip), ("BREAKPOINT", 0))  # was ip 3
        self.assertEqual((vm.continue_execution(), vm.ip), ("BREAKPOINT", 3))  # not stuck on 0
        self.assertEqual(vm.continue_execution(), "HALTED")
        self.assertEqual(vm.stdout, ["11\n"])

    def test_debugger_run_stops_on_the_first_instruction(self):
        _, out = debug(self.SRC, "break 0", "break 3", "run", "continue", "continue")
        self.assertIn("Breakpoint Hit natively at instruction [0]", out)
        rest = out.split("instruction [0]", 1)[1]
        self.assertIn("Breakpoint Hit natively at instruction [3]", rest)
        self.assertIn("11", rest.split("instruction [3]", 1)[1])
        self.assertIn("Completed cleanly", rest)


LOOP = "int main() { int i = 0; while (1) { i = i + 1; } return 0; }"


class TestStepLimit(unittest.TestCase):
    """Every VM, the CLI's included, stopped after 1,000,000 steps and called a finite loop 'infinite'."""

    def test_the_message_does_not_claim_an_infinite_loop(self):
        vm = VirtualMachine(build(LOOP), max_steps=1000)
        with self.assertRaisesRegex(VMError, r"stopped after 1000 steps \(possible infinite loop; max_steps limits each run\)"):
            vm.execute()

    def test_max_steps_none_means_no_limit(self):
        vm = VirtualMachine(build('int main() { printf("ok"); return 0; }'), max_steps=None)
        vm.steps = 5_000_000  # as if a long run had already happened
        vm.execute()
        self.assertEqual(vm.stdout, ["ok"])

    def test_the_cli_runs_without_a_step_limit(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "p.c")
            with open(path, "w") as f:
                f.write(LOOP)
            app = MiniC_CLI()
            with contextlib.redirect_stdout(io.StringIO()):
                app.do_compile(path)
        self.assertIsNone(app.debugger.vm.max_steps)

    def test_ctrl_c_pauses_the_debugger_instead_of_ending_it(self):
        dbg = DebuggerCLI(VirtualMachine(build(LOOP), max_steps=3_000_000))
        buf, handler = io.StringIO(), signal.getsignal(signal.SIGINT)
        for _ in range(2):
            timer = threading.Timer(0.2, _thread.interrupt_main)  # Ctrl-C, delivered to this (main) thread
            try:
                with contextlib.redirect_stdout(buf):
                    timer.start()
                    dbg.onecmd("continue")
                    timer.join()
            except KeyboardInterrupt:
                self.fail("Ctrl-C escaped the debugger")
        out = buf.getvalue()
        self.assertEqual(out.count("Interrupted (Ctrl-C) at instruction"), 2, out)
        self.assertNotIn("Runtime Dump", out)
        self.assertIs(signal.getsignal(signal.SIGINT), handler)  # restored after each run


class TestEndOfInput(unittest.TestCase):
    """cli.py and debugger.py had no do_EOF, so end of input printed 'Unknown syntax: EOF' forever."""

    def test_both_shells_exit_at_end_of_input(self):
        here = os.path.dirname(os.path.abspath(__file__))
        for script in ("cli.py", "debugger.py"):
            done = subprocess.run([sys.executable, "-B", os.path.join(here, script)], input="list\n",
                                  capture_output=True, text=True, timeout=10, cwd=here)  # used to spin until killed
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("Goodbye", done.stdout)


if __name__ == "__main__":
    unittest.main()
