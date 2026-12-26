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


class TestPointerTypes(unittest.TestCase):
    """`!p` was typed as a pointer, `p + 1` as int, and arrays never decayed to pointers, so
    `r = !p;`, `p = p + 1;` and `p = a;` were rejected as type mismatches."""

    def test_not_of_a_pointer_is_an_int(self):
        src = "int main() { int x = 5; int *p; int r; p = &x; r = !p; printf(\"%d \", r); r = !*p; printf(\"%d \", r); r = !(p + 1) + 1; printf(\"%d\", r); return 0; }"
        self.assertEqual(output(src), "0 0 1")

    def test_pointer_step_in_a_for_update(self):
        src = "int main() { int a[3]; a[0] = 1; a[1] = 2; a[2] = 3; int s = 0; int *p = a; for (; p < &a[3]; p = p + 1) s = s + *p; printf(\"%d\", s); return 0; }"
        self.assertEqual(output(src), "6")

    def test_array_decays_when_assigned(self):
        self.assertEqual(output("int main() { int a[2]; a[1] = 9; int *p; p = a; printf(\"%d\", p[1]); return 0; }"), "9")
        src = "struct V { int *data; }; int main() { int buf[2]; buf[0] = 4; struct V v; v.data = buf; printf(\"%d\", v.data[0]); return 0; }"
        self.assertEqual(output(src), "4")

    def test_pointer_arithmetic_and_differences(self):
        src = """
        int sum(int *v, int n) { int s = 0; int *end = v + n; while (v < end) { s = s + *v; v = v + 1; } return s; }
        int main() {
            int a[4]; a[0] = 1; a[1] = 2; a[2] = 3; a[3] = 4;
            int *p; int *q; int d; int r;
            p = a; q = p + 3; d = q - p; r = (q > p) + (p == a);
            q = 1 + p; q = q - 1;
            printf("%d %d %d %d %d", d, r, *q, sum(a, 4), sum(a + 1, 2));
            return 0;
        }
        """
        self.assertEqual(output(src), "3 2 1 10 5")

    def test_null_pointer_constant(self):
        # `p = 0;` was a type mismatch ("Expected INT*, got INT"); gcc prints "null 1".
        src = "int main() { int x = 3; int *p = &x; p = 0; if (p == 0) { printf(\"null \"); } p = &x; p = 1 - 1; printf(\"%d\", p == 0); return 0; }"
        self.assertEqual(output(src), "null 1")

    def test_mismatched_assignments_are_still_rejected(self):
        from exceptions import SemanticError
        for body in ("int x; int *p; x = p;", "int x; int *p; x = p + 1;", "int a[2]; int *p; a = p;",
                     "int a[2]; int b[2]; a = b;", "int *p; int **q; p = q;", "int *p; p = 1;"):
            with self.subTest(body=body), self.assertRaises(SemanticError):
                build("int main() { " + body + " return 0; }")

    def test_struct_pointer_arithmetic_is_rejected(self):
        # Typed as a pointer now, `&s + 1` would reach the VM, which steps every pointer by one cell.
        from exceptions import SemanticError
        for body in ("return (&s + 1)->x;", "int d = &t - &s;"):
            with self.subTest(body=body):
                with self.assertRaisesRegex(SemanticError, "not supported"):
                    build("struct P { int x; int y; }; int main() { struct P s; struct P t; " + body + " return 0; }")


class TestUnsupportedStructs(unittest.TestCase):
    """Arrays of structs and whole-struct copies compiled without error and ran wrong:
    `ps[1].x = 2` wrote memory[0] (gcc: "1 2", Mini C: "2 2"), and `b = a` stored a's
    address in b.x (gcc: "1 2", Mini C: "1000 0"). They are now rejected."""

    def assertNotSupported(self, body):
        from exceptions import SemanticError
        with self.assertRaisesRegex(SemanticError, "not supported"):
            build("struct P { int x; int y; }; int main() { " + body + " return 0; }")

    def test_array_of_structs(self):
        self.assertNotSupported("struct P ps[2]; ps[0].x = 1; ps[1].x = 2;")

    def test_indexing_a_struct_pointer(self):
        self.assertNotSupported("struct P s; int v = (&s)[0].x;")

    def test_struct_assignment(self):
        self.assertNotSupported("struct P a; struct P b; a.x = 1; a.y = 2; b = a;")
        self.assertNotSupported("struct P a; struct P b; *(&b) = a;")

    def test_struct_initialised_from_another(self):
        self.assertNotSupported("struct P a; struct P b = a;")

    def test_arrow_and_star_dot_reach_the_field(self):
        # '->' loaded through the struct's address once too often: (&p)->y = 5 wrote cell 2, not p.y.
        src = """
        struct P { int x; int y; };
        int main() {
            struct P p; p.x = 1; p.y = 2;
            (&p)->y = 5;
            printf("%d %d ", p.x, p.y);
            (*(&p)).x = 7; (&p)->y++; int *q = &(&p)->y; *q = *q + 10;
            printf("%d %d %d %d", p.x, p.y, (&p)->x, (*(&p)).y);
            return 0;
        }
        """
        vm = run(src)
        self.assertEqual("".join(vm.stdout), "1 5 7 16 7 16")  # gcc; was "1 2 1 2 ..."
        self.assertNotIn(2, vm.memory)  # the stray write

    def test_struct_fields_and_pointers_still_work(self):
        src = """
        struct P { int x; int *q; };
        int main() { int n = 7; struct P a; a.x = 1; a.q = &n; a.x = a.x + *a.q; *a.q = 3; printf("%d %d", a.x, n); return 0; }
        """
        self.assertEqual(output(src), "8 3")


