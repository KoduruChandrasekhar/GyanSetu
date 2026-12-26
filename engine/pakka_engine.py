"""PakkaCode question engine.

Turns a student's own Python function into a short viva. Every scored question has
an answer that was obtained by *executing* the code (or a deliberately broken copy of
it), so there is nothing for a language model to hallucinate.

The same file runs in two places:
  * in the browser, inside a Web Worker, through Pyodide (real use)
  * in normal CPython (unit tests, demo-data script)

Standard library only. Given the same (source, checks, seed) it always produces the
same viva, which is what lets a teacher's browser independently re-mark an attempt.
"""

import ast
import builtins
import itertools
import json
import math
import random
import re
import sys

ENGINE_VERSION = "1.0"

FILE = "<student>"
STEP_LIMIT = 4000          # line events allowed in a single run
TRACE_LIMIT = 160          # steps kept for the replay
TARGET_QUESTIONS = 6
MIN_QUESTIONS = 3
MAX_MODIFY = 3
FALLBACK_SEED = "dry-run"       # the browser tests code with this seed before an attempt is used up
MAX_SOURCE_CHARS = 8000

SAFE_MODULES = {
    "math", "random", "string", "collections", "itertools", "functools", "re",
    "heapq", "bisect", "statistics", "typing", "operator", "fractions", "decimal",
    "dataclasses", "enum", "copy",
}
BLOCKED_NAMES = {
    "eval", "exec", "compile", "open", "__import__", "globals", "locals", "vars",
    "breakpoint", "help", "exit", "quit", "getattr", "setattr", "delattr", "memoryview",
    "__builtins__", "__loader__", "__spec__",
}
BLOCKED_ATTRS = {"sys", "os", "modules", "builtins", "gi_frame", "cr_frame", "f_globals", "tb_frame"}
ALLOWED_DUNDER = {"__init__", "__name__"}


class VivaError(Exception):
    """A problem the student or teacher can fix. `code` is a stable key for the UI."""

    def __init__(self, code, **params):
        super().__init__(code)
        self.code = code
        self.params = params


class _StepLimit(BaseException):
    pass


# --------------------------------------------------------------------------- values

def plain(value, depth=0):
    """Return a copy made only of literal types, or raise ValueError."""
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        return int(value)
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            raise ValueError("not a literal")
        return float(value)
    if depth > 5:
        raise ValueError("too deep")
    if type(value).__name__ == "deque" or isinstance(value, list):
        return [plain(v, depth + 1) for v in value]
    if isinstance(value, tuple):
        return tuple(plain(v, depth + 1) for v in value)
    if isinstance(value, (set, frozenset)):
        return {plain(v, depth + 1) for v in value}
    if isinstance(value, dict):
        return {plain(k, depth + 1): plain(v, depth + 1) for k, v in value.items()}
    raise ValueError("not a literal")


def show(value):
    """repr() with a stable order for sets, so output never depends on hashing."""
    if isinstance(value, set):
        return "{" + ", ".join(sorted(show(v) for v in value)) + "}" if value else "set()"
    if isinstance(value, list):
        return "[" + ", ".join(show(v) for v in value) + "]"
    if isinstance(value, tuple):
        inner = ", ".join(show(v) for v in value)
        return "(" + inner + (",)" if len(value) == 1 else ")")
    if isinstance(value, dict):
        return "{" + ", ".join(show(k) + ": " + show(v) for k, v in value.items()) + "}"
    return repr(value)


def same(answer, truth):
    if isinstance(truth, bool) or isinstance(answer, bool):
        return isinstance(truth, bool) and isinstance(answer, bool) and answer == truth
    if isinstance(truth, (int, float)) and isinstance(answer, (int, float)):
        if isinstance(truth, float):
            return math.isclose(answer, truth, rel_tol=1e-3, abs_tol=1e-9) or round(truth, 2) == answer
        return answer == truth
    if isinstance(truth, (list, tuple)):
        return type(answer) is type(truth) and len(answer) == len(truth) and all(map(same, answer, truth))
    if isinstance(truth, dict):
        return isinstance(answer, dict) and answer.keys() == truth.keys() and all(same(answer[k], truth[k]) for k in truth)
    return type(answer) is type(truth) and answer == truth


def parse_answer(text, truth):
    """Read what a student typed. Quotes around strings are optional."""
    text = str(text).strip()
    try:
        value = ast.literal_eval(text)
    except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
        lowered = {"true": True, "false": False, "none": None, "null": None}
        value = lowered.get(text.lower(), text)
    if isinstance(truth, str) and not isinstance(value, str):
        return text
    return value


# ------------------------------------------------------------------------- running

