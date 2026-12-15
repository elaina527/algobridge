"""Small, synthetic fixtures. Never ship a real project's oracle to a solver."""
import random


def encode(tasks):
    return f"{len(tasks)}\n" + "".join(f"{s} {e}\n" for s, e in tasks)


def oracle(data):
    lines = data.splitlines()
    n = int(lines[0])
    if not 0 <= n <= 50 or n != len(lines) - 1:
        raise ValueError("expected up to 50 tasks")
    tasks = [tuple(map(int, row.split())) for row in lines[1:]]
    if any(not 0 <= s < e <= 10**9 for s, e in tasks):
        raise ValueError("invalid task")
    # Between consecutive starts the number of occupied desks cannot increase.
    return max((sum(s <= t < e for s, e in tasks) for t, _ in tasks), default=0)


def random_case(seed):
    rng = random.Random(seed)
    tasks = []
    for _ in range(rng.randint(4, 25)):
        start = rng.randrange(20)
        tasks.append((start, start + rng.randint(1, 10)))
    return encode(tasks)


def edge_cases():
    yield encode([]), 0
    yield encode([(2, 4), (0, 2)]), 1
    yield encode([(0, 10**9), (10**9 - 1, 10**9)]), 2


def holdout_cases():
    yield encode([(i, 100 - i) for i in range(40)]), 40
    yield encode([(i, i + 1) for i in reversed(range(45))]), 1
    yield encode([(0, 50)] * 20 + [(50, 99)] * 20), 20


def stress_case():
    # Permutation of consecutive starts. Every interior time has exactly 1,024 tasks.
    tasks = [((i * 7919) % 200000) for i in range(200000)]
    return encode([(s, s + 1024) for s in tasks]), 1024


def mixed_case():
    # Touching groups of 100 tasks. Each group releases all desks at the next start.
    return encode([(t, t + 1) for t in reversed(range(1000)) for _ in range(100)]), 100
