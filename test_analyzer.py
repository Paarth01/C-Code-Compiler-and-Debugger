"""Tests for the rule-based checks in heuristic_analyzer.py. Each names the bug it guards."""
import unittest

from heuristic_analyzer import NO_ISSUES, HeuristicAnalyzer
from test_programs import output


def check(src: str):
    return HeuristicAnalyzer(src).analyze()


class TestDivisionRule(unittest.TestCase):
    def test_literal_zero_fix_touches_only_the_divisor(self):
        msg, fixed = check("int main() {\n    int z = 10 / 0;\n    return z;\n}")
        self.assertIn("Division by zero on line 2", msg)
        self.assertIn("    int z = 10 / 1;", fixed)  # was "int z = 11 / 1;"

    def test_variable_zero_fix_edits_the_assignment(self):
        src = "int main() {\n    int d10 = 0;\n    int x = 100 / d10;\n    return x;\n}"
        msg, fixed = check(src)
        self.assertIn("'d10' still holds the 0 assigned on line 2", msg)
        self.assertIn("    int d10 = 1;", fixed)  # was "int d11 = 1;"
        self.assertIn("    int x = 100 / d10;", fixed)

    def test_literal_zero_fix_leaves_strings_alone(self):
        for line, want in (('printf("50 / 0 is %d", 5 / 0);', '50 / 0 is 5'),
                           ('printf("10/0 = %d", 10 / 0);', '10/0 = 10')):
            msg, fixed = check(f"int main() {{\n    {line}\n    return 0;\n}}")
            self.assertIn("Division by zero on line 2", msg)
            self.assertEqual(output(fixed), want)  # the string was edited and the `/ 0` kept

    def test_variable_zero_fix_leaves_a_field_of_the_same_name_alone(self):
        src = ("struct Acc { int d; int n; };\nint main() {\n    struct Acc a;\n    a.d = 0; int d = 0;\n"
               "    a.n = 50;\n    printf(\"%d\", a.n / d);\n    return 0;\n}")
        msg, fixed = check(src)
        self.assertIn("'d' still holds the 0 assigned on line 4", msg)
        self.assertIn("    a.d = 0; int d = 1;", fixed)  # was "a.d = 1; int d = 0;"
        self.assertEqual(output(fixed), "50")

    def test_no_edit_when_the_divisor_is_not_a_single_plain_0(self):
        for line in ("int z = 10 / (0);", "int z = 10 / (0) + 5 / 0;", "int a = 7; int z = a / 00 + 3 / 0;",
                     "int z = 10 / (0); int y = 5 /\n        0;"):
            src = f"int main() {{\n    {line}\n    return z;\n}}"
            msg, fixed = check(src)
            self.assertIn("Division by zero on line 2", msg)
            self.assertEqual(fixed, src)  # the reported division is the first; the edit hit the other `/ 0`

    def test_literal_zero_fix_edits_the_reported_division(self):
        msg, fixed = check("int main() {\n    int z = 1 / 0 + 2 / 0;\n    return z;\n}")
        self.assertIn("    int z = 1 / 1 + 2 / 0;", fixed)  # the next check reports the second one
        src = "int main() {\n    int y = 5 /\n        0;\n    printf(\"%d\", y);\n    return 0;\n}"
        msg, fixed = check(src)
        self.assertIn("Division by zero on line 2", msg)
        self.assertEqual(output(fixed), "5")

    def test_zero_from_the_other_branch_is_ignored(self):
        src = "int main() { int c = 1; int x = 0; int d; if (c) d = 0; else x = 10 / d; return x; }"
        self.assertEqual(check(src)[0], NO_ISSUES)

    def test_zero_does_not_leak_into_another_function(self):
        src = "int f() { int d = 0; return d; } int g(int d) { return 10 / d; } int main() { return g(2); }"
        self.assertEqual(check(src)[0], NO_ISSUES)

    def test_zero_set_inside_a_function_does_not_leak_into_later_top_level_code(self):
        for body in ("g = 0;", "int g = 0;"):
            src = f"int g = 4;\nint f() {{\n    {body}\n    return 0;\n}}\nprintf(\"%d\", 100 / g);"
            self.assertEqual(check(src)[0], NO_ISSUES)  # f never runs, so g is 4 here

    def test_global_zero_that_nothing_changes_is_zero_in_every_function(self):
        src = "int z = 0;\nint f() { return 1; }\nint main() {\n    f();\n    printf(\"%d\", 10 / z);\n    return 0;\n}"
        msg, fixed = check(src)
        self.assertIn("'z' still holds the 0 assigned on line 1", msg)  # was forgotten on entering main
        self.assertEqual(output(fixed), "10")

    def test_a_write_to_a_local_of_the_same_name_does_not_change_the_global(self):
        for f in ("int f() { int z; z = 3; return z; }", "int f(int z) { z = 3; return z; }",
                  "int f() { if (1) { int z = 1; z++; } return 0; }"):
            call = "f(1)" if "int z)" in f else "f()"
            src = f"int z = 0;\n{f}\nint main() {{\n    {call};\n    printf(\"%d\", 10 / z);\n    return 0;\n}}"
            msg, fixed = check(src)
            self.assertIn("on line 5: 'z' still holds the 0 assigned on line 1", msg, f)
            self.assertEqual(output(fixed), "10")

    def test_global_zero_that_is_changed_or_shadowed_is_not_assumed(self):
        for src in ("int z = 0; int set() { z = 5; return 0; } int main() { set(); return 10 / z; }",
                    "int z = 0; int f(int z) { return 10 / z; } int main() { return f(2); }",
                    "int z = 0; int main() { int z = 2; return 10 / z; }"):
            self.assertEqual(check(src)[0], NO_ISSUES)

    def test_divisions_behind_a_test_of_the_divisor_are_not_flagged(self):
        progs = {  # none of these can divide by zero; the suggested `int d = 1;` changed their output
            "if (d != 0) { x = 100 / d; }": "0",
            "if (d != 0 && 100 / d > 5) { x = 1; }": "0",
            "if (d == 0 || 100 / d > 5) { x = 7; }": "7",
            "if (d == 0) { printf(\"zero \"); } else { x = 100 / d; }": "zero 0",
            "if (d == 0) { printf(\"zero\"); return 0; } x = 100 / d;": "zero",
            "int k = 1; while (k <= 4) { if (d > 0) { x = x + 12 / d; } d = k; k++; }": "22",
        }
        for body, want in progs.items():
            src = f"int main() {{\n    int d = 0;\n    int x = 0;\n    {body}\n    printf(\"%d\", x);\n    return 0;\n}}"
            self.assertEqual(check(src)[0], NO_ISSUES, body)
            self.assertEqual(output(src), want)

    def test_more_guards_that_rule_out_zero(self):
        progs = {
            "if (d) { x = 100 / d; }": "0",
            "if (!d) { x = 3; } else { x = 100 / d; }": "3",
            "if (d == 5) { x = 100 / d; }": "0",
            "if (0 < d) { x = 100 / d; }": "0",
            "if (d == 0) { x = 1; } else if (100 / d > 2) { x = 2; }": "1",
            "if (d == 0) return 3; x = 100 / d;": "",
            "if (d != 0) { x = 1; } else { return 0; } x = 100 / d;": "",
            "int k = 0; while (k < 5) { k++; if (d == 0) break; x = 100 / d; }": "0",
        }
        for body, want in progs.items():
            src = f"int main() {{\n    int d = 0;\n    int x = 0;\n    {body}\n    printf(\"%d\", x);\n    return 0;\n}}"
            self.assertEqual(check(src)[0], NO_ISSUES, body)
            self.assertEqual(output(src), want)

    def test_tests_that_leave_the_divisor_zero_are_not_guards(self):
        progs = {  # each divides by zero; every test here mentioned d (or i), which used to hide it
            "if (d == 0) { x = 100 / d; }": 4,
            "if (!d) { x = 100 / d; }": 4,
            "if (d != 0) { x = 1; } else { x = 100 / d; }": 4,
            "if (d != 0 || 100 / d > 5) { x = 7; }": 4,
            "if (d != 0) { return 1; }\n    x = 100 / d;": 5,
            "if (x == 1) { x = 1; } else if (d > 0) { x = 100 / d; } else { x = 50 / d; }": 4,
            "while (d == 0) { x = 100 / d; d = 1; }": 4,
            "if (x > 9 && d == 0 || 100 / d > 1) { x = 5; }": 4,
            "int i = 0; while (i < 3) { x = x + 100 / i; i = i + 1; }": 4,
            "int i; for (i = 0; i < 3; i++) x = x + 100 / i;": 4,
        }
        for body, line in progs.items():
            src = f"int main() {{\n    int d = 0;\n    int x = 0;\n    {body}\n    printf(\"%d\", x);\n    return 0;\n}}"
            msg, fixed = check(src)
            self.assertIn(f"Possible division by zero on line {line}:", msg, body)
            output(fixed)  # the suggested edit runs without dividing by zero

    def test_a_test_covers_only_the_code_it_guards(self):
        for body in ("if (d != 0) { x = 100 / d; } x = 100 / d;", "if (d != 0) { d = 0; x = 100 / d; }"):
            msg = check(f"int main() {{\n    int d = 0;\n    int x = 0;\n    {body}\n    return x;\n}}")[0]
            self.assertIn("'d' still holds the 0 assigned on line", msg)

    def test_a_zero_declared_in_an_inner_scope_ends_with_it(self):
        progs = {  # the division uses the outer, non-zero variable; the edit `int d = 1;` changed the output
            "int d = 4;\n    {\n        int d = 0;\n        printf(\"%d \", d);\n    }": "0 25",
            "int d = 4;\n    int k = 0;\n    for (int d = 0; k < 2; k++) {\n        printf(\"%d \", d);\n    }": "0 0 25",
            "int d = 4;\n    if (d) {\n        int d = 0;\n        printf(\"%d \", d);\n    }": "0 25",
        }
        for decls, want in progs.items():
            src = f"int main() {{\n    {decls}\n    printf(\"%d\", 100 / d);\n    return 0;\n}}"
            self.assertEqual(check(src)[0], NO_ISSUES, decls)
            self.assertEqual(output(src), want)
        src = "int z = 5;\nint main() {\n    {\n        int z = 0;\n        printf(\"%d \", z);\n    }\n    printf(\"%d\", 10 / z);\n    return 0;\n}"
        self.assertEqual(check(src)[0], NO_ISSUES)
        self.assertEqual(output(src), "0 2")

    def test_an_outer_zero_is_back_after_a_block_that_shadowed_it(self):
        for outer in ("int z = 0;\nint main() {\n", "int main() {\n    int z = 0;\n"):
            src = outer + "    {\n        int z = 5;\n        printf(\"%d \", 10 / z);\n    }\n    printf(\"%d\", 10 / z);\n    return 0;\n}"
            msg, fixed = check(src)
            self.assertIn("on line 7: 'z' still holds the 0 assigned on line", msg)  # `int z = 5` cleared it
            self.assertEqual(output(fixed), "2 10")

    def test_a_call_may_change_a_global_that_a_block_shadows(self):
        src = ("int g = 0;\nint set() { g = 5; return 0; }\n{\n    int g = 1;\n    set();\n}\n"
               "printf(\"%d\", 10 / g);")
        self.assertEqual(check(src)[0], NO_ISSUES)
        self.assertEqual(output(src), "2")

    def test_incremented_variable_is_no_longer_zero(self):
        self.assertEqual(check("int main() { int d = 0; d++; return 10 / d; }")[0], NO_ISSUES)