class Run:
    __slots__ = ("status", "kind", "value", "error", "lines", "calls", "steps", "total")

    def __init__(self):
        self.status = "ok"      # ok | error | limit
        self.kind = "returns"   # returns | prints | changes
        self.value = None
        self.error = None
        self.lines = {}
        self.calls = {}
        self.steps = []
        self.total = 0

    @property
    def outcome(self):
        """Comparable description of what an outsider would observe."""
        if self.status == "ok":
            return ("ok", show(self.value))
        return (self.status, self.error or "")

    @property
    def text(self):
        if self.status == "ok":
            return self.value if self.kind == "prints" else show(self.value)
        return self.error if self.status == "error" else "does not finish"


def _guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
    if level or name.split(".")[0] not in SAFE_MODULES:
        raise ImportError(name)
    return __import__(name, globals, locals, fromlist, level)


def _safe_builtins(printer):
    env = {k: getattr(builtins, k) for k in dir(builtins) if k not in BLOCKED_NAMES}
    env["__import__"] = _guarded_import
    env["__build_class__"] = builtins.__build_class__
    env["__name__"] = "student"
    env["print"] = printer
    env.pop("input", None)
    return env


class Program:
    """A parsed student program with one entry function."""

    def __init__(self, source, entry=None):
        self.source = source.replace("\r\n", "\n").replace("\t", "    ").rstrip() + "\n"
        if len(self.source) > MAX_SOURCE_CHARS:
            raise VivaError("too_long", limit=MAX_SOURCE_CHARS)
        try:
            self.tree = ast.parse(self.source, FILE)
        except (SyntaxError, ValueError) as exc:
            raise VivaError("syntax", line=getattr(exc, "lineno", 0) or 0, detail=getattr(exc, "msg", str(exc)))
        self._check_safety()
        self.rows = self.source.split("\n")[:-1]
        self.functions = {n.name: n for n in self.tree.body if isinstance(n, ast.FunctionDef)}
        if not self.functions:
            raise VivaError("no_function")
        self.entry = entry
        self.in_place = False   # True for functions that answer by changing their argument
        if entry and entry not in self.functions:
            raise VivaError("missing_entry", name=entry)
        self.module = self._definitions_only(self.tree)
        self._code = compile(self.module, FILE, "exec")

    def _check_safety(self):
        for node in ast.walk(self.tree):
            line = getattr(node, "lineno", 0)
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.split(".")[0] not in SAFE_MODULES:
                        raise VivaError("blocked_import", name=alias.name, line=line)
            elif isinstance(node, ast.ImportFrom):
                if node.level or (node.module or "").split(".")[0] not in SAFE_MODULES:
                    raise VivaError("blocked_import", name=node.module or ".", line=line)
                for alias in node.names:
                    if alias.name in BLOCKED_ATTRS or alias.name.startswith("_"):
                        raise VivaError("blocked_name", name=alias.name, line=line)
            elif isinstance(node, ast.Name) and node.id in BLOCKED_NAMES:
                raise VivaError("blocked_name", name=node.id, line=line)
            elif isinstance(node, ast.Attribute):
                if node.attr in BLOCKED_ATTRS or (node.attr.startswith("_") and node.attr.startswith("__")
                                                  and node.attr not in ALLOWED_DUNDER):
                    raise VivaError("blocked_name", name=node.attr, line=line)
        for fn in ast.walk(self.tree):
            if isinstance(fn, ast.FunctionDef):
                for node in ast.walk(fn):
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "input":
                        raise VivaError("uses_input", line=node.lineno)

    @staticmethod
    def _definitions_only(tree):
        """Keep imports, constants, functions and classes. Drop driver code."""
        keep = []
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.ClassDef)):
                keep.append(node)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)) and not any(
                isinstance(n, ast.Call) for n in ast.walk(node)
            ):
                keep.append(node)
        return ast.Module(body=keep, type_ignores=[])

    def variant(self, source=None, module=None):
        """A cheap copy that runs different code but keeps this program's metadata."""
        other = object.__new__(Program)
        other.__dict__.update(self.__dict__)
        if source is not None:
            other.source = source
            other.rows = source.split("\n")[:-1]
            other.tree = ast.parse(source, FILE)
            module = self._definitions_only(other.tree)
        other.module = module
        other._code = compile(module, FILE, "exec")
        return other

    def run(self, args, record=False, limit=STEP_LIMIT):
        """Call the entry function with `args` (list of literal source strings)."""
        result = Run()
        out = []

        def printer(*values, sep=" ", end="\n", file=None, flush=False):
            out.append((" " if sep is None else sep).join(map(str, values)) + ("\n" if end is None else end))

        pending = {}
        depth = [0]

        def snapshot(frame):
            seen = {}
            for name, value in frame.f_locals.items():
                if name.startswith(("_", ".")):
                    continue
                try:
                    text = show(plain(value))
                except (ValueError, RecursionError):
                    continue
                seen[name] = text if len(text) <= 90 else text[:87] + "..."
            return seen

        def settle(frame):
            step = pending.pop(frame, None)
            if step is not None:
                step["vars"] = snapshot(frame)

        def on_line(frame, event, arg):
            if event == "line":
                result.total += 1
                if result.total > limit:
                    raise _StepLimit()
                if record:
                    settle(frame)
                if not frame.f_code.co_name.startswith("<"):
                    line = frame.f_lineno
                    result.lines[line] = result.lines.get(line, 0) + 1
                    if record:
                        step = {"line": line, "fn": frame.f_code.co_name, "depth": depth[0],
                                "nth": result.lines[line], "vars": {}}
                        pending[frame] = step
                        result.steps.append(step)
            elif event == "return":
                if record:
                    settle(frame)
                if not frame.f_code.co_name.startswith("<"):
                    depth[0] -= 1
            return on_line

        def on_call(frame, event, arg):
            if frame.f_code.co_filename != FILE:
                return None
            name = frame.f_code.co_name
            if not name.startswith("<"):
                result.calls[name] = result.calls.get(name, 0) + 1
                depth[0] += 1
            return on_line

        env = {"__builtins__": _safe_builtins(printer), "__name__": "student"}
        old_trace, old_limit = sys.gettrace(), sys.getrecursionlimit()
        try:
            values = [ast.literal_eval(a) for a in args]
            before = show(plain(values))
            random.seed(0)
            exec(self._code, env)
            here, frame = 0, sys._getframe()
            while frame:
                here, frame = here + 1, frame.f_back
            sys.setrecursionlimit(here + 220)
            sys.settrace(on_call)
            try:
                returned = env[self.entry](*values)
            finally:
                sys.settrace(old_trace)
                sys.setrecursionlimit(old_limit)
            if returned is not None:
                if hasattr(returned, "__next__"):
                    returned = list(itertools.islice(returned, 50))
                result.value = plain(returned)
            elif out:
                result.kind, result.value = "prints", "".join(out).rstrip("\n")
            elif self.in_place:
                result.kind = "changes"
                result.value = next(plain(v) for v in values if isinstance(v, (list, dict, set)))
            elif show(plain(values)) != before:
                result.kind = "changes"
                result.value = next(plain(v) for v, a in zip(values, args) if show(plain(v)) != show(plain(ast.literal_eval(a))))
        except _StepLimit:
            result.status = "limit"
        except Exception as exc:                      # the student's bug, reported as data
            result.status, result.error = "error", type(exc).__name__
        finally:
            sys.settrace(old_trace)
            sys.setrecursionlimit(old_limit)
        return result

    def detect_in_place(self, cases):
        """An in-place sort returns None; its answer is the list it was given."""
        self.in_place = any(self.run(c["args"]).kind == "changes" for c in cases)

    def call_text(self, args):
        return "%s(%s)" % (self.entry, ", ".join(args))


