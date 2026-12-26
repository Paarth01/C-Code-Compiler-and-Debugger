"""VM and debugger tests: memory layout, faults, breakpoints, step limits. Each test names the bug it guards."""
import unittest

from exceptions import VMError
from test_programs import build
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


if __name__ == "__main__":
    unittest.main()
