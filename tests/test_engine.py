import ast
import functools
import json
import re

import pytest

import pakka_engine as engine
from programs import PROGRAMS

SEEDS = range(8)
ALL = [(name, seed) for name in PROGRAMS for seed in SEEDS]


@functools.lru_cache(maxsize=None)
def built(name, seed):
    """Several tests inspect the same viva, so build it once."""
    return engine.build(*PROGRAMS[name], seed)[1]


def native(source, call):
    """Run a call with plain Python, sharing no code with the engine."""
    env, printed = {}, []
    env["print"] = lambda *a: printed.append(" ".join(map(str, a)))
    exec(source, env)
    tree = ast.parse(call, mode="eval").body
    args = [ast.literal_eval(a) for a in tree.args]
    value = env[tree.func.id](*args)
    if value is not None:
        return value
    return "\n".join(printed) if printed else args[0]


@pytest.mark.parametrize("name,seed", ALL)
def test_answers_match_an_independent_run(name, seed):
    source, checks = PROGRAMS[name]
    questions = built(name, seed)
    assert len(questions) >= engine.MIN_QUESTIONS
    for q in questions:
        code = "\n".join(q["rows"]) + "\n"
        if q["kind"] == "predict":
            assert engine.show(native(source, q["params"]["call"])) == q["truth"]["text"]
        elif q["kind"] == "modify":
            rows = source.split("\n")
            line = q["params"]["line"] - 1
            assert rows[line].strip() == q["params"]["old"]
            rows[line] = rows[line].replace(q["params"]["old"], q["params"]["new"])
            if "text" in q["truth"]:
                assert engine.show(native("\n".join(rows), q["params"]["call"])) == q["truth"]["text"]
            else:
                with pytest.raises(Exception) as caught:
                    native("\n".join(rows), q["params"]["call"])
                assert caught.type.__name__ == q["truth"]["error"]
        elif q["kind"] == "debug":
            changed = [i for i, (a, b) in enumerate(zip(source.split("\n"), q["rows"]), 1) if a != b]
            assert changed == [q["truth"]["line"]]
            expected = native(source, q["params"]["call"])
            assert q["params"]["good"] in (expected, engine.show(expected))
            assert q["params"]["good"] != q["params"]["bad"]
            assert code != source


def instrumented_count(source, line, call):
    """Count executions of a line by inserting a counter, not by tracing."""
    rows = source.split("\n")
    indent = re.match(r"\s*", rows[line - 1]).group()
    rows.insert(line - 1, indent + "HITS.append(1)")
    env = {"HITS": [], "print": lambda *a: None}
    exec("\n".join(rows), env)
    eval(call, env)
    return len(env["HITS"])


@pytest.mark.parametrize("name,seed", ALL)
def test_line_counts_match_inserted_counters(name, seed):
    source, checks = PROGRAMS[name]
    questions = built(name, seed)
    for q in questions:
        if q["prompt"] == "count_line":
            assert str(instrumented_count(source, q["params"]["line"], q["params"]["call"])) == q["truth"]["text"]


@pytest.mark.parametrize("name,seed", ALL)
def test_trace_values_match_inserted_probe(name, seed):
    source, checks = PROGRAMS[name]
    questions = built(name, seed)
    for q in questions:
        if q["kind"] != "trace":
            continue
        rows, p = source.split("\n"), q["params"]
        indent = re.match(r"\s*", rows[p["line"] - 1]).group()
        rows.insert(p["line"], "%sSEEN.append(SHOW(%s))" % (indent, p["var"]))
        env = {"SEEN": [], "SHOW": engine.show, "print": lambda *a: None}
        exec("\n".join(rows), env)
        eval(p["call"], env)
        assert env["SEEN"][p["nth"] - 1] == q["truth"]["text"]


def right_answer(q):
    t = q["truth"]
    if q["answer"] == "line":
        return str(t["line"])
    return t.get("text") or "!error"


@pytest.mark.parametrize("name,seed", ALL)
def test_perfect_and_empty_attempts(name, seed):
    source, checks = PROGRAMS[name]
    questions = built(name, seed)
    answers = {q["id"]: right_answer(q) for q in questions if q["answer"] != "speech"}
    assert engine.report(source, checks, seed, answers)["score"] == 100
    assert engine.report(source, checks, seed, {})["score"] == 0


def test_same_seed_same_viva_and_new_seed_new_viva():
    source, checks = PROGRAMS["binary_search"]
    a, b = engine.start(source, checks, "s1"), engine.start(source, checks, "s1")
    assert a == b
    assert a != engine.start(source, checks, "s2")


@pytest.mark.parametrize("name", PROGRAMS)
def test_public_questions_do_not_contain_truth(name):
    source, checks = PROGRAMS[name]
    for q in engine.start(source, checks, 1):
        assert set(q) == set(engine.PUBLIC)


def test_every_skill_appears_for_a_typical_program():
    source, checks = PROGRAMS["binary_search"]
    kinds = [q["kind"] for q in engine.start(source, checks, 3)]
    assert kinds == ["debug", "predict", "trace", "modify", "count", "reach", "explain"]


def test_reach_accepts_any_input_that_really_works():
    source, checks = PROGRAMS["prime"]
    program = engine.Program(source, "is_prime")
    q = {"answer": "call", "truth": {"line": 3, "want": True}}
    for good in ("1", "is_prime(0)", "is_prime( -7 )"):
        assert engine.mark(program, q, good)
    for bad in ("7", "", "banana(", "is_prime(__import__('os'))", None):
        assert not engine.mark(program, q, bad)