# -------------------------------------------------------------------------- checks

def parse_checks(text):
    """Parse lines such as `largest([3, 9, 4]) == 9`. The `== value` part is optional."""
    entry, cases = None, []
    for number, raw in enumerate(str(text).splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            node = ast.parse(line, mode="eval").body
            expected = None
            if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq):
                expected = show(plain(ast.literal_eval(node.comparators[0])))
                node = node.left
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords):
                raise ValueError
            args = [show(plain(ast.literal_eval(a))) for a in node.args]
        except (ValueError, SyntaxError, TypeError):
            raise VivaError("bad_check", line=number, text=line)
        if entry not in (None, node.func.id):
            raise VivaError("mixed_checks", line=number)
        entry = node.func.id
        cases.append({"args": args, "expected": expected})
    if not cases:
        raise VivaError("no_checks")
    return {"entry": entry, "cases": cases}


def run_checks(source, checks):
    spec = parse_checks(checks)
    program = Program(source, spec["entry"])
    program.detect_in_place(spec["cases"])
    rows = []
    for case in spec["cases"]:
        run = program.run(case["args"])
        ok = None
        if case["expected"] is not None:
            ok = run.status == "ok" and same(run.value, ast.literal_eval(case["expected"]))
        rows.append({"call": program.call_text(case["args"]), "expected": case["expected"], "got": run.text, "pass": ok})
    return rows


_NAME_HINTS = [
    (("arr", "lst", "list", "nums", "numbers", "array", "items", "values", "data", "a", "l"), "list"),
    (("s", "str", "string", "text", "word", "sentence", "name"), "str"),
]
_GUESSES = {
    "list": ["[4, 9, 2, 7, 5]", "[1, 3, 5, 8, 12]"],
    "int": ["7", "3"],
    "str": ["'level'", "'banana'"],
}


