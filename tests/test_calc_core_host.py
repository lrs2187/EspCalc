#!/usr/bin/env python3
"""Host contract tests for the pure-Python linear calculator core (src/calc)."""
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from calc import (  # noqa: E402
    Atom, CalcError, Calculator, ExpressionEditor, MODE_EDIT, MODE_RESULT,
    MESSAGES, KIND_SYNTAX, KIND_DIV_ZERO, KIND_OVERFLOW, KIND_UNDEFINED,
    parse, tokenize, evaluate, format_result,
)
from calc.nodes import Binary, Unary, Number  # noqa: E402


def type_into(session, expression):
    for ch in expression:
        if "0" <= ch <= "9":
            session.insert_digit(ch)
        elif ch == ".":
            session.insert_dot()
        elif ch in "+-×÷":
            session.insert_operator(ch)
        elif ch == "(":
            session.insert_lparen()
        elif ch == ")":
            session.insert_rparen()
        else:
            raise ValueError("unsupported character %r" % ch)
    return session


def typed(expression):
    return type_into(Calculator(), expression)


def atoms_of(expression):
    return list(typed(expression).editor.atoms)


def atom(kind, text):
    return Atom(kind, text)


class CalcFormatTests(unittest.TestCase):
    def test_fixed_notation_and_trimming(self):
        self.assertEqual(format_result(0.0), "0")
        self.assertEqual(format_result(-0.0), "0")
        self.assertEqual(format_result(7.0), "7")
        self.assertEqual(format_result(2.5), "2.5")
        self.assertEqual(format_result(-3.25), "-3.25")
        self.assertEqual(format_result(100.0), "100")
        self.assertEqual(format_result(2.50), "2.5")
        self.assertEqual(format_result(123.456), "123.456")
        self.assertEqual(format_result(1e15), "1000000000000000")
        self.assertEqual(format_result(1234567890123456.0), "1234567890123456")
        self.assertEqual(format_result(0.00001), "0.00001")
        self.assertEqual(format_result(1e-9), "0.000000001")

    def test_sixteen_significant_digits_hide_binary_noise(self):
        self.assertEqual(format_result(0.1 + 0.2), "0.3")
        self.assertEqual(format_result(1.0 / 3), "0.3333333333333333")
        self.assertEqual(format_result(2.0 / 3), "0.6666666666666666")
        self.assertEqual(format_result(1.0 / 7), "0.1428571428571428")
        self.assertEqual(format_result(2.0 / 7), "0.2857142857142857")
        self.assertEqual(format_result(1.0000000000000003e-09), "0.000000001")

    def test_scientific_notation_outside_fixed_range(self):
        self.assertEqual(format_result(1e16), "1E+16")
        self.assertEqual(format_result(-1e16), "-1E+16")
        self.assertEqual(format_result(1e-10), "1E-10")
        self.assertEqual(format_result(-1e-10), "-1E-10")
        self.assertEqual(format_result(1.5e-10), "1.5E-10")
        self.assertEqual(format_result(1.2345678901234567e19), "1.234567890123457E+19")
        self.assertEqual(format_result(1e308), "1E+308")
        self.assertEqual(format_result(5e-324), "4.940656458412465E-324")

    def test_rounding_carry_can_push_into_scientific(self):
        self.assertEqual(format_result(9.999999999999999e15), "1E+16")

    def test_non_finite_values_are_rejected(self):
        for value in (float("inf"), float("-inf"), float("nan")):
            with self.assertRaises(ValueError):
                format_result(value)


