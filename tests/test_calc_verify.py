import unittest

from calc import CalculationError, calculate
from verify import clean_citations, excerpt, unverified_numbers


class CalculatorTest(unittest.TestCase):
    def test_results(self):
        for expression, result, approximate in [
            ("230/5", "46", False), ("0.1 + 0.2", "0.3", False), ("-4.22 + 10", "5.78", False),
            ("0.5 * 4.5 * 3.2^2", "23.04", False), ("12.5% * 1,200", "150", False), ("round(2.675, 2)", "2.68", True),
            ("(118.00 - 123.20) / 123.20 * 100", "-4.22077922078", True), ("mean(1, 2, 4)", "2.33333333333", True),
            ("6.02214076e23 * 2", "1204428152000000000000000", False),
        ]:
            with self.subTest(expression=expression):
                outcome = calculate(expression)
                self.assertEqual((outcome["result"], outcome["approximate"]), (result, approximate))

    def test_unsafe_or_impossible_input_is_refused(self):
        for expression in ["__import__('os')", "open('x')", "a.b", "[1]*9", "9**9**9", "1/0", "sqrt(-1)", "", "1" * 500,
                           "factorial(100000)", "exp(10**9)"]:
            with self.subTest(expression=expression[:30]), self.assertRaises(CalculationError):
                calculate(expression)


class VerifyTest(unittest.TestCase):
    def test_citations_to_missing_passages_are_removed(self):
        answer, cited = clean_citations("A [S1, S9] B [S2] C [S0]", 2)
        self.assertEqual(answer, "A [S1] B [S2] C ")
        self.assertEqual(cited, ["S1", "S2"])

    def test_unsupported_numbers_are_flagged(self):
        self.assertEqual(unverified_numbers("In 2025 it rose.", ["| FY2025 (USD m) |"], []), [])
        evidence = ["| South | 123.20 | 118.00 | -4.22% |", "Staff: 1,240"]
        calculations = [calculate("118.00 - 123.20"), calculate("118.00/123.20")]
        good = "1. South fell from 123.20 to 118.00 [S1], a change of -5.2 (ratio 0.958, or 95.8%). Staff 1240, page 14."
        self.assertEqual(unverified_numbers(good, evidence, calculations), [])
        self.assertEqual(unverified_numbers("Revenue was 181.00 with 1,420 staff.", evidence, []), ["181.00", "1,420"])

    def test_excerpt_is_verbatim_and_picks_the_supporting_line(self):
        passage = "\n".join(f"Filler sentence about topic {i} and nothing else." for i in range(20)) + "\nThe dividend was 0.35 per share."
        result = excerpt(passage, "What dividend per share?")
        self.assertIn("The dividend was 0.35 per share.", result)
        self.assertIn(result.strip("…"), " ".join(passage.split()))