def infer_checks(source):
    """Suggest example calls for practice mode, from driver code or by trying inputs."""
    program = Program(source)
    dropped = [n for n in program.tree.body if n not in program.module.body]
    found = []
    for top in dropped:
        for node in ast.walk(top):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in program.functions and not node.keywords:
                try:
                    args = [show(plain(ast.literal_eval(a))) for a in node.args]
                except (ValueError, TypeError, SyntaxError):
                    continue
                found.append((node.func.id, args))
    if found:
        entry = found[-1][0]
        lines = []
        for name, args in found:
            line = "%s(%s)" % (name, ", ".join(args))
            if name == entry and line not in lines:
                lines.append(line)
        return "\n".join(lines)
    called = {n.func.id for f in program.functions.values() for n in ast.walk(f)
              if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id != f.name}
    names = [n for n in program.functions if n not in called] or list(program.functions)
    for entry in reversed(names):
        params = [p.arg for p in program.functions[entry].args.args]
        if not params or len(params) > 3:
            continue
        choices = []
        for p in params:
            first = next((kind for hints, kind in _NAME_HINTS if p.lower() in hints), "int")
            order = [first] + [k for k in ("list", "int", "str") if k != first]
            choices.append([g for k in order for g in _GUESSES[k]])
        target = program.variant(module=program.module)
        target.entry = entry
        good = []
        for combo in itertools.islice(itertools.product(*choices), 216):
            run = target.run(list(combo), limit=1500)
            if run.status == "ok" and run.value is not None:
                good.append("%s(%s)" % (entry, ", ".join(combo)))
                if len(good) == 2:
                    break
        if good:
            return "\n".join(good)
    return ""


# -------------------------------------------------------------------------- inputs

def _vary(value, rng):
    if isinstance(value, bool):
        return not value
    if isinstance(value, int):
        return max(0, value + rng.choice([-3, -2, -1, 1, 2, 3])) if value >= 0 else value + rng.choice([-2, -1, 1, 2])
    if isinstance(value, float):
        return round(value + rng.choice([-1.5, -0.5, 0.5, 1.5]), 2)
    if isinstance(value, str):
        chars = list(value)
        if not chars:
            return value
        op = rng.randrange(3)
        if op == 0 and len(chars) > 2:
            chars.pop(rng.randrange(len(chars)))
        elif op == 1:
            chars.insert(rng.randrange(len(chars) + 1), rng.choice(chars))
        else:
            i, j = rng.randrange(len(chars)), rng.randrange(len(chars))
            chars[i], chars[j] = chars[j], chars[i]
        return "".join(chars)
    if isinstance(value, (list, tuple)):
        items = list(value)
        if not items:
            return value
        op = rng.randrange(4)
        if op == 0 and len(items) > 2:
            items.pop(rng.randrange(len(items)))
        elif op == 1 and len(items) < 7:
            items.insert(rng.randrange(len(items) + 1), rng.choice(items))
        elif op == 2:
            i = rng.randrange(len(items))
            items[i] = _vary(items[i], rng)
        else:
            rng.shuffle(items)
        return type(value)(items)
    if isinstance(value, dict) and value:
        key = rng.choice(list(value))
        return {k: (_vary(v, rng) if k == key else v) for k, v in value.items()}
    return value


def _is_sorted(value):
    if not isinstance(value, list) or len(value) < 3:
        return None
    try:
        return all(a <= b for a, b in zip(value, value[1:]))
    except TypeError:
        return False


_EDGES = {int: [0, 1, 2], list: [[]], str: [""]}


def build_pool(program, cases, rng):
    """Sample inputs plus nearby variations that the program handles without crashing."""
    samples = [[ast.literal_eval(a) for a in c["args"]] for c in cases]
    width = len(samples[0])
    keep_sorted = []
    for i in range(width):
        flags = [_is_sorted(s[i]) for s in samples if len(s) == width]
        flags = [f for f in flags if f is not None]
        keep_sorted.append(bool(flags) and all(flags))

    pool, seen = [], set()
    # None is a real answer for a function that returns something else on other inputs.
    first_runs = [program.run([show(plain(v)) for v in s]) for s in samples]
    gives_values = any(r.status == "ok" and r.kind == "returns" and r.value is not None for r in first_runs)

    def add(values, origin):
        args = [show(plain(v)) for v in values]
        key = ", ".join(args)
        if key in seen or len(key) > 60:
            return
        seen.add(key)
        run = program.run(args)
        answerable = run.value is not None or gives_values and run.kind == "returns"
        if run.status == "ok" and answerable and len(show(run.value)) <= 60:
            pool.append({"args": args, "run": run, "origin": origin})

    for s in samples:
        add(s, "sample")
    for _ in range(60):
        if len(pool) >= 16:
            break
        values = list(rng.choice(samples))
        for i in rng.sample(range(width), rng.randint(1, width)) if width else []:
            values[i] = _vary(values[i], rng)
            if keep_sorted[i]:
                values[i] = sorted(values[i])
        add(values, "varied")
    for i in range(width):
        base = samples[0]
        options = list(_EDGES.get(type(base[i]), []))
        if isinstance(base[i], list) and base[i]:
            options.append(base[i][:1])
        if isinstance(base[i], int) and not isinstance(base[i], bool):
            options.append(-base[i] or -1)
            others = [x for v in base if isinstance(v, list) for x in v if isinstance(x, int)]
            options += others[:1] + others[-1:]
        for option in options:
            values = list(base)
            values[i] = option
            add(values, "edge")
    return pool


