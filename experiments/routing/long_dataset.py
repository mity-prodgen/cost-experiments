"""Long-calculation questions for the routing experiment, at three difficulty levels.

    python experiments/routing/long_dataset.py            # write data/long_calibration.jsonl
    python experiments/routing/long_dataset.py --show 10  # print 10 random questions with keys

Added because Haiku 5.5 got 1,363 of the 1,400 experiments/thinking items right and only about
five of its misses were real mistakes, too few to measure a router. These questions are meant to
be hard for Haiku. The calibration set (240 items, seed 101) finds the level where it gets about
half right; the set used in the experiment is then generated fresh with another seed, so no
question is in it because Haiku failed that question.

    power_digit_sum   sum of the digits of a^k
    josephus          survivor of a counting-out circle
    collatz_steps     steps for n to reach 1 under the 3n+1 rule
    recurrence_mod    term of a recurrence, reduced mod m at every step
    digit_sum_count   integers up to N whose digits sum to S
    coin_ways         ways to make an amount from given coin values
    running_total     a number put through a long list of arithmetic steps
    base_digit_sum    digit sum of N written in base b
    power_mod         a^k mod m
    grid_paths        lattice paths around several blocked points

Every answer is an integer from 1 to 9,999: the grader in experiments/thinking/tasks.py allows a
relative error of 1e-4, which would accept an off-by-one answer on larger keys.
tests/test_long_dataset.py solves every question a second way from its text.
"""
import argparse
import json
import random
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
CALIBRATION = HERE / "data" / "long_calibration.jsonl"
CALIBRATION_SEED = 101
CALIBRATION_PER_CELL = 8
LEVELS = (1, 2, 3)
MAX_ANSWER = 9_999


# ------------------------------------------------------------ (rng, level) -> (question, answer)
def power_digit_sum(rng, level):
    a = rng.choice([7, 11, 13, 17, 19, 23])
    k = rng.randint(*{1: (22, 32), 2: (45, 60), 3: (80, 110)}[level])
    return (f"What is the sum of the digits of {a} raised to the power {k}, written out in full?",
            sum(map(int, str(a ** k))))


def josephus(rng, level):
    n, k = rng.randint(*{1: (30, 60), 2: (100, 160), 3: (250, 400)}[level]), rng.randint(3, 9)
    people, idx = list(range(1, n + 1)), 0
    while len(people) > 1:
        idx = (idx + k - 1) % len(people)
        people.pop(idx)
    return (f"{n} people stand in a circle, numbered 1 to {n} clockwise. Starting with person 1, "
            f"count clockwise 1, 2, ..., {k}; the person counted {k} leaves the circle, and counting "
            "starts again at 1 with the next person still in the circle. This repeats until one "
            "person is left. What is that person's number?", people[0])


def collatz_steps(rng, level):
    lo, hi = {1: (60, 100), 2: (120, 180), 3: (200, 300)}[level]
    while True:
        n = rng.randint(1_000, 999_999)
        x, steps = n, 0
        while x != 1:
            x = x // 2 if x % 2 == 0 else 3 * x + 1
            steps += 1
        if lo <= steps <= hi:
            break
    return (f"Start with {n}. Repeatedly apply this rule: if the number is even, halve it; if it is "
            "odd, multiply it by 3 and add 1. How many times must you apply the rule to reach 1?", steps)


def recurrence_mod(rng, level):
    n = rng.randint(*{1: (15, 22), 2: (35, 50), 3: (80, 110)}[level])
    m = rng.choice([997, 1_999, 4_999, 7_919, 9_973])
    p, q, r = rng.randint(2, 9), rng.randint(2, 9), rng.randint(2, 9)
    a1, a2 = rng.randint(1, 50), rng.randint(1, 50)
    prev, cur = a1, a2
    for i in range(3, n + 1):
        prev, cur = cur, (p * cur + q * prev + r * i) % m
    return (f"A sequence has a(1) = {a1} and a(2) = {a2}. For every n ≥ 3, a(n) is the remainder when "
            f"{p} × a(n − 1) + {q} × a(n − 2) + {r} × n is divided by {m}. What is a({n})?", cur)


def digit_sum_count(rng, level):
    n = rng.randint(*{1: (10_000, 60_000), 2: (100_000, 400_000), 3: (1_000_000, 5_000_000)}[level])
    s = rng.randint(*{1: (12, 30), 2: (8, 14), 3: (7, 11)}[level])
    return (f"How many integers from 1 to {n:,} inclusive have digits that add up to exactly {s}?",
            sum(1 for i in range(1, n + 1) if sum(map(int, str(i))) == s))


def coin_ways(rng, level):
    coins = sorted(rng.sample(range(2, 30), {1: 4, 2: 5, 3: 6}[level]))
    amount = rng.randint(*{1: (100, 180), 2: (150, 250), 3: (200, 300)}[level])
    ways = [1] + [0] * amount
    for c in coins:
        for v in range(c, amount + 1):
            ways[v] += ways[v - c]
    listing = ", ".join(map(str, coins[:-1])) + f" and {coins[-1]}"
    return (f"Coins come in values of {listing} cents, with unlimited coins of each value. In how many "
            f"different ways can you make exactly {amount} cents? The order of the coins does not "
            "matter.", ways[amount] if ways[amount] >= 20 else 0)