class TestLoopRule(unittest.TestCase):
    def test_increment_counts_as_a_change(self):
        self.assertEqual(check("int main() { int i = 0; while (i < 3) { i++; } return 0; }")[0], NO_ISSUES)

    def test_change_through_a_pointer_counts(self):
        src = "int main() { int i = 0; int *p = &i; while (i < 3) { *p = *p + 1; } return 0; }"
        self.assertEqual(check(src)[0], NO_ISSUES)

    def test_condition_read_through_memory_may_change_through_an_alias(self):
        for src in ("int main() { int a[2]; int *p = a; a[0] = 0; while (a[0] < 3) { *p = *p + 1; } "
                    "printf(\"%d\", a[0]); return 0; }",
                    "int main() { int *p = malloc(4); *p = 0; int *q = p; while (*p < 3) { *q = *q + 1; } "
                    "printf(\"%d\", *p); return 0; }",
                    "int bump(int *a, int *b) { while (*a < 3) { *b = *b + 1; } return *a; } "
                    "int main() { int x = 0; printf(\"%d\", bump(&x, &x)); return 0; }"):
            self.assertEqual(check(src)[0], NO_ISSUES)
            self.assertEqual(output(src), "3")

    def test_condition_read_through_memory_is_checked_when_the_loop_writes_no_memory(self):
        for cond in ("a[0] < 3", "*p < 3", "s.v < 3"):
            src = ("struct S { int v; };\nint main() {\n    int a[2];\n    int *p = a;\n    struct S s;\n"
                   f"    a[0] = 0;\n    s.v = 0;\n    while ({cond}) {{\n        printf(\"x\");\n    }}\n    return 0;\n}}")
            self.assertIn("Possible infinite loop on line 8", check(src)[0], cond)  # was skipped as "indirect"

    def test_write_to_a_variable_whose_address_is_taken_counts_for_a_condition_read_through_memory(self):
        src = "int main() { int x = 0; int *p = &x; while (*p < 3) { x++; } printf(\"%d\", x); return 0; }"
        self.assertEqual(check(src)[0], NO_ISSUES)
        self.assertEqual(output(src), "3")

    def test_pointer_compared_directly_is_still_checked(self):
        src = "int main() { int *p = malloc(4); while (p != 0) { printf(\"x\"); } return 0; }"
        self.assertIn("Possible infinite loop", check(src)[0])  # only `&p` could change p

    def test_loop_that_can_break_is_not_flagged(self):
        src = "int main() { int x = 0; int y = 1; while (x < 3) { if (y) break; } return 0; }"
        self.assertEqual(check(src)[0], NO_ISSUES)

    def test_break_of_an_inner_loop_does_not_end_the_outer_loop(self):
        src = ("int main() {\n    int x = 0;\n    while (x < 3) {\n        while (1) { break; }\n"
               "        printf(\"a\");\n    }\n    return 0;\n}")
        msg, fixed = check(src)
        self.assertIn("Possible infinite loop on line 3", msg)  # the inner break used to count
        self.assertEqual(output(fixed), "aaa")

    def test_return_inside_an_inner_loop_ends_the_outer_loop(self):
        src = "int main() { int x = 0; while (x < 3) { while (1) { return 0; } } return 0; }"
        self.assertEqual(check(src)[0], NO_ISSUES)

    def test_no_edit_when_a_continue_would_skip_it(self):
        for loop in ("while (i < 5) {", "for (k = 0; i < 5; k++) {"):
            src = (f"int main() {{\n    int i = 0;\n    int k = 0;\n    {loop}\n"
                   f"        if (i == 2) continue;\n        printf(\"a\");\n    }}\n    return 0;\n}}")
            msg, fixed = check(src)
            self.assertIn("Possible infinite loop on line 4", msg)
            self.assertEqual(fixed, src)  # the added line came after the continue: still endless

    def test_no_edit_when_the_variable_is_on_both_sides(self):
        src = "int main() {\n    int d = 1;\n    while (d <= d) {\n        printf(\"a\");\n    }\n    return 0;\n}"
        msg, fixed = check(src)
        self.assertIn("Possible infinite loop on line 3", msg)
        self.assertEqual(fixed, src)  # `d = d + 1;` keeps `d <= d` true forever

    def test_no_edit_when_the_body_declares_the_variable(self):
        for src in ("int main() {\n    int i = 0;\n    while (i < 3) {\n        int i = 0;\n        printf(\"a\");\n    }\n"
                    "    return 0;\n}",
                    "int main() {\n    for (int i = 0; i < 3; ) {\n        int i = 7;\n        printf(\"a\");\n    }\n"
                    "    return 0;\n}"):
            msg, fixed = check(src)
            self.assertIn("Possible infinite loop", msg)
            self.assertEqual(fixed, src)  # `i = i + 1;` changed the body's own i: still endless

    def test_edit_when_the_for_init_declares_the_variable(self):
        src = "int main() {\n    for (int i = 0; i < 3; ) {\n        { int i = 7; }\n        printf(\"a\");\n    }\n    return 0;\n}"
        msg, fixed = check(src)
        self.assertIn("`i = i + 1;`", msg)  # the added line is in the for's scope, where i is the condition's
        self.assertEqual(output(fixed), "aaa")

    def test_for_loops_are_checked(self):
        src = "int main() { int j = 0; for (int i = 0; j < 3; i++) { printf(\"x\"); } return 0; }"
        self.assertIn("Possible infinite loop", check(src)[0])  # for loops were never visited

    def test_body_without_braces_is_reported_without_an_edit(self):
        src = "int main() { int x = 0; while (x < 3) printf(\"a\"); return 0; }"
        msg, fixed = check(src)  # used to crash inside the checker and report "looks sound"
        self.assertIn("Possible infinite loop", msg)
        self.assertEqual(fixed, src)

    def test_single_line_loop_is_not_edited_outside_its_braces(self):
        src = "int main() {\n    int i = 0;\n    while (i < 3) { printf(\"a\"); }\n    return 0;\n}"
        msg, fixed = check(src)
        self.assertIn("Possible infinite loop on line 3", msg)
        self.assertEqual(fixed, src)

    def test_suggested_fix_compiles_and_terminates(self):
        src = "int main() {\n    int i = 0;\n    while (i < 3) {\n        printf(\"a\");\n    }\n    return 0;\n}"
        msg, fixed = check(src)
        self.assertIn("`i = i + 1;`", msg)
        self.assertEqual(fixed.split("\n")[4], "        i = i + 1;")
        self.assertEqual(output(fixed), "aaa")

    def test_counting_down_suggests_a_decrement(self):
        src = "int main() {\n    int n = 2;\n    while (n > 0) {\n        printf(\"b\");\n    }\n    return 0;\n}"
        msg, fixed = check(src)
        self.assertIn("n = n - 1;", fixed)  # was always "+ 1", which never ends this loop
        self.assertEqual(output(fixed), "bb")