# ------------------------------------------------------------------------- mutants

_COMPARE = {ast.Lt: ("<", "<="), ast.LtE: ("<=", "<"), ast.Gt: (">", ">="), ast.GtE: (">=", ">"),
            ast.Eq: ("==", "!="), ast.NotEq: ("!=", "==")}
_BINARY = {ast.Add: ("+", "-"), ast.Sub: ("-", "+"), ast.Mult: ("*", "+"), ast.Mod: ("%", "//"), ast.FloorDiv: ("//", "%")}


def mutants(program):
    """Every single-token change we know how to make, as (line, new_source)."""
    raw = program.source.encode("utf-8")
    starts = [0]
    for row in raw.split(b"\n"):
        starts.append(starts[-1] + len(row) + 1)

    def at(line, col):
        return starts[line - 1] + col

    edits = []

    def swap(left, right, old, new):
        """Replace operator `old` found between two operand nodes."""
        a, b = at(left.end_lineno, left.end_col_offset), at(right.lineno, right.col_offset)
        if left.end_lineno != right.lineno:
            return
        gap = raw[a:b].decode("utf-8")
        i = gap.find(old)
        if i >= 0:
            start = a + len(gap[:i].encode("utf-8"))
            edits.append((left.end_lineno, start, start + len(old), new))

    for fn in program.functions.values():
        docstring = ast.get_docstring(fn) is not None and fn.body[0]
        for stmt in fn.body:
            if stmt is docstring:
                continue
            # `return -0` and `x + 0` look wrong at a glance and answer themselves.
            fixed_returns, beside_operator = set(), set()
            for node in ast.walk(stmt):
                if isinstance(node, ast.Return) and node.value is not None and not any(
                        isinstance(n, (ast.Name, ast.Call)) for n in ast.walk(node.value)):
                    fixed_returns.update(id(n) for n in ast.walk(node.value))
                elif isinstance(node, (ast.BinOp, ast.UnaryOp)):
                    beside_operator.update(id(n) for n in ast.iter_child_nodes(node))
            for node in ast.walk(stmt):
                if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _COMPARE:
                    swap(node.left, node.comparators[0], *_COMPARE[type(node.ops[0])])
                elif isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
                    if not isinstance(node.left, (ast.Constant,)) or not isinstance(node.left.value, str):
                        swap(node.left, node.right, *_BINARY[type(node.op)])
                elif isinstance(node, ast.BoolOp):
                    old, new = ("and", "or") if isinstance(node.op, ast.And) else ("or", "and")
                    swap(node.values[0], node.values[1], old, new) if len(node.values) == 2 else None
                elif isinstance(node, ast.AugAssign) and type(node.op) in (ast.Add, ast.Sub, ast.Mult):
                    old, new = {ast.Add: ("+=", "-="), ast.Sub: ("-=", "+="), ast.Mult: ("*=", "+=")}[type(node.op)]
                    swap(node.target, node.value, old, new)
                elif isinstance(node, ast.Constant) and node.lineno == node.end_lineno and id(node) not in fixed_returns:
                    a, b = at(node.lineno, node.col_offset), at(node.end_lineno, node.end_col_offset)
                    if isinstance(node.value, bool):
                        edits.append((node.lineno, a, b, str(not node.value)))
                    elif isinstance(node.value, int) and abs(node.value) <= 1000:
                        edits.append((node.lineno, a, b, str(node.value + 1)))
                        if node.value > 1 or node.value == 1 and id(node) not in beside_operator:
                            edits.append((node.lineno, a, b, str(node.value - 1)))
    result = []
    for line, start, end, new in edits:
        source = (raw[:start] + new.encode() + raw[end:]).decode("utf-8")
        try:
            ast.parse(source)
        except (SyntaxError, ValueError):
            continue
        result.append((line, source))
    return result


def killed_mutants(program, pool, rng, want=14):
    """Mutants that visibly change the result on at least one input in the pool."""
    options = mutants(program)
    rng.shuffle(options)
    good = []
    for line, source in options[:60]:
        try:
            broken = program.variant(source=source)
        except (SyntaxError, ValueError):
            continue
        diffs, hangs = [], False
        for case in pool[:12]:
            run = broken.run(case["args"], limit=1500)
            if run.status == "limit":
                hangs = True
                break
            if run.outcome != case["run"].outcome:
                diffs.append((case, run))
        if hangs or not diffs:
            continue
        good.append({"line": line, "program": broken, "diffs": diffs})
        if len(good) >= want:
            break
    return good


# ------------------------------------------------------------------------ questions