class CalcParserTests(unittest.TestCase):
    def test_tokenize_spans(self):
        atoms = [atom("digit", "1"), atom("dot", "."), atom("digit", "5"),
                 atom("op", "+"), atom("ans", "Ans")]
        self.assertEqual(tokenize(atoms), [
            ("number", 1.5, 0, 3),
            ("op", "+", 3, 4),
            ("ans", "Ans", 4, 5),
        ])

    def test_ast_precedence_associativity_and_spans(self):
        tree = parse(atoms_of("1+2×3"))
        self.assertIsInstance(tree, Binary)
        self.assertEqual((tree.op, tree.start, tree.end, tree.op_index),
                         ("+", 0, 5, 1))
        self.assertEqual(tree.left.value, 1.0)
        self.assertIsInstance(tree.right, Binary)
        self.assertEqual((tree.right.op, tree.right.op_index), ("×", 3))
        self.assertEqual(tree.right.start, 2)
        self.assertEqual(tree.right.end, 5)

        tree = parse(atoms_of("1-2-3"))
        self.assertEqual((tree.op, tree.op_index), ("-", 3))
        self.assertIsInstance(tree.left, Binary)
        self.assertEqual((tree.left.op, tree.left.op_index), ("-", 1))
        self.assertEqual(tree.right.value, 3.0)

        tree = parse(atoms_of("8÷4÷2"))
        self.assertEqual((tree.op, tree.op_index), ("÷", 3))
        self.assertEqual(tree.left.op, "÷")

    def test_ast_unary_nodes(self):
        tree = parse([atom("op", "-"), atom("op", "-"), atom("digit", "2")])
        self.assertIsInstance(tree, Unary)
        self.assertEqual((tree.op, tree.start, tree.end, tree.op_index),
                         ("-", 0, 3, 0))
        self.assertIsInstance(tree.operand, Unary)
        self.assertEqual(tree.operand.operand.value, 2.0)

        tree = parse(atoms_of("2×-3"))
        self.assertEqual(tree.op, "×")
        self.assertIsInstance(tree.right, Unary)

    def test_literal_forms(self):
        self.assertEqual(evaluate(parse(atoms_of(".5+.5"))), 1.0)
        self.assertEqual(evaluate(parse(atoms_of("1.+2."))), 3.0)
        self.assertEqual(evaluate(parse([atom("dot", "."), atom("digit", "5")])), 0.5)
        self.assertEqual(evaluate(parse([atom("digit", "1"), atom("dot", ".")])), 1.0)

    def test_parser_errors_report_atom_positions(self):
        cases = [
            ([], 0),
            ([atom("dot", ".")], 0),
            ([atom("digit", "1"), atom("dot", "."), atom("digit", "2"),
              atom("dot", "."), atom("digit", "3")], 0),
            (atoms_of("()"), 1),
            (atoms_of("2(3)"), 1),
            (atoms_of("1+2)"), 3),
            (atoms_of("×3"), 0),
            ([atom("digit", "2"), atom("op", "×"), atom("op", "÷"),
              atom("digit", "3")], 2),
            ([atom("digit", "1"), atom("op", "+"), atom("op", "×"),
              atom("digit", "2")], 2),
            (atoms_of("2+"), 2),
            (atoms_of("1+("), 3),
            (atoms_of("(1+2))"), 5),
        ]
        for atoms, position in cases:
            with self.subTest(atoms=atoms):
                with self.assertRaises(CalcError) as caught:
                    parse(atoms)
                self.assertEqual(caught.exception.kind, KIND_SYNTAX)
                self.assertEqual(caught.exception.position, position)
                self.assertEqual(caught.exception.message, MESSAGES[KIND_SYNTAX])

    def test_literal_overflow_is_reported_at_number_start(self):
        atoms = [atom("digit", "9")] * 400
        with self.assertRaises(CalcError) as caught:
            parse(atoms)
        self.assertEqual(caught.exception.kind, KIND_OVERFLOW)
        self.assertEqual(caught.exception.position, 0)
        self.assertEqual(caught.exception.message, MESSAGES[KIND_OVERFLOW])

    def test_undefined_ans(self):
        with self.assertRaises(CalcError) as caught:
            evaluate(parse([atom("ans", "Ans")]), None)
        self.assertEqual(caught.exception.kind, KIND_UNDEFINED)

    def test_auto_close_only_at_end_and_buffer_untouched(self):
        session = typed("(1+2")
        self.assertEqual(session.evaluate(), 3.0)
        self.assertEqual(session.text, "(1+2")
        self.assertEqual(len(session.editor.atoms), 4)
        self.assertEqual(typed("((1+2)×3").evaluate(), 9.0)
        self.assertEqual(typed("(1+2×(3").evaluate(), 7.0)

    def test_missing_operator_before_paren_is_syntax_error(self):
        session = typed("2(3)")
        self.assertIsNone(session.evaluate())
        self.assertEqual(session.error.kind, KIND_SYNTAX)
        self.assertEqual(session.text, "2(3)")