class TestErrors(unittest.TestCase):
    def test_unparsable_source_is_not_called_sound(self):
        msg, fixed = check("int main( {")
        self.assertTrue(msg.startswith("Could not run the checks"))
        self.assertEqual(fixed, "int main( {")



class TestFinalReview(unittest.TestCase):
    """Leftovers from the final review of the checks."""

    def test_a_global_written_outside_a_shadowing_block_is_not_constant(self):
        for src in ("int n = 0;\nint bump() {\n    { int n = 9; printf(\"%d \", n); }\n    n++;\n    return 0;\n}\n"
                    "int main() {\n    bump();\n    printf(\"%d\", 10 / n);\n    return 0;\n}",
                    "int z = 0;\nint f() { for (int z = 1; z < 2; z++) { } z = 4; return 0; }\n"
                    "int main() { f(); printf(\"%d\", 10 / z); return 0; }"):
            self.assertEqual(check(src)[0], NO_ISSUES)  # was flagged, and the edit changed the output

    def test_a_guard_set_in_the_body_does_not_cover_the_for_update(self):
        for body in ("for (i = 0; i < 3; i = i + 10 / d) {\n        if (d == 0) continue;\n    }",
                     "for (i = 0; i < 3; i = i + 10 / d)\n        if (!d) continue;"):
            src = f"int main() {{\n    int d = 0;\n    int i;\n    {body}\n    return 0;\n}}"
            self.assertIn("'d' still holds the 0 assigned on line 2", check(src)[0])  # continue runs the update

    def test_guard_literals_wrap_like_the_vm(self):
        for test in ("if (d < 2147483648) { printf(\"small\"); } else { x = 10 / d; }",
                     "if (d >= 4294967296) { x = 10 / d; }"):
            src = f"int main() {{\n    int d = 0;\n    int x = 0;\n    {test}\n    return x;\n}}"
            self.assertIn("'d' still holds the 0", check(src)[0])  # 2147483648 is -2147483648 in Mini C

    def test_a_branch_that_leaves_does_not_hide_the_other_branchs_zero(self):
        for body in ("if (x > 5) return 1;\n    else d = 0;", "if (d != 0) { d = 0; } else { return 1; }"):
            src = f"int main() {{\n    int d = 7;\n    int x = 3;\n    {body}\n    printf(\"%d\", 10 / d);\n    return 0;\n}}"
            msg, fixed = check(src)
            self.assertIn("Possible division by zero on line", msg)  # was missed: the leaving branch's state counted
            self.assertEqual(output(fixed), "10")

