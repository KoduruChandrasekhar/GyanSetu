"""Builds a sample class so a visitor can see a full dashboard straight away.

Students are fictional and their answers are simulated from a skill profile, but each
viva is generated and marked by the real engine. This is the only place the server
executes Python, and it only ever runs the programs written in this file.
"""

import json
import random
import time

import store
import pakka_engine as engine

TITLE = "Lab 4: Binary search"
DESCRIPTION = ("Write binary_search(arr, target). arr is sorted in ascending order. "
               "Return the index of target, or -1 if it is not present.")
CHECKS = """binary_search([1, 3, 5, 7, 9, 11], 7) == 3
binary_search([2, 4, 6, 8], 5) == -1
binary_search([10, 20, 30], 10) == 0
binary_search([4], 4) == 0
binary_search([], 3) == -1"""

LOOP = '''def binary_search(arr, target):
    low = 0
    high = len(arr) - 1
    while low <= high:
        mid = (low + high) // 2
        if arr[mid] == target:
            return mid
        elif arr[mid] < target:
            low = mid + 1
        else:
            high = mid - 1
    return -1
'''
HALF_OPEN = '''def binary_search(arr, target):
    left, right = 0, len(arr)
    while left < right:
        middle = (left + right) // 2
        if arr[middle] < target:
            left = middle + 1
        else:
            right = middle
    if left < len(arr) and arr[left] == target:
        return left
    return -1
'''
RECURSIVE = '''def search(arr, target, low, high):
    if low > high:
        return -1
    mid = (low + high) // 2
    if arr[mid] == target:
        return mid
    if arr[mid] < target:
        return search(arr, target, mid + 1, high)
    return search(arr, target, low, mid - 1)

def binary_search(arr, target):
    return search(arr, target, 0, len(arr) - 1)
'''
BUGGY = '''def binary_search(arr, target):
    low = 0
    high = len(arr) - 1
    while low < high:
        mid = (low + high) // 2
        if arr[mid] == target:
            return mid
        elif arr[mid] < target:
            low = mid + 1
        else:
            high = mid - 1
    return -1
'''

# name, program, chance of a right answer per skill (default, then overrides), explanation
STUDENTS = [
    ("Aarav Nair", LOOP, 0.97, {}, "Without that line the search range never becomes smaller, so the same middle is checked again and again."),
    ("Diya Kulkarni", RECURSIVE, 0.95, {}, "This is what shrinks the problem. If it is gone the function cannot reach the answer in that half."),
    ("Farhan Ali", LOOP, 0.15, {"predict": 0.9}, "It is needed for binary search to work properly."),
    ("Harini Reddy", HALF_OPEN, 0.9, {"trace": 0.5}, "It moves the boundary past the middle, because the middle was already checked and is too small."),
    ("Ishaan Gupta", LOOP, 0.1, {}, "This line is part of the algorithm."),
    ("Kavya Menon", BUGGY, 0.85, {}, "It returns the position when the middle value is the target."),
    ("Lakshmi Prasad", LOOP, 0.6, {"trace": 0.2, "debug": 0.3}, "It changes low, otherwise loop will be infinite maybe."),
    ("Manish Yadav", LOOP, 0.2, {"predict": 0.8}, "Sir it is for the condition."),
    ("Neha Joshi", HALF_OPEN, 0.55, {"trace": 0.2, "modify": 0.3}, "To go to the right side of the list."),
    ("Rohan Das", LOOP, 0.9, {"debug": 0.4}, "When the target is bigger we must ignore the left half including mid."),
    ("Sana Sheikh", RECURSIVE, 0.2, {"predict": 1.0}, "It calls the function again."),
    ("Vikram Singh", BUGGY, 0.25, {}, "I don't know exactly."),
]

_cache = None


def _wrong(question, rng):
    if question["answer"] == "line":
        lines = [i for i, row in enumerate(question["rows"], 1) if row.strip() and i != question["truth"]["line"]]
        return str(rng.choice(lines))
    if question["answer"] == "call":
        return ""
    try:
        value = int(question["truth"].get("text", ""))
    except ValueError:
        return "0"
    return str(value + rng.choice([-1, 1]))


def _build():
    """Simulate the class once per server start."""
    rows = []
    for number, (name, source, base, overrides, words) in enumerate(STUDENTS, 1):
        rng = random.Random(name)
        seed = "sample-%d" % number
        _, questions = engine.build(source, CHECKS, seed)
        answers = {}
        for q in questions:
            if q["answer"] == "speech":
                continue
            right = rng.random() < overrides.get(q["skill"], base)
            text = str(q["truth"].get("text", q["truth"].get("line", "!error"))) if right else _wrong(q, rng)
            slow = 1.0 if base > 0.5 else 1.6
            answers[q["id"]] = {"text": text, "seconds": round(rng.uniform(14, 48) * slow),
                                "away": 0 if base > 0.3 else rng.choice([0, 1, 3])}
        result = engine.report(source, CHECKS, seed, {k: v["text"] for k, v in answers.items()})
        rows.append({"name": name, "roll": "24CS%03d" % (number * 3), "source": source, "seed": seed,
                     "answers": json.dumps(answers), "claimed": result["score"],
                     "explanation": json.dumps([{"text": words, "lang": "en", "review": None}])})
    return rows


def create(con):
    global _cache
    if _cache is None:
        _cache = _build()
    code, key = store.add_assignment(con, TITLE, DESCRIPTION, CHECKS, 90, 0, sample=True)
    now = time.time()
    for i, row in enumerate(_cache):
        store.add_attempt(con, code, finished=now - 3600 + i * 60, **row)
    return code, key