class CalcEvaluationTests(unittest.TestCase):
    def assertValue(self, expression, expected):
        session = typed(expression)
        value = session.evaluate()
        self.assertIsNone(session.error, expression)
        self.assertEqual(value, expected, expression)
        self.assertEqual(session.ans, expected, expression)
        self.assertEqual(session.mode, MODE_RESULT, expression)
        self.assertEqual(session.result_text, format_result(expected), expression)
        return session

    def test_four_operations_and_precedence(self):
        cases = [
            ("1+2×3", 7.0),
            ("2×3+4×5", 26.0),
            ("(1+2)×3", 9.0),
            ("8÷4÷2", 1.0),
            ("10-2-3", 5.0),
            ("2+3×4-6÷2", 11.0),
            ("1÷4", 0.25),
            ("1.5×2", 3.0),
            ("0.1+0.2×1", 0.1 + 0.2 * 1),
            ("1÷3×3", 1.0),
            ("2×(3+4)", 14.0),
            ("100÷(2+3)÷4", 5.0),
        ]
        for expression, expected in cases:
            self.assertValue(expression, expected)

    def test_unary_signs(self):
        cases = [
            ("-2×3", -6.0),
            ("2×-3", -6.0),
            ("2÷-4", -0.5),
            ("2+-3", -1.0),
            ("2-(-3)", 5.0),
            ("+5", 5.0),
            ("-(2+3)", -5.0),
            ("2×(-3)", -6.0),
            ("-(2×-3)", 6.0),
            ("-2+3", 1.0),
            ("(-2)×(-3)", 6.0),
        ]
        for expression, expected in cases:
            self.assertValue(expression, expected)

    def test_repeated_unary_minus_from_parser(self):
        atoms = [atom("op", "-"), atom("op", "-"), atom("digit", "2")]
        self.assertEqual(evaluate(parse(atoms)), 2.0)

    def test_result_text_uses_formatter(self):
        session = self.assertValue("0.1+0.2", 0.1 + 0.2)
        self.assertEqual(session.result_text, "0.3")
        session = self.assertValue("1÷3×3", 1.0)
        self.assertEqual(session.result_text, "1")
        session = typed("1÷3")
        session.evaluate()
        self.assertEqual(session.result_text, "0.3333333333333333")
        session = typed("-0")
        session.evaluate()
        self.assertEqual(session.result_text, "0")

    def test_ans_used_by_evaluator(self):
        tree = parse([atom("ans", "Ans"), atom("op", "×"), atom("digit", "2")])
        self.assertEqual(evaluate(tree, 21.0), 42.0)


class CalcErrorTests(unittest.TestCase):
    def assertError(self, expression, kind, position):
        session = typed(expression)
        self.assertIsNone(session.evaluate())
        self.assertIsNotNone(session.error)
        self.assertEqual(session.error.kind, kind, expression)
        self.assertEqual(session.error.position, position, expression)
        self.assertEqual(session.error.message, MESSAGES[kind], expression)
        self.assertEqual(session.result_text, MESSAGES[kind], expression)
        self.assertEqual(session.mode, MODE_EDIT, expression)
        self.assertEqual(session.text, expression)
        self.assertEqual(session.cursor, position, expression)
        self.assertIsNone(session.ans, expression)
        return session

    def test_syntax_errors(self):
        cases = [
            ("", 0),
            ("2+", 2),
            ("()", 1),
            ("2(3)", 1),
            ("1+2)", 3),
            ("×3", 0),
            ("1+(", 3),
            ("(1+2))", 5),
            ("1÷", 2),
            ("(", 1),
        ]
        for expression, position in cases:
            with self.subTest(expression=expression):
                self.assertError(expression, KIND_SYNTAX, position)

    def test_division_by_zero(self):
        self.assertError("1÷0", KIND_DIV_ZERO, 1)
        self.assertError("0÷0", KIND_DIV_ZERO, 1)
        self.assertError("1÷(2-2)", KIND_DIV_ZERO, 1)
        self.assertError("1÷-0", KIND_DIV_ZERO, 1)
        self.assertError("1÷(0×5)", KIND_DIV_ZERO, 1)

    def test_overflow(self):
        self.assertError("9" * 400, KIND_OVERFLOW, 0)
        self.assertError("1" + "0" * 308 + "×" + "1" + "0" * 308,
                         KIND_OVERFLOW, 309)
        self.assertError("9" * 308 + "+" + "9" * 308, KIND_OVERFLOW, 308)

    def test_error_cursor_can_be_used_to_fix_expression(self):
        session = typed("2+")
        session.evaluate()
        self.assertEqual(session.cursor, 2)
        session.insert_digit("3")
        self.assertEqual(session.text, "2+3")
        self.assertIsNone(session.error)
        self.assertIsNone(session.result_text)
        self.assertEqual(session.evaluate(), 5.0)

    def test_navigation_keeps_error_until_edit(self):
        session = typed("1÷0")
        session.evaluate()
        session.move_right()
        self.assertEqual(session.cursor, 2)
        self.assertIsNotNone(session.error)
        self.assertEqual(session.result_text, "除数不能为零")
        session.backspace()
        self.assertEqual(session.text, "10")
        self.assertIsNone(session.error)
        self.assertIsNone(session.result_text)
        self.assertEqual(session.evaluate(), 10.0)