class Maker:
    def __init__(self, program, cases, seed):
        self.p = program
        self.rng = random.Random(str(seed))
        self.pool = build_pool(program, cases, self.rng)
        if not self.pool:
            raise VivaError("no_output", name=program.entry)
        self.samples = {", ".join(c["args"]) for c in cases}
        self.used_inputs = set()
        self.used_lines = set()
        self.used_keys = set()
        self.broken = killed_mutants(program, self.pool, self.rng)
        self.deletable = self._simple_statements()
        # A comprehension runs its own line many times, so counting and tracing it would be unclear.
        self.statements = {line: node for line, node in self.deletable.items() if not any(
            isinstance(n, (ast.comprehension, ast.Lambda, ast.Yield, ast.YieldFrom)) for n in ast.walk(node))}

    # -- analysis helpers

    def _simple_statements(self):
        """line -> statement, for lines holding exactly one simple statement."""
        by_line, crowded = {}, set()
        for fn in self.p.functions.values():
            for node in ast.walk(fn):
                if isinstance(node, ast.stmt):
                    if node.lineno in by_line:
                        crowded.add(node.lineno)
                    by_line[node.lineno] = node
        simple = {}
        for line, node in by_line.items():
            if line in crowded or node.lineno != node.end_lineno:
                continue
            if not isinstance(node, (ast.Assign, ast.AugAssign, ast.Expr, ast.Return, ast.Break, ast.Continue, ast.AnnAssign)):
                continue
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
                continue
            simple[line] = node
        return dict(sorted(simple.items()))

    def _changes(self, node):
        """Name of the variable a simple statement changes, if there is exactly one."""
        def base(target):
            while isinstance(target, (ast.Subscript, ast.Attribute)):
                target = target.value
            return target.id if isinstance(target, ast.Name) else None
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Tuple):
                names = sorted({base(e) or "" for e in target.elts})
                return names[0] or None if len(names) == 1 else self.rng.choice(names) or None
            return base(target)
        if isinstance(node, ast.AugAssign):
            return base(node.target)
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Attribute):
            return base(node.value.func.value)
        return None

    def _inputs(self, low=4, high=70, fresh=True):
        """Pool cases ordered by how good they are to reason about by hand."""
        cases = [c for c in self.pool if c["origin"] != "edge"]
        low = min(low, max((c["run"].total for c in cases), default=0))     # short functions still get questions
        cases = [c for c in cases if low <= c["run"].total <= high]
        if fresh:
            unseen = [c for c in cases if ", ".join(c["args"]) not in self.samples | self.used_inputs]
            cases = unseen or [c for c in cases if ", ".join(c["args"]) not in self.used_inputs] or cases
        self.rng.shuffle(cases)
        return cases

    def _use(self, case, line=None):
        self.used_inputs.add(", ".join(case["args"]))
        if line:
            self.used_lines.add(line)

    def _question(self, kind, skill, prompt, params, answer, truth, **extra):
        key = json.dumps([kind, params], sort_keys=True)
        if key in self.used_keys:
            return None
        self.used_keys.add(key)
        return dict({"kind": kind, "skill": skill, "prompt": prompt, "params": params, "answer": answer,
                     "truth": truth, "rows": self.p.rows, "focus": None}, **extra)

    # -- question types

    def predict(self):
        for case in self._inputs():
            run = case["run"]
            self._use(case)
            return self._question(
                "predict", "predict", "predict_" + run.kind, {"call": self.p.call_text(case["args"])},
                "value", {"text": show(run.value), "display": run.text}, replay=(None, case["args"]))

    def trace(self):
        options = []
        for case in self._inputs(high=60)[:6]:
            run = self.p.run(case["args"], record=True)
            if any(n > 1 for n in run.calls.values()):
                continue
            for step in run.steps:
                node = self.statements.get(step["line"])
                name = node and self._changes(node)
                if not name or step["nth"] < 2 or step["nth"] > 5 or name not in step["vars"]:
                    continue
                if len(step["vars"][name]) > 45 or step["line"] in self.used_lines:
                    continue
                options.append((case, step, name))
        if not options:
            return None
        case, step, name = self.rng.choice(options)
        self._use(case, step["line"])
        return self._question(
            "trace", "trace", "trace_value",
            {"call": self.p.call_text(case["args"]), "line": step["line"], "nth": step["nth"], "var": name},
            "value", {"text": step["vars"][name]}, focus=step["line"], replay=(None, case["args"]))

    def count(self):
        recursive = [n for n in self.p.functions if any(c["run"].calls.get(n, 0) > 1 for c in self.pool)]
        cases = self._inputs(high=90)
        if recursive:
            for case in cases:
                name = self.rng.choice(recursive)
                times = case["run"].calls.get(name, 0)
                if 2 <= times <= 15:
                    self._use(case)
                    return self._question(
                        "count", "trace", "count_calls", {"call": self.p.call_text(case["args"]), "name": name},
                        "value", {"text": str(times)}, focus=self.p.functions[name].lineno, replay=(None, case["args"]))
        options = [(case, line, n) for case in cases[:6] for line, n in sorted(case["run"].lines.items())
                   if line in self.statements and 2 <= n <= 12]
        if not options:
            return None
        case, line, times = self.rng.choice(options)
        self._use(case)
        return self._question(
            "count", "trace", "count_line", {"call": self.p.call_text(case["args"]), "line": line},
            "value", {"text": str(times)}, focus=line, replay=(None, case["args"]))

    def modify(self):
        fresh = [m for m in self.broken if m["line"] not in self.used_lines] or self.broken
        self.rng.shuffle(fresh)
        for crashes_ok in (False, True):
            for mutant in fresh:
                for case, run in mutant["diffs"]:
                    if run.status != "ok" and not crashes_ok:
                        continue
                    if case["origin"] == "edge" or run.total > 80 or ", ".join(case["args"]) in self.used_inputs:
                        continue
                    if run.status == "ok" and (run.value is None or len(show(run.value)) > 60):
                        continue
                    line = mutant["line"]
                    self._use(case, line)
                    truth = {"text": show(run.value), "display": run.text} if run.status == "ok" else {"error": run.error}
                    return self._question(
                        "modify", "modify", "modify_" + (run.kind if run.status == "ok" else case["run"].kind),
                        {"call": self.p.call_text(case["args"]), "line": line,
                         "old": self.p.rows[line - 1].strip(), "new": mutant["program"].rows[line - 1].strip()},
                        "value", truth, focus=line, replay=(mutant["program"], case["args"]),
                        without=case["run"].text)

    def debug(self):
        options = [m for m in self.broken if any(r.status == "ok" for _, r in m["diffs"])] or self.broken
        if not options or len(self.p.rows) < 4:
            return None
        best = sorted(options, key=lambda m: -len(m["diffs"]))[:6]
        mutant = self.rng.choice(best)
        case, run = next(((c, r) for c, r in mutant["diffs"] if r.status == "ok"), mutant["diffs"][0])
        self._use(case, mutant["line"])
        return self._question(
            "debug", "debug", "debug_line",
            {"call": self.p.call_text(case["args"]), "good": case["run"].text, "bad": run.text},
            "line", {"line": mutant["line"], "old": self.p.rows[mutant["line"] - 1].strip(),
                     "new": mutant["program"].rows[mutant["line"] - 1].strip()},
            rows=mutant["program"].rows, replay=(mutant["program"], case["args"]))

    def reach(self):
        starts = set()
        for fn in self.p.functions.values():
            for node in ast.walk(fn):
                for field in ("body", "orelse"):
                    block = getattr(node, field, None)
                    if isinstance(node, (ast.If, ast.For, ast.While)) and isinstance(block, list) and block:
                        starts.add(block[0].lineno)
        options = []
        for line in sorted(starts):
            if line not in self.statements:
                continue
            hit = [c for c in self.pool if c["run"].lines.get(line)]
            miss = [c for c in self.pool if not c["run"].lines.get(line)]
            if hit and miss:
                rare, want = (hit, True) if len(hit) <= len(miss) else (miss, False)
                options.append((len(rare), line, want, rare))
        if not options:
            return None
        options.sort(key=lambda o: (o[0], o[1]))
        _, line, want, witnesses = self.rng.choice(options[:3])
        witness = min(witnesses, key=lambda c: (c["run"].total, len(", ".join(c["args"]))))
        return self._question(
            "reach", "design", "reach_line" if want else "avoid_line", {"line": line, "name": self.p.entry},
            "call", {"line": line, "want": want, "text": self.p.call_text(witness["args"])},
            focus=line, replay=(None, witness["args"]))

    def explain(self):
        """Open question. Grounded in what really happens when one line is deleted."""
        options = []
        for line, node in self.deletable.items():
            class Delete(ast.NodeTransformer):
                def visit(self, item):
                    if isinstance(item, ast.stmt) and item.lineno == line and item.end_lineno == node.end_lineno:
                        return ast.copy_location(ast.Pass(), item)
                    return self.generic_visit(item)
            module = Delete().visit(Program._definitions_only(ast.parse(self.p.source, FILE)))
            without = self.p.variant(module=module)
            for case in self.pool[:8]:
                run = without.run(case["args"], limit=1500)
                if run.outcome != case["run"].outcome:
                    nested = node.col_offset > 4
                    options.append((nested, line, case, run))
                    break
        if not options:
            return None
        preferred = [o for o in options if o[0]] or options
        _, line, case, run = self.rng.choice(preferred)
        return self._question(
            "explain", "explain", "explain_line", {"line": line, "text": self.p.rows[line - 1].strip()},
            "speech", {"call": self.p.call_text(case["args"]), "normal": case["run"].text, "without": run.text},
            focus=line)