def running_total(rng, level):
    x = start = rng.randint(11, 99)
    words = []
    for _ in range(rng.randint(*{1: (30, 40), 2: (60, 80), 3: (120, 150)}[level])):
        divisors = [d for d in range(2, 10) if x % d == 0]
        op = rng.choice(["add", "sub", "mul", "div"])
        if op == "mul" and x < 1_000:
            k = rng.randint(2, 9); x *= k; words.append(f"multiply by {k}")
        elif op == "div" and divisors and x > 500:
            k = rng.choice(divisors); x //= k; words.append(f"divide by {k}")
        elif op == "sub" and x > 400:
            k = rng.randint(11, 389); x -= k; words.append(f"subtract {k}")
        else:
            k = rng.randint(11, 389); x += k; words.append(f"add {k}")
    return (f"Start with {start}. Then, in order: " + ", then ".join(words) +
            ". What number do you end with?", x)


def base_digit_sum(rng, level):
    digits = {1: 9, 2: 14, 3: 20}[level]
    n, b = rng.randint(10 ** (digits - 1), 10 ** digits - 1), rng.choice([3, 4, 5, 6, 7, 8, 9])
    x, s = n, 0
    while x:
        x, d = divmod(x, b)
        s += d
    return (f"Write {n:,} in base {b}. What is the sum of its digits (each digit taken as an ordinary "
            "number)?", s)


def power_mod(rng, level):
    a, m = rng.randint(12, 99), rng.choice([997, 1_999, 4_999, 7_919, 9_973])
    k = rng.randint(*{1: (100, 999), 2: (100_000, 999_999), 3: (10 ** 9, 10 ** 10)}[level])
    # Fermat's little theorem would shrink k below the (prime) modulus, so levels 2 and 3 use a
    # composite modulus whose shortcut is harder to see.
    if level > 1:
        m = rng.choice([7_387, 8_051, 8_633, 9_017, 9_797, 9_991])
    return f"What is the remainder when {a}^{k} is divided by {m}?", pow(a, k, m)


def grid_paths(rng, level):
    w, h = rng.randint(7, 10), rng.randint(7, 10)
    inside = [(x, y) for x in range(w + 1) for y in range(h + 1) if (x, y) not in ((0, 0), (w, h))]
    blocked = sorted(rng.sample(inside, {1: 3, 2: 6, 3: 10}[level]))

    @lru_cache(None)
    def ways(x, y):
        if x < 0 or y < 0 or (x, y) in blocked:
            return 0
        return 1 if x == y == 0 else ways(x - 1, y) + ways(x, y - 1)

    points = ", ".join(f"({x}, {y})" for x, y in blocked)
    return (f"On a grid you walk from (0, 0) to ({w}, {h}), each move going one unit right (x + 1) or "
            f"one unit up (y + 1). These points are blocked and cannot be visited: {points}. How many "
            "different routes are there?", ways(w, h) if ways(w, h) >= 50 else 0)


FAMILIES = {f.__name__: f for f in (
    power_digit_sum, josephus, collatz_steps, recurrence_mod, digit_sum_count, coin_ways,
    running_total, base_digit_sum, power_mod, grid_paths)}


# --------------------------------------------------------------------------- sets
def generate(cells: list[tuple[str, int]], per_cell: int, seed: int, prefix: str,
             avoid: frozenset[str] = frozenset()) -> list[dict]:
    """per_cell unique questions for each (family, level); `avoid` holds questions not to repeat."""
    out, seen = [], set(avoid)
    for family, level in cells:
        rng = random.Random(f"{seed}/{family}/{level}")     # cells don't affect one another
        made = 0
        while made < per_cell:
            question, answer = FAMILIES[family](rng, level)
            if question in seen or not 1 <= answer <= MAX_ANSWER:
                continue
            seen.add(question)
            made += 1
            out.append({"id": f"{prefix}-{len(out) + 1:03d}", "family": family, "level": level,
                        "question": question, "answer": answer})
    return out


def calibration() -> list[dict]:
    """The calibration set, read from disk once written so later code changes can't alter it."""
    if not CALIBRATION.exists():
        items = generate([(f, lv) for f in FAMILIES for lv in LEVELS], CALIBRATION_PER_CELL,
                         CALIBRATION_SEED, "cal")
        CALIBRATION.parent.mkdir(parents=True, exist_ok=True)
        CALIBRATION.write_text("".join(json.dumps(i) + "\n" for i in items))
    return [json.loads(line) for line in CALIBRATION.read_text().splitlines()]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--show", type=int, default=0, help="print N random questions (seeded)")
    args = ap.parse_args()
    items = calibration()
    print(f"{len(items)} questions in {CALIBRATION}")
    for it in random.Random(1).sample(items, args.show):
        print(f"\n[{it['id']}] {it['family']} level {it['level']}\n  Q: {it['question']}\n  key: {it['answer']}")
