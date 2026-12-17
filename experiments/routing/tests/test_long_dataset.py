"""Solve every long-calculation question a second way, from its text alone.

    python -m unittest discover experiments/routing/tests
"""
import math
import re
import sys
import unittest
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import long_dataset as ld  # noqa: E402


def ints(text):
    return [int(x.replace(",", "")) for x in re.findall(r"\d[\d,]*\d|\d", text)]


def solve(family, q):
    if family == "power_digit_sum":             # schoolbook multiplication on a digit list
        a, k = ints(q)
        digits = [1]
        for _ in range(k):
            carry = 0
            for i, d in enumerate(digits):
                carry, digits[i] = divmod(d * a + carry, 10)
            while carry:
                carry, d = divmod(carry, 10)
                digits.append(d)
        return sum(digits)
    if family == "josephus":                    # recurrence instead of simulation
        n, k = int(re.match(r"(\d+)", q)[1]), int(re.search(r"counted (\d+) leaves", q)[1])
        pos = 0
        for size in range(2, n + 1):
            pos = (pos + k) % size
        return pos + 1
    if family == "collatz_steps":               # strip factors of two in one go
        n, steps = ints(q)[0], 0
        while True:
            twos = (n & -n).bit_length() - 1
            n >>= twos
            steps += twos
            if n == 1:
                return steps
            n, steps = 3 * n + 1, steps + 1
    if family == "recurrence_mod":              # matrix power on (a(n), a(n-1), n+1, 1)
        a1, a2 = map(int, re.search(r"a\(1\) = (\d+) and a\(2\) = (\d+)", q).groups())
        p, c, r = map(int, re.search(r"when (\d+) × a\(n − 1\) \+ (\d+) × a\(n − 2\) \+ (\d+) × n", q).groups())
        m, n = int(re.search(r"divided by (\d+)", q)[1]), int(re.search(r"What is a\((\d+)\)", q)[1])
        mul = lambda A, B: [[sum(x * y for x, y in zip(row, col)) % m for col in zip(*B)] for row in A]  # noqa: E731
        step = [[p, c, r, 0], [1, 0, 0, 0], [0, 0, 1, 1], [0, 0, 0, 1]]
        out, e = [[int(i == j) for j in range(4)] for i in range(4)], n - 2
        while e:
            if e & 1:
                out = mul(out, step)
            step, e = mul(step, step), e >> 1
        return sum(x * y for x, y in zip(out[0], (a2, a1, 3, 1))) % m
    if family == "digit_sum_count":             # digit DP instead of brute force
        _, n, s = ints(q)
        digits = str(n)

        @lru_cache(None)
        def count(i, rem, tight):
            if i == len(digits):
                return rem == 0
            top = int(digits[i]) if tight else 9
            return sum(count(i + 1, rem - d, tight and d == top) for d in range(min(top, rem) + 1))
        return count(0, s, True)
    if family == "coin_ways":                   # choose how many of the largest coin, recursively
        *coins, amount = ints(q)

        @lru_cache(None)
        def ways(i, left):
            if i == 0:
                return left % coins[0] == 0
            return sum(ways(i - 1, left - j * coins[i]) for j in range(left // coins[i] + 1))
        return ways(len(coins) - 1, amount)
    if family == "running_total":
        x = int(re.match(r"Start with (\d+)", q)[1])
        for step in re.search(r"in order: (.*)\. What", q)[1].split(", then "):
            verb, k = step.split()[0], int(step.split()[-1])
            if verb == "divide":
                assert x % k == 0
            x = {"add": x + k, "subtract": x - k, "multiply": x * k, "divide": x // k}[verb]
        return x
    if family == "base_digit_sum":              # leading digit first instead of last digit first
        n, b = ints(q)
        power, s = 1, 0
        while power * b <= n:
            power *= b
        while power:
            s, n, power = s + n // power, n % power, power // b
        return s
    if family == "power_mod":                   # decimal digits of the exponent, left to right
        a, k, m = ints(q)
        r = 1
        for d in str(k):
            t = 1
            for _ in range(10):
                t = t * r % m
            for _ in range(int(d)):
                t = t * a % m
            r = t
        return r
    if family == "grid_paths":                  # binomials, counting paths by first blocked point hit
        pts = [tuple(map(int, p)) for p in re.findall(r"\((\d+), (\d+)\)", q)]
        target, blocked = pts[1], sorted(pts[2:])

        def free(a, b):
            dx, dy = b[0] - a[0], b[1] - a[1]
            return math.comb(dx + dy, dx) if dx >= 0 and dy >= 0 else 0
        first = {}
        for b in [*blocked, target]:
            first[b] = free((0, 0), b) - sum(v * free(c, b) for c, v in first.items())
        return first[target]
    raise ValueError(family)


class LongDatasetTest(unittest.TestCase):
    def test_calibration_keys_solved_a_second_way(self):
        items = ld.calibration()
        self.assertEqual(len(items), 240)
        for it in items:
            with self.subTest(it["id"], family=it["family"]):
                self.assertEqual(solve(it["family"], it["question"]), it["answer"])

    def test_ids_and_questions_are_unique_and_keys_small(self):
        items = ld.calibration()
        self.assertEqual(len({i["id"] for i in items}), 240)
        self.assertEqual(len({i["question"] for i in items}), 240)
        self.assertTrue(all(1 <= i["answer"] <= ld.MAX_ANSWER for i in items))

    def test_generation_is_repeatable_and_avoids_given_questions(self):
        cells = [("josephus", 1), ("power_mod", 2)]
        first = ld.generate(cells, 5, 7, "x")
        self.assertEqual(first, ld.generate(cells, 5, 7, "x"))
        again = ld.generate(cells, 5, 7, "x", avoid=frozenset(i["question"] for i in first))
        self.assertFalse({i["question"] for i in first} & {i["question"] for i in again})


if __name__ == "__main__":
    unittest.main()
