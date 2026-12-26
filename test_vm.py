"""VM and debugger tests: memory layout, faults, breakpoints, step limits. Each test names the bug it guards."""
import unittest

from exceptions import VMError
from test_programs import build, debug
from virtual_machine import VirtualMachine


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

    def test_stack_overflow_is_an_error_not_corruption(self):
        vm = VirtualMachine(build("int main() { int a[1000000]; return 0; }"))  # stack starts at 1000, heap at 1,000,000
        with self.assertRaisesRegex(VMError, "stack overflow"):
            vm.execute()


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


if __name__ == "__main__":
    unittest.main()