def build(source, checks, seed):
    """The viva for this code and seed. If the fallback seed works, every seed works."""
    try:
        return _build(source, checks, seed)
    except VivaError as error:
        if error.code not in ("too_simple", "no_output") or seed == FALLBACK_SEED:
            raise
        return _build(source, checks, FALLBACK_SEED)


def _build(source, checks, seed):
    spec = parse_checks(checks)
    program = Program(source, spec["entry"])
    program.detect_in_place(spec["cases"])
    maker = Maker(program, spec["cases"], seed)
    # "debug" goes first: later questions show the untouched code and would give it away.
    questions = []
    for step in ("debug", "predict", "trace", "modify", "count", "reach"):
        question = getattr(maker, step)()
        if question:
            questions.append(question)
    for step in itertools.islice(itertools.cycle(("modify", "trace", "count", "predict")), 16):
        if len(questions) >= TARGET_QUESTIONS:
            break
        if step == "modify" and sum(q["kind"] == "modify" for q in questions) >= MAX_MODIFY:
            continue
        question = getattr(maker, step)()
        if question:
            questions.append(question)
    if len(questions) < MIN_QUESTIONS or len({q["kind"] for q in questions}) < 2:
        raise VivaError("too_simple")
    opened = maker.explain()
    if opened:
        questions.append(opened)
    for number, question in enumerate(questions, 1):
        question["id"] = "q%d" % number
    return program, questions