class TestLoopExits(unittest.TestCase):
    """break and continue send their state to different places: after the loop, and to the update."""

    def prog(self, decls, loop, tail=""):
        return f"int main() {{\n    {decls}\n    int i;\n    {loop}\n    {tail}\n    return 0;\n}}"

    def test_a_break_or_return_guard_still_covers_the_for_update(self):
        for body, want in (("{ if (d == 0) break; }", "0"), ("{ if (d == 0) return 0; }", "")):
            src = self.prog("int d = 0;", f"for (i = 0; i < 3; i = i + 10 / d) {body}",
                            'printf("%d", i);' if want else "")
            self.assertEqual(check(src)[0], NO_ISSUES)  # the update never runs with d == 0
            self.assertEqual(output(src), want)

    def test_a_zero_set_in_the_body_reaches_the_for_update(self):
        for cond in ("d != 0 && i < 3", "d && i < 3"):
            src = self.prog("int d = 5;", f"for (i = 0; {cond}; i = i + 10 / d) {{ d = 0; }}")
            self.assertIn("'d' still holds the 0 assigned on line 4", check(src)[0])  # the test guarded d before

    def test_the_state_at_a_break_reaches_the_code_after_the_loop(self):
        for decls, loop, want in (
                ("int d = 0;", "for (i = 1; i < 10; i++) { if (i == 3) { d = d + i; break; } }", "33"),
                ("int d = 0; i = 0;", "while (i < 10) { i++; if (i == 4) { d = i; break; } }", "25"),
                ("int d = 0;", "for (i = 1; i < 3; i++) { if (i == 2) { d = 5; continue; } }", "20")):
            src = self.prog(decls.replace(" i = 0;", ""), loop.replace("while", "i = 0; while"), 'printf("%d", 100 / d);')
            self.assertEqual(check(src)[0], NO_ISSUES)
            self.assertEqual(output(src), want)


