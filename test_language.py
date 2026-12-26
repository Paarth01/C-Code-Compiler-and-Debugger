"""
C language rules the front end got wrong (scope, types, literals, folding). Each expected
output is what gcc 6.3 prints for the same program (with stdio.h/stdlib.h included).
"""
import unittest

from test_programs import build, output, run


class TestBlockScope(unittest.TestCase):
    """A declaration in a nested block stayed bound for the rest of the function, so it
    replaced the outer local, parameter or global of the same name."""

    def test_inner_variable_ends_with_its_block(self):
        src = "int main() { int x = 1; { int x = 2; printf(\"%d \", x); x = x + 10; } printf(\"%d\", x); return 0; }"
        self.assertEqual(output(src), "2 1")  # was "2 12"

    def test_global_is_written_again_after_a_shadowing_block(self):
        src = """
        int g = 0;
        int show() { return g; }
        int f() { { int g = 10; } g = 7; return 0; }
        int main() { if (1) { int g = 5; g = g + 1; } f(); printf("%d ", show()); g = 3; printf("%d", show()); return 0; }
        """
        self.assertEqual(output(src), "7 3")  # was "0 0"

    def test_global_is_read_before_and_after_a_shadowing_declaration_in_a_loop(self):
        src = "int x = 10; int main() { int s = 0; int i; for (i = 0; i < 2; i++) { s = s + x; int x = 1; s = s + x; } printf(\"%d\", s); return 0; }"
        self.assertEqual(output(src), "22")  # was "13"

    def test_block_shadowing_a_parameter(self):
        src = "int f(int n) { if (n > 0) { int n = 99; n = n + 1; } return n; } int main() { printf(\"%d\", f(5)); return 0; }"
        self.assertEqual(output(src), "5")  # was "100"

    def test_block_shadowing_an_array(self):
        src = "int main() { int a[3]; a[0] = 5; { int a = 7; a = a + 1; } printf(\"%d\", a[0]); return 0; }"
        self.assertEqual(output(src), "5")  # was "8"

    def test_divisor_is_the_outer_variable_again(self):
        src = "int main() { int d = 5; { int d = 0; printf(\"%d \", d); } printf(\"%d\", 100 / d); return 0; }"
        self.assertEqual(output(src), "0 20")  # was a divide-by-zero VMError

    def test_global_written_in_a_loop_after_a_shadowing_body(self):
        src = "int g = 0; int f() { int k = 0; while (k < 2) { int g = 7; k++; } g = 5; return g; } int main() { int r = f(); printf(\"%d %d\", r, g); return 0; }"
        self.assertEqual(output(src), "5 5")  # was "5 0"

    def test_nested_shadowing_with_pointers_and_increments(self):
        src = """
        int main() {
            int x = 1; int *p = &x;
            { int x = 20; int *q = &x; *q = *q + 1; x++;
              { int x = 300; q = &x; ++x; printf("%d ", *q); }
              printf("%d ", x); }
            *p = *p + 1;
            printf("%d", x);
            return 0;
        }
        """
        self.assertEqual(output(src), "301 22 2")

    def test_top_level_block_shadowing_a_global(self):
        # Mini C runs top-level statements (not valid C); the same scope rule applies.
        self.assertEqual(output("int a = 1; { int a = 2; a = 3; } int main() { printf(\"%d\", a); return 0; }"), "1")

    def test_unshadowed_names_keep_their_source_name(self):
        # The debugger's `print x` and the IDE's variable view show these names.
        vm = run("int g = 1; int f(int g) { int y = g; { int z = y; } return y; } int main() { int x = f(4); { int x = 9; } return x; }")
        names = {i.operand for i in vm.instructions if i.opcode == "BIND_VAR"}
        self.assertEqual(names, {"g", "y", "z", "x", "x#2"})


class TestForInitScope(unittest.TestCase):
    """`for (int i ...)` declared i in the enclosing scope: a second such loop was a
    'Duplicate declaration' error."""

    def test_two_loops_declare_the_same_counter(self):
        src = "int main() { int s = 0; for (int i = 0; i < 3; i++) s = s + i; for (int i = 0; i < 4; i++) s = s + i; printf(\"%d\", s); return 0; }"
        self.assertEqual(output(src), "9")

    def test_loop_counter_hides_an_outer_variable_only_inside_the_loop(self):
        src = "int main() { int i = 10; int s = 0; for (int i = 0; i < 3; i++) { s = s + i; } printf(\"%d %d\", i, s); return 0; }"
        self.assertEqual(output(src), "10 3")

    def test_loop_counter_is_not_visible_after_the_loop(self):
        from exceptions import SemanticError
        with self.assertRaises(SemanticError):
            build("int main() { for (int i = 0; i < 3; i++) { } return i; }")


if __name__ == "__main__":
    unittest.main()