@pytest.mark.parametrize("typed,truth,ok", [
    ("7", "7", True), ("7.0", "7", True), ("true", "True", True), ("1", "True", False), ("0", "False", False),
    ("[1,2, 3]", "[1, 2, 3]", True), ("(1,2,3)", "[1, 2, 3]", False), ("hello", "'hello'", True),
    ("'hello'", "'hello'", True), ("12", "'12'", True), ("none", "None", True), ("3.33", "3.3333333333333335", True),
    ("{'b':1,'a':2}", "{'a': 2, 'b': 1}", True), ("!error", "7", False), ("[1, 2", "[1, 2]", False),
])
def test_answer_reading(typed, truth, ok):
    assert engine.mark(None, {"answer": "value", "truth": {"text": truth}}, typed) is ok


@pytest.mark.parametrize("source,code", [
    ("def f(x)\n  return x", "syntax"),
    ("x = 1", "no_function"),
    ("import os\ndef f(x):\n    return x", "blocked_import"),
    ("from js import fetch\ndef f(x):\n    return x", "blocked_import"),
    ("def f(x):\n    return eval('x')", "blocked_name"),
    ("def f(x):\n    return x.__class__.__bases__", "blocked_name"),
    ("import random\ndef f(x):\n    return random._os.sys", "blocked_name"),
    ("def f(x):\n    return int(input())", "uses_input"),
    ("def g(x):\n    return x", "missing_entry"),
    ("def f(x):\n    return x", "too_simple"),
    ("def f(x):\n    while True:\n        x += 1", "no_output"),
])
def test_friendly_errors(source, code):
    result = json.loads(engine.call("start", json.dumps({"source": source, "checks": "f(3)", "seed": 1})))
    assert result["ok"] is False and result["error"] == code


def test_infinite_loop_and_deep_recursion_are_contained():
    loop = engine.Program("def f(x):\n    while True:\n        x += 1\n", "f")
    assert loop.run(["1"]).status == "limit"
    deep = engine.Program("def f(x):\n    return f(x + 1)\n", "f")
    assert deep.run(["1"]).error == "RecursionError"


def test_checks_report_pass_and_fail():
    source, _ = PROGRAMS["factorial"]
    rows = engine.run_checks(source, "fact(3) == 6\nfact(4) == 25\nfact(2)")
    assert [r["pass"] for r in rows] == [True, False, None]


def test_inferring_calls():
    source, _ = PROGRAMS["factorial"]
    assert engine.infer_checks(source + "\nprint(fact(6))\n") == "fact(6)"
    for name in PROGRAMS:
        assert engine.infer_checks(PROGRAMS[name][0]), name


def test_in_place_functions_show_the_list_not_none():
    source, checks = PROGRAMS["bubble_sort_in_place"]
    for seed in SEEDS:
        for q in engine.build(source, checks, seed)[1]:
            assert q["params"].get("bad") != "None" and q["truth"].get("without") != "None"
    assert engine.run_checks(source, "bubble_sort([2, 1]) == [1, 2]\nbubble_sort([1, 2]) == [1, 2]") == [
        {"call": "bubble_sort([2, 1])", "expected": "[1, 2]", "got": "[1, 2]", "pass": True},
        {"call": "bubble_sort([1, 2])", "expected": "[1, 2]", "got": "[1, 2]", "pass": True}]


def test_facts_match_the_open_question():
    source, checks = PROGRAMS["binary_search"]
    opened = engine.build(source, checks, "f")[1][-1]
    facts = engine.facts(source, checks, "f")
    assert facts["line"] == opened["params"]["line"] and facts["normal"] != facts["without"]


@pytest.mark.parametrize("name", PROGRAMS)
def test_changes_never_give_themselves_away(name):
    source, checks = PROGRAMS[name]
    program = engine.Program(source, engine.parse_checks(checks)["entry"])
    for line, changed in engine.mutants(program):
        new = changed.split("\n")[line - 1]
        assert not re.search(r"[-+*/%] ?0\b", new) or re.search(r"[-+*/%] ?0\b", source.split("\n")[line - 1]), new
        assert not re.fullmatch(r"return -?(\d+|True|False)", new.strip()), new


SHORT = {
    "sorted_set": ("def second(nums):\n    s = sorted(set(nums))\n    if len(s) < 2:\n        return None\n    return s[-2]\n",
                   "second([3, 9, 4, 7]) == 7\nsecond([5, 5, 2]) == 2\nsecond([1]) == None"),
    "one_line": ("def pal(s):\n    return s == s[::-1]\n", "pal('aba') == True\npal('ab') == False"),
    "comprehension": ("def evens(n):\n    return [x for x in n if x % 2 == 0]\n", "evens([1, 2, 3, 4]) == [2, 4]"),
    "even": ("def is_even(n):\n    if n % 2 == 0:\n        return True\n    return False\n", "is_even(4) == True\nis_even(3) == False"),
}


@pytest.mark.parametrize("name", SHORT)
def test_short_code_is_accepted_for_every_seed(name):
    """A student whose dry run passed must never be refused once the attempt has started."""
    for seed in ["dry-run", *map(str, range(25))]:
        kinds = [q["kind"] for q in engine.build(*SHORT[name], seed)[1]]
        assert kinds[-1] == "explain" and len(kinds) == 7
        assert kinds.count("modify") <= 3 and len(set(kinds)) >= 3


def test_code_that_only_allows_guessing_the_output_is_too_simple():
    for seed in ("dry-run", "1", "2"):
        with pytest.raises(engine.VivaError) as caught:
            engine.build("def biggest(a):\n    return max(a)\n", "biggest([1, 5, 2]) == 5", seed)
        assert caught.value.code == "too_simple"