class TestFallThrough(unittest.TestCase):
    """What follows an if (or a loop body) is what holds at the end of the paths that reach it."""

    def test_guards_from_nested_leaving_branches_are_kept(self):
        for body, want in (("if (x > 5) return 1;\n    else if (d == 0) return 2;\n    printf(\"%d\", 10 / d);", ""),
                           ("for (i = 0; i < 3; i = i + 10 / d) { if (i > 5) break; else if (d == 0) break; }\n    printf(\"%d\", i);", "0")):
            src = f"int main() {{\n    int d = 0;\n    int x = 1;\n    int i;\n    {body}\n    return 0;\n}}"
            self.assertEqual(check(src)[0], NO_ISSUES)  # the division never runs with d == 0
            self.assertEqual(output(src), want)

    def test_the_update_is_skipped_when_every_pass_leaves(self):
        for body in ("{ if (d != 0) continue; break; }", "{ printf(\"x\"); break; }"):
            src = f"int main() {{\n    int d = 0;\n    int i;\n    for (i = 0; i < 3; i = i + 10 / d) {body}\n    return 0;\n}}"
            self.assertEqual(check(src)[0], NO_ISSUES)

    def test_a_zero_set_under_a_guard_is_seen(self):
        src = "int main() {\n    int d = 5;\n    int x = 1;\n    if (d != 0) {\n        if (x) { d = 0; } else { return 1; }\n        printf(\"%d\", 10 / d);\n    }\n    return 0;\n}"
        self.assertIn("Possible division by zero on line 6", check(src)[0])  # the outer test's guard hid it