class TestStringLiterals(unittest.TestCase):
    """String literals lost their quotes in the lexer, so the VM's LOAD_CONST turned any
    string that int() accepts into a number: printf("007") printed 7 and returned 1."""

    def test_number_like_strings_print_verbatim(self):
        src = 'int main() { printf("10 "); printf("20 "); printf("007"); printf("1_000"); printf("\\n"); return 0; }'
        self.assertEqual(output(src), "10 20 0071_000\n")  # was "102071000\n"

    def test_printf_returns_the_length_of_the_real_text(self):
        src = 'int main() { int n; n = printf("007"); printf("\\n%d\\n", n); int m = printf("  42"); printf("|%d", m); return 0; }'
        self.assertEqual(output(src), "007\n3\n  42|4")  # was "7\n1\n42|2"

    def test_string_in_a_loop(self):
        src = 'int main() { int i; for (i = 1; i < 4; i++) { printf("%d", i); printf(" 0"); } return 0; }'
        self.assertEqual(output(src), "1 02 03 0")  # was "102030"

    def test_a_string_is_not_an_int(self):
        # Mini C has no char*; `x = "12";` used to store the number 12.
        from exceptions import SemanticError
        with self.assertRaises(SemanticError):
            build('int main() { int x; x = "12"; return 0; }')

    def test_strings_are_only_printf_formats(self):
        # These passed the semantic check, then the VM crashed with a Python TypeError ("hello" + 1).
        from exceptions import SemanticError
        for body in ('printf("hello\\n" + 1);', 'int x = "ab" + 1;', 'int x = 1 / "ab";', 'int x = "a" < 2;',
                     'int x = !"a";', 'int x = "12";', 'int *p = malloc("x");', 'printf("%d", "x");'):
            with self.subTest(body=body), self.assertRaisesRegex(SemanticError, "(?i)string literal"):
                build("int main() { " + body + " return 0; }")


class TestBuiltinArity(unittest.TestCase):
    """printf() and malloc() with no argument passed the semantic check and crashed the VM (IndexError)."""

    def test_wrong_builtin_calls_are_rejected(self):
        from exceptions import SemanticError
        for call in ("printf()", "printf(x)", "printf(5)", "malloc()", "malloc(1, 2)", "free()", "free(p, p)"):
            with self.subTest(call=call), self.assertRaisesRegex(SemanticError, "printf needs a string literal|expects 1 argument"):
                build("int main() { int x = 1; int *p = malloc(1); " + call + "; return 0; }")

    def test_right_builtin_calls_still_work(self):
        self.assertEqual(output('int main() { int *p = malloc(2); p[1] = 4; printf("%d %d\\n", p[1], 5); free(p); return 0; }'), "4 5\n")


class TestIntegerLiterals(unittest.TestCase):
    """A leading 0 was ignored (010 was 10; gcc: 8), and a literal longer than Python's
    int() digit limit reached the VM, which then pushed it as a string."""

    def test_octal_constants(self):
        self.assertEqual(output('int main() { printf("%d %d %d %d", 010, 010 + 1, 0777, 00); return 0; }'), "8 9 511 0")

    def test_out_of_range_constants_wrap(self):
        self.assertEqual(output('int main() { int a = 4294967297; int b = 040000000001; printf("%d %d", a, b); return 0; }'), "1 1")

    def test_bad_constants_are_lexer_errors(self):
        from exceptions import LexerError
        for lit in ("08", "0129", "1" * 5000, "\u00b2"):
            with self.subTest(lit=lit[:8]):
                with self.assertRaises(LexerError):
                    build('int main() { printf("%d", ' + lit + '); return 0; }')