class CalcEditorTests(unittest.TestCase):
    def test_atom_granularity_and_cursor_movement(self):
        session = typed("12.5")
        self.assertEqual(len(session.editor.atoms), 4)
        self.assertEqual([a.kind for a in session.editor.atoms],
                         ["digit", "digit", "dot", "digit"])
        self.assertEqual(session.cursor, 4)
        session.move_left()
        self.assertEqual(session.cursor, 3)
        session.move_left()
        session.move_left()
        session.move_left()
        self.assertEqual(session.cursor, 0)
        session.move_left()
        self.assertEqual(session.cursor, 0)
        session.move_right()
        self.assertEqual(session.cursor, 1)
        session.end()
        self.assertEqual(session.cursor, 4)
        session.move_right()
        self.assertEqual(session.cursor, 4)
        session.home()
        self.assertEqual(session.cursor, 0)

    def test_insert_digit_in_middle(self):
        session = typed("12")
        session.move_left()
        session.insert_digit("3")
        self.assertEqual(session.text, "132")
        self.assertEqual(session.cursor, 2)
        self.assertEqual(session.evaluate(), 132.0)

    def test_decimal_point_rules(self):
        session = typed(".")
        self.assertEqual(session.text, "0.")
        self.assertEqual(session.evaluate(), 0.0)

        session = typed("1.2")
        session.insert_dot()
        self.assertEqual(session.text, "1.2")
        session.move_left()
        session.move_left()
        self.assertEqual(session.cursor, 1)
        session.insert_dot()
        self.assertEqual(session.text, "1.2")
        self.assertEqual(session.cursor, 1)
        session.home()
        session.insert_dot()
        self.assertEqual(session.text, "1.2")

        session = typed("12")
        session.move_left()
        session.insert_dot()
        self.assertEqual(session.text, "1.2")
        self.assertEqual(session.cursor, 2)
        self.assertEqual(session.evaluate(), 1.2)

        session = typed("12")
        session.home()
        session.insert_dot()
        self.assertEqual(session.text, "0.12")
        self.assertEqual(session.cursor, 2)
        self.assertEqual(session.evaluate(), 0.12)

        session = typed("2+")
        session.insert_dot()
        self.assertEqual(session.text, "2+0.")
        self.assertEqual(session.cursor, 4)
        session.insert_digit("5")
        self.assertEqual(session.text, "2+0.5")
        self.assertEqual(session.evaluate(), 2.5)

    def test_operator_replaces_previous_operator(self):
        session = typed("2+")
        session.insert_operator("×")
        self.assertEqual(session.text, "2×")
        self.assertEqual(session.cursor, 2)
        session.insert_operator("÷")
        self.assertEqual(session.text, "2÷")
        session.insert_operator("+")
        self.assertEqual(session.text, "2+")

        session = typed("2-")
        session.insert_operator("+")
        self.assertEqual(session.text, "2+")
        self.assertEqual(session.cursor, 2)

        session = typed("2+-")
        self.assertEqual(session.text, "2+-")
        session.insert_operator("×")
        self.assertEqual(session.text, "2×")
        session.insert_digit("3")
        self.assertEqual(session.evaluate(), 6.0)

        session = typed("2×-")
        session.insert_operator("+")
        self.assertEqual(session.text, "2+")
        session.insert_digit("3")
        self.assertEqual(session.evaluate(), 5.0)

    def test_minus_as_unary_and_double_minus_ignored(self):
        session = typed("2×-")
        self.assertEqual(session.text, "2×-")
        session.insert_operator("-")
        self.assertEqual(session.text, "2×-")
        session.insert_digit("3")
        self.assertEqual(session.evaluate(), -6.0)

        session = typed("2-")
        session.insert_operator("-")
        self.assertEqual(session.text, "2-")
        session.insert_digit("3")
        self.assertEqual(session.evaluate(), -1.0)

        session = typed("-")
        session.insert_operator("-")
        self.assertEqual(session.text, "-")
        session.insert_digit("2")
        self.assertEqual(session.evaluate(), -2.0)

    def test_operator_inside_number(self):
        session = typed("12")
        session.move_left()
        session.insert_operator("+")
        self.assertEqual(session.text, "1+2")
        self.assertEqual(session.cursor, 2)
        self.assertEqual(session.evaluate(), 3.0)

        session = typed("12")
        session.move_left()
        session.insert_operator("-")
        self.assertEqual(session.text, "1-2")
        self.assertEqual(session.evaluate(), -1.0)

    def test_operator_runs_are_replaced_as_a_whole(self):
        session = typed("1+2×")
        session.insert_operator("÷")
        self.assertEqual(session.text, "1+2÷")
        self.assertEqual(session.cursor, 4)

        session = typed("1+2+-")
        self.assertEqual(session.text, "1+2+-")
        session.insert_operator("÷")
        self.assertEqual(session.text, "1+2÷")
        self.assertEqual(session.cursor, 4)
        session.insert_digit("4")
        self.assertEqual(session.evaluate(), 1.5)

    def test_backspace_clear_and_invalid_input(self):
        session = typed("12+3")
        session.move_left()
        session.move_left()
        session.backspace()
        self.assertEqual(session.text, "1+3")
        self.assertEqual(session.cursor, 1)
        session.home()
        session.backspace()
        self.assertEqual(session.text, "1+3")
        self.assertEqual(session.cursor, 0)
        session.clear()
        self.assertEqual(session.text, "")
        self.assertEqual(session.cursor, 0)
        with self.assertRaises(ValueError):
            session.insert_digit("a")
        with self.assertRaises(ValueError):
            session.insert_operator("*")
            session.insert_digit("12")

    def test_parentheses_insert_and_delete_as_atoms(self):
        session = typed("(1+2")
        self.assertEqual([a.kind for a in session.editor.atoms],
                         ["lparen", "digit", "op", "digit"])
        session.home()
        session.backspace()
        self.assertEqual(session.text, "(1+2")
        session.end()
        session.insert_rparen()
        self.assertEqual(session.text, "(1+2)")
        self.assertEqual(session.cursor, 5)
        session.backspace()
        self.assertEqual(session.text, "(1+2")
        session.move_left()
        session.move_left()
        session.backspace()
        self.assertEqual(session.text, "(+2")