class TestCodeRabbitReview(unittest.TestCase):
    """Findings from the CodeRabbit review of PR #2."""

    def test_a_shadowing_declaration_does_not_leak_through_continue(self):
        src = ("int main() {\n    int d = 5;\n    for (int i = 0; i < 1; i = i + 10 / d) {\n"
               "        int d = 0;\n        continue;\n    }\n    return 0;\n}")
        self.assertEqual(check(src)[0], NO_ISSUES)  # the update divides by the outer d = 5

    def test_a_semicolon_in_a_comment_is_not_the_end_of_the_statement(self):
        src = ("int main() {\n    for (int i = 0; i < 3; ) {\n        printf( // message;\n"
               "            \"x\");\n    }\n    return 0;\n}")
        msg, fixed = check(src)
        self.assertIn("Possible infinite loop on line 2", msg)
        self.assertEqual(fixed, src)  # the edit used to land inside printf's argument list

    def test_a_constant_that_wraps_to_0_is_a_zero_divisor(self):
        self.assertIn("4294967296, which is 0 as a 32-bit int", check("int main() { return 1 / 4294967296; }")[0])
        self.assertIn("'d' still holds the 0", check("int main() { int d = 4294967296; return 1 / d; }")[0])


if __name__ == "__main__":
    unittest.main()