class TestFolding(unittest.TestCase):
    """The folder skipped array sizes and the sub-expressions of assignment targets."""

    def test_array_sizes_and_target_indexes_are_folded(self):
        src = "int main() { int a[2 * 3]; a[1 + 1] = 5; int *p = a; *(p + (2 - 1)) = 4; printf(\"%d %d\", a[2], a[1]); return 0; }"
        ir = [(i.opcode, i.operand) for i in build(src)]
        self.assertNotIn("MUL", [op for op, _ in ir])
        self.assertEqual([op for op, _ in ir].count("SUB"), 0)
        self.assertIn(("LOAD_CONST", "6"), ir)  # the array size
        self.assertEqual(output(src), "5 4")

    def test_folding_wraps_constants_as_the_vm_does(self):
        # Mini C has only int, so a constant above INT_MAX wraps (gcc would make it long long).
        # Folded, 2147483648 / 2 was 1073741824; computed at run time it was -1073741824.
        src = "int main() { int two = 2; int a = 2147483648 / 2; int b = 2147483648 / two; printf(\"%d %d\", a, b); return 0; }"
        self.assertEqual(output(src), "-1073741824 -1073741824")

    def test_an_assignment_target_stays_an_lvalue(self):
        from ast_nodes import ArrayAccess
        from optimizer import ConstantFolder
        from lexer import Lexer
        from mini_parser import Parser
        ast = ConstantFolder().optimize(Parser(Lexer("int a[4]; a[1 + 2] = 1 + 1;").tokenize()).parse_program())
        target = ast.statements[1].target
        self.assertIsInstance(target, ArrayAccess)
        self.assertEqual((target.index_node.value, ast.statements[1].value.value), ("3", "2"))



class TestReviewExtras(unittest.TestCase):
    """Two leftovers from the second review: VLA sizes below zero, and '.'/'->' mix-ups."""

    def test_negative_array_size_is_an_error_not_an_overlap(self):
        from exceptions import VMError
        src = "int main() { int x = 5; int n = 0 - 3; int a[n]; int b[3]; b[1] = 9; printf(\"%d\", x); return 0; }"
        with self.assertRaisesRegex(VMError, "array size -3 is negative"):
            run(src)  # used to print 9: b overlapped x

    def test_dot_and_arrow_must_match_the_operand(self):
        from exceptions import SemanticError
        decl = "struct P { int x; int y; }; int main() { struct P p; p.x = 1; "
        for bad in ("p->x = 2;", "(&p).x = 2;"):
            with self.assertRaises(SemanticError):  # gcc rejects both
                build(decl + bad + " return 0; }")
        self.assertEqual(output(decl + "(&p)->y = 4; printf(\"%d %d\", p.x, (*(&p)).y); return 0; }"), "1 4")



class TestFinalReview(unittest.TestCase):
    """Leftovers from the final review; expected values are gcc 6.3's output."""

    def test_printf_escapes_and_percent(self):
        src = r'int main() { int a = printf("a\tb\n"); int b = printf("100%%\n"); int c = printf("q\"x\\y\n"); printf("%d %d %d", a, b, c); return 0; }'
        self.assertEqual(output(src), 'a\tb\n100%\nq"x\\y\n4 5 6')  # \t and %% used to print as written

    def test_growing_vla_in_a_loop_does_not_overflow(self):
        src = "int main() { int i; for (i = 1; i <= 15000; i++) { int a[i]; a[0] = i; a[i - 1] = i; } printf(\"%d\", i); return 0; }"
        vm = run(src, max_steps=400_000)
        self.assertEqual("".join(vm.stdout), "15001")  # each pass used to take new cells: stack overflow
        self.assertLess(vm.next_stack_addr, 1000 + 15000 + 100)

    def test_malloc_assigns_to_any_pointer_and_address_of_deref(self):
        src = "int main() { int **m; m = malloc(2); m[0] = malloc(1); m[0][0] = 5; int x = 5; int *p = &x; int *q = &*p; *q = 6; printf(\"%d %d\", m[0][0], x); return 0; }"
        self.assertEqual(output(src), "5 6")  # was a type mismatch, then an IR exception

class TestCodeRabbitReview(unittest.TestCase):
    """Findings from the CodeRabbit review of PR #2; expected values are gcc 6.3's."""

    def test_dereferencing_a_pointer_to_an_array_gives_the_array(self):
        src = "int main() { int a[2]; a[0] = 7; a[1] = 9; int *p; p = *(&a); printf(\"%d\", p[1]); return 0; }"
        self.assertEqual(output(src), "9")  # LOAD_PTR read a[0] (7) as the address

    def test_malloc_beyond_the_32_bit_address_range_is_null(self):
        src = "int main() { int *p = malloc(2147483647); int *q = malloc(1); *q = 7; printf(\"%d %d %d\", *q, q[0], p == 0); return 0; }"
        self.assertEqual(output(src), "7 7 1")  # q's address used to wrap negative in q[0]


if __name__ == "__main__":
    unittest.main()