# --------------------------------------------------------------------------- marking

def mark(program, question, answer):
    """True / False. `answer` is whatever the student sent, possibly None."""
    if answer is None or str(answer).strip() == "":
        return False
    truth, kind = question["truth"], question["answer"]
    text = str(answer).strip()
    if kind == "line":
        return text == str(truth["line"])
    if kind == "value":
        if "error" in truth:
            return text == "!error"
        if text == "!error":
            return False
        expected = ast.literal_eval(truth["text"])
        if isinstance(expected, str):
            given = parse_answer(text, expected)
            tidy = lambda s: "\n".join(r.rstrip() for r in s.strip().splitlines())
            return tidy(given) == tidy(expected) if isinstance(given, str) else False
        return same(parse_answer(text, expected), expected)
    if kind == "call":
        inner = re.fullmatch(re.escape(program.entry) + r"\s*\((.*)\)", text, re.S)
        body = inner.group(1) if inner else text
        try:
            call = ast.parse("f(%s\n)" % body, mode="eval").body
            args = [show(plain(ast.literal_eval(a))) for a in call.args]
        except (ValueError, SyntaxError, TypeError, AttributeError):
            return False
        run = program.run(args)
        hit = bool(run.lines.get(truth["line"]))
        return hit if truth["want"] else (not hit and run.status == "ok")
    return False


PUBLIC = ("id", "kind", "skill", "prompt", "params", "answer", "rows", "focus")


def start(source, checks, seed):
    """Questions as the student sees them. Contains no answers."""
    _, questions = build(source, checks, seed)
    return [{k: q[k] for k in PUBLIC} for q in questions]


def report(source, checks, seed, answers):
    """Rebuild the viva from scratch and mark it. Used by student and teacher alike."""
    program, questions = build(source, checks, seed)
    items, skills = [], {}
    for q in questions:
        item = {k: q[k] for k in PUBLIC}
        item["given"] = answers.get(q["id"])
        item["truth"] = q["truth"]
        if q["answer"] != "speech":
            item["correct"] = mark(program, q, item["given"])
            got, total = skills.get(q["skill"], (0, 0))
            skills[q["skill"]] = (got + item["correct"], total + 1)
        if "without" in q:
            item["unchanged"] = q["without"]
        if q.get("replay"):
            variant, args = q["replay"]
            runner = variant or program
            run = runner.run(args, record=True)
            item["replay"] = {"call": program.call_text(args), "rows": runner.rows, "result": run.text,
                              "steps": run.steps[:TRACE_LIMIT], "cut": len(run.steps) > TRACE_LIMIT}
        items.append(item)
    scored = [i for i in items if "correct" in i]
    right = sum(i["correct"] for i in scored)
    return {"engine": ENGINE_VERSION, "right": right, "total": len(scored),
            "score": round(100 * right / len(scored)), "items": items,
            "skills": {k: {"right": a, "total": b} for k, (a, b) in skills.items()}}


def facts(source, checks, seed):
    """What really happened for the open question, fetched after the student has answered."""
    _, questions = build(source, checks, seed)
    opened = next(q for q in questions if q["answer"] == "speech")
    return dict(opened["truth"], line=opened["params"]["line"], text=opened["params"]["text"])


# ------------------------------------------------------------------- JSON entry point

_API = {"start": start, "report": report, "run_checks": run_checks, "infer_checks": infer_checks,
        "facts": facts}


def call(name, payload):
    """Called from the Web Worker: JSON in, JSON out, never raises."""
    try:
        return json.dumps({"ok": True, "data": _API[name](**json.loads(payload))})
    except VivaError as exc:
        return json.dumps({"ok": False, "error": exc.code, "params": exc.params})
    except RecursionError:
        return json.dumps({"ok": False, "error": "too_complex", "params": {}})