class CalcSessionTests(unittest.TestCase):
    def test_result_state_keeps_expression(self):
        session = typed("1+2×3")
        self.assertEqual(session.evaluate(), 7.0)
        self.assertEqual(session.mode, MODE_RESULT)
        self.assertEqual(session.result_text, "7")
        self.assertIsNone(session.error)
        self.assertEqual(session.text, "1+2×3")
        self.assertEqual(session.cursor, 5)
        self.assertEqual(session.ans, 7.0)
        self.assertEqual(len(session.history), 1)

    def test_digit_or_dot_after_result_starts_fresh_expression(self):
        session = typed("2+3")
        session.evaluate()
        session.insert_digit("5")
        self.assertEqual(session.mode, MODE_EDIT)
        self.assertEqual(session.text, "5")
        self.assertEqual(session.cursor, 1)
        self.assertIsNone(session.result_text)
        self.assertEqual(session.ans, 5.0)
        self.assertEqual(session.evaluate(), 5.0)

        session.insert_dot()
        self.assertEqual(session.mode, MODE_EDIT)
        self.assertEqual(session.text, "0.")
        self.assertEqual(session.cursor, 2)
        self.assertIsNone(session.result_text)

        session = typed("4")
        session.evaluate()
        session.insert_lparen()
        self.assertEqual(session.text, "(")
        self.assertEqual(session.mode, MODE_EDIT)
        self.assertIsNone(session.result_text)

    def test_operator_after_result_starts_with_ans(self):
        session = typed("2+3")
        session.evaluate()
        session.insert_operator("+")
        self.assertEqual(session.mode, MODE_EDIT)
        self.assertEqual(session.text, "Ans+")
        self.assertEqual(session.cursor, 2)
        session.insert_digit("2")
        self.assertEqual(session.text, "Ans+2")
        self.assertEqual(session.evaluate(), 7.0)
        self.assertEqual(session.result_text, "7")

        session.insert_operator("-")
        self.assertEqual(session.text, "Ans-")
        session.insert_digit("2")
        self.assertEqual(session.evaluate(), 5.0)

        session.insert_operator("×")
        self.assertEqual(session.text, "Ans×")
        session.insert_digit("2")
        self.assertEqual(session.evaluate(), 10.0)

        session.insert_operator("÷")
        self.assertEqual(session.text, "Ans÷")
        session.insert_digit("5")
        self.assertEqual(session.evaluate(), 2.0)

    def test_ans_chain_reuses_last_result(self):
        session = typed("1÷3")
        session.evaluate()
        session.insert_operator("×")
        session.insert_digit("3")
        self.assertEqual(session.evaluate(), 1.0)
        self.assertEqual(session.result_text, "1")

    def test_result_navigation_returns_to_previous_expression(self):
        session = typed("12+3")
        session.evaluate()
        session.move_left()
        self.assertEqual(session.mode, MODE_EDIT)
        self.assertEqual(session.text, "12+3")
        self.assertEqual(session.cursor, 3)
        self.assertIsNone(session.result_text)
        self.assertEqual(session.ans, 15.0)
        session.move_right()
        self.assertEqual(session.cursor, 4)
        session.insert_digit("4")
        self.assertEqual(session.text, "12+34")

        session = typed("1+2")
        session.evaluate()
        session.home()
        self.assertEqual(session.cursor, 0)
        self.assertEqual(session.text, "1+2")

        session = typed("1+2")
        session.evaluate()
        session.end()
        self.assertEqual(session.cursor, 3)

    def test_backspace_after_result_deletes_last_atom(self):
        session = typed("1+2")
        session.home()
        session.evaluate()
        session.backspace()
        self.assertEqual(session.mode, MODE_EDIT)
        self.assertEqual(session.text, "1+")
        self.assertEqual(session.cursor, 2)
        self.assertIsNone(session.result_text)
        self.assertIsNone(session.error)

        session = typed("12+3")
        session.evaluate()
        session.backspace()
        self.assertEqual(session.text, "12+")
        self.assertEqual(session.cursor, 3)

    def test_clear_resets_buffer_output_but_keeps_ans_and_history(self):
        session = typed("2+3")
        session.evaluate()
        self.assertEqual(session.ans, 5.0)
        session.clear()
        self.assertEqual(session.text, "")
        self.assertEqual(session.cursor, 0)
        self.assertEqual(session.mode, MODE_EDIT)
        self.assertIsNone(session.result_text)
        self.assertIsNone(session.error)
        self.assertEqual(session.ans, 5.0)
        self.assertEqual(len(session.history), 1)
        session.insert_operator("+")
        self.assertEqual(session.text, "+")
        self.assertEqual(session.error, None)

    def test_clear_hides_error(self):
        session = typed("2+")
        session.evaluate()
        self.assertIsNotNone(session.error)
        session.clear()
        self.assertIsNone(session.error)
        self.assertIsNone(session.result_text)
        self.assertEqual(session.mode, MODE_EDIT)

    def test_exe_in_result_mode_is_idempotent(self):
        session = typed("1+2")
        self.assertEqual(session.evaluate(), 3.0)
        self.assertEqual(session.evaluate(), 3.0)
        self.assertEqual(len(session.history), 1)
        self.assertEqual(session.mode, MODE_RESULT)
        self.assertEqual(session.result_text, "3")

    def test_failed_evaluation_keeps_previous_ans_and_history(self):
        session = typed("2+3")
        session.evaluate()
        session.insert_digit("1")
        session.insert_operator("÷")
        session.insert_digit("0")
        self.assertIsNone(session.evaluate())
        self.assertEqual(session.text, "1÷0")
        self.assertEqual(session.error.kind, KIND_DIV_ZERO)
        self.assertEqual(session.ans, 5.0)
        self.assertEqual(len(session.history), 1)
        self.assertEqual(session.mode, MODE_EDIT)

    def test_history_recall_cycles_and_restores_draft(self):
        session = Calculator()
        self.assertFalse(session.history_prev())
        self.assertFalse(session.history_next())

        type_into(session, "1+1")
        session.evaluate()
        session.clear()
        type_into(session, "2×3")
        session.evaluate()
        self.assertEqual(len(session.history), 2)
        self.assertEqual(session.history[0].text, "1+1")
        self.assertEqual(session.history[1].text, "2×3")
        self.assertEqual(session.history[1].value, 6.0)
        session.clear()

        self.assertTrue(session.history_prev())
        self.assertEqual(session.text, "2×3")
        self.assertEqual(session.mode, MODE_EDIT)
        self.assertEqual(session.cursor, 3)
        self.assertIsNone(session.result_text)
        self.assertIsNone(session.error)

        self.assertTrue(session.history_prev())
        self.assertEqual(session.text, "1+1")
        self.assertEqual(session.cursor, 3)
        self.assertFalse(session.history_prev())
        self.assertEqual(session.text, "1+1")

        self.assertTrue(session.history_next())
        self.assertEqual(session.text, "2×3")
        self.assertTrue(session.history_next())
        self.assertEqual(session.text, "")
        self.assertEqual(session.cursor, 0)
        self.assertFalse(session.history_next())

    def test_history_recall_restores_non_empty_draft(self):
        session = typed("1+1")
        session.evaluate()
        session.clear()
        type_into(session, "4")
        self.assertTrue(session.history_prev())
        self.assertEqual(session.text, "1+1")
        self.assertEqual(session.mode, MODE_EDIT)
        self.assertTrue(session.history_next())
        self.assertEqual(session.text, "4")
        self.assertEqual(session.cursor, 1)
        self.assertEqual(session.mode, MODE_EDIT)

    def test_history_browse_is_cancelled_by_editing(self):
        session = typed("1+2")
        session.evaluate()
        session.clear()
        session.history_prev()
        self.assertEqual(session.text, "1+2")
        session.insert_digit("3")
        self.assertEqual(session.text, "1+23")
        self.assertFalse(session.history_next())
        self.assertEqual(session.text, "1+23")

    def test_history_prev_from_result_shows_expression_for_editing(self):
        session = typed("1+2")
        session.evaluate()
        self.assertEqual(session.mode, MODE_RESULT)
        self.assertTrue(session.history_prev())
        self.assertEqual(session.mode, MODE_EDIT)
        self.assertEqual(session.text, "1+2")
        self.assertEqual(session.cursor, 3)
        self.assertIsNone(session.result_text)
        self.assertEqual(session.ans, 3.0)

    def test_history_entries_are_immutable_snapshots(self):
        session = typed("1+2")
        session.evaluate()
        self.assertEqual(session.history[0].text, "1+2")
        session.move_left()
        self.assertEqual(session.history[0].text, "1+2")

    def test_result_parenthesised_expression_can_be_edited(self):
        session = typed("(1+2" )
        session.evaluate()
        session.insert_operator("×")
        self.assertEqual(session.text, "Ans×")
        session.insert_digit("4")
        self.assertEqual(session.evaluate(), 12.0)


if __name__ == "__main__":
    unittest.main()
