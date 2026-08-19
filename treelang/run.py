#!/usr/bin/env python3
"""treelang: execute a JSON AST directly. Stdlib only.

    python3 run.py prog.json          # run the program
    python3 run.py prog.json --check  # validate the tree, do not run
    cat prog.json | python3 run.py -  # read from stdin

Also importable:  from run import validate_program, run_program, NODES
"""

import builtins
import json
import operator
import sys

VERSION = "0.1"

# --------------------------------------------------------------- schema --
# Field kinds:
#   raw    plain JSON, never walked as a node
#   node   one node object
#   body   list of node objects
#   pairs  list of [node, node] two-element lists
#   any    node object OR a plain string (used by call.fn)
# A trailing "?" marks the field optional.
NODES = {
    "literal":  {"value": "raw"},
    "var":      {"name": "raw"},
    "assign":   {"target": "node", "value": "node"},
    "binop":    {"fn": "raw", "left": "node", "right": "node?"},
    "compare":  {"fn": "raw", "left": "node", "right": "node"},
    "if":       {"test": "node", "then": "body", "else": "body?"},
    "while":    {"test": "node", "body": "body"},
    "for":      {"var": "raw", "iter": "node", "body": "body"},
    "func_def": {"name": "raw", "params": "raw", "body": "body"},
    "call":     {"fn": "any", "args": "body?"},
    "return":   {"value": "node?"},
    "list":     {"items": "body?"},
    "dict":     {"pairs": "pairs?"},
    "index":    {"obj": "node", "key": "node"},
    "attr":     {"obj": "node", "name": "raw"},
}

ARITH = {
    "+": operator.add, "-": operator.sub, "*": operator.mul,
    "/": operator.truediv, "//": operator.floordiv,
    "%": operator.mod, "**": operator.pow,
}
CMPS = {
    "==": operator.eq, "!=": operator.ne, "<": operator.lt, "<=": operator.le,
    ">": operator.gt, ">=": operator.ge, "is": operator.is_,
    "is not": operator.is_not,
    "in": lambda a, b: a in b, "not in": lambda a, b: a not in b,
}
UNARY = {"not": operator.not_, "-": operator.neg, "+": operator.pos}

BUILTINS = {
    name: getattr(builtins, name) for name in (
        "print len range str int float bool abs min max sum sorted reversed "
        "enumerate zip list dict set tuple round divmod chr ord repr type "
        "isinstance any all"
    ).split()
}


# --------------------------------------------------------------- errors --
class TreeError(Exception):
    """Any error in a treelang program, reported against a node id."""


class _Return(Exception):
    def __init__(self, value):
        self.value = value


_TRACE = []


def label(node):
    """'binop#47' when the node carries an id, else 'binop'."""
    if not isinstance(node, dict):
        return type(node).__name__
    op = node.get("op", "?")
    nid = node.get("id")
    return f"{op}#{nid}" if nid is not None else op


def die(node, msg):
    trail = " > ".join(label(n) for n in _TRACE[-6:])
    text = f"{label(node)}: {msg}"
    if trail:
        text += f"\n  at: {trail}"
    raise TreeError(text)


def field(node, name):
    if name not in node:
        die(node, f"missing required field {name!r}")
    return node[name]


# ----------------------------------------------------------- validation --
def validate(node, seen=None, where="program"):
    """Check one node (recursively). Returns the number of nodes checked."""
    seen = {} if seen is None else seen
    if not isinstance(node, dict):
        raise TreeError(f"{where}: expected a node object, got {node!r}")
    op = node.get("op")
    if op not in NODES:
        raise TreeError(
            f"{where}: unknown op {op!r}; known ops: {', '.join(NODES)}")
    spec = NODES[op]

    nid = node.get("id")
    if nid is not None:
        if not isinstance(nid, (str, int)):
            raise TreeError(f"{label(node)}: 'id' must be a string or int")
        if nid in seen:
            raise TreeError(f"duplicate id {nid!r} (ids must be unique)")
        seen[nid] = op

    extra = set(node) - {"op", "id"} - set(spec)
    if extra:
        raise TreeError(
            f"{label(node)}: unknown field(s) {sorted(extra)}; "
            f"{op} accepts {sorted(spec)}")

    count = 1
    for name, kind in spec.items():
        optional = kind.endswith("?")
        kind = kind.rstrip("?")
        if name not in node:
            if not optional:
                raise TreeError(f"{label(node)}: missing required field {name!r}")
            continue
        value = node[name]
        here = f"{label(node)}.{name}"
        if kind == "raw":
            continue
        if kind == "any":
            if isinstance(value, str):
                continue
            count += validate(value, seen, here)
        elif kind == "node":
            count += validate(value, seen, here)
        elif kind == "body":
            if not isinstance(value, list):
                raise TreeError(f"{here}: expected a list of nodes")
            for i, child in enumerate(value):
                count += validate(child, seen, f"{here}[{i}]")
        elif kind == "pairs":
            if not isinstance(value, list):
                raise TreeError(f"{here}: expected a list of [key, value] pairs")
            for i, pair in enumerate(value):
                if not isinstance(pair, list) or len(pair) != 2:
                    raise TreeError(
                        f"{here}[{i}]: expected a two-element [key, value] list")
                count += validate(pair[0], seen, f"{here}[{i}].key")
                count += validate(pair[1], seen, f"{here}[{i}].value")
    return count


def validate_program(prog):
    """Validate a whole program (a list of nodes). Returns the node count."""
    if isinstance(prog, dict):
        prog = [prog]
    if not isinstance(prog, list):
        raise TreeError("a program must be a JSON array of nodes")
    seen, count = {}, 0
    for i, node in enumerate(prog):
        count += validate(node, seen, f"program[{i}]")
    return count


# -------------------------------------------------------------- runtime --
class Env:
    __slots__ = ("vars", "parent")

    def __init__(self, parent=None):
        self.vars = {}
        self.parent = parent

    def get(self, name, node):
        scope = self
        while scope is not None:
            if name in scope.vars:
                return scope.vars[name]
            scope = scope.parent
        if name in BUILTINS:
            return BUILTINS[name]
        die(node, f"name {name!r} is not defined")

    def set(self, name, value):
        self.vars[name] = value


class Func:
    """A user-defined function. Callable, so builtins can receive it too."""

    def __init__(self, node, env):
        self.node = node
        self.name = node.get("name", "<anon>")
        self.params = node.get("params", [])
        self.body = node.get("body", [])
        self.env = env

    def __call__(self, *args):
        if len(args) != len(self.params):
            # blame the call site, which is the node currently being evaluated
            die(_TRACE[-1] if _TRACE else self.node,
                f"{self.name}() takes {len(self.params)} argument(s) "
                f"({', '.join(self.params) or 'none'}), got {len(args)}")
        local = Env(self.env)
        for name, value in zip(self.params, args):
            local.vars[name] = value
        try:
            for stmt in self.body:
                ev(stmt, local)
        except _Return as ret:
            return ret.value
        return None

    def __repr__(self):
        return f"<func {self.name}({', '.join(self.params)})>"


def ev(node, env):
    """Evaluate one node. Statements evaluate to None."""
    if not isinstance(node, dict):
        raise TreeError(f"expected a node object, got {node!r}")
    _TRACE.append(node)
    try:
        return _dispatch(node, env)
    except (TreeError, _Return):
        raise
    except RecursionError:
        die(node, "maximum recursion depth exceeded")
    except Exception as exc:  # a Python-level failure inside this node
        die(node, f"{type(exc).__name__}: {exc}")
    finally:
        _TRACE.pop()


def _dispatch(node, env):
    op = node.get("op")

    if op == "literal":
        return field(node, "value")

    if op == "var":
        return env.get(field(node, "name"), node)

    if op == "assign":
        value = ev(field(node, "value"), env)
        _store(field(node, "target"), value, env)
        return None

    if op == "binop":
        fn = field(node, "fn")
        if fn in ("and", "or"):
            left = ev(field(node, "left"), env)
            if (fn == "and") != bool(left):      # short-circuit
                return left
            return ev(field(node, "right"), env)
        left = ev(field(node, "left"), env)
        if "right" not in node:
            if fn not in UNARY:
                die(node, f"{fn!r} needs a 'right' operand "
                          f"(unary ops: {', '.join(UNARY)})")
            return UNARY[fn](left)
        if fn not in ARITH:
            die(node, f"unknown binop {fn!r}; known: {', '.join(ARITH)}, and, or")
        return ARITH[fn](left, ev(node["right"], env))

    if op == "compare":
        fn = field(node, "fn")
        if fn not in CMPS:
            die(node, f"unknown compare {fn!r}; known: {', '.join(CMPS)}")
        return CMPS[fn](ev(field(node, "left"), env), ev(field(node, "right"), env))

    if op == "if":
        branch = field(node, "then") if ev(field(node, "test"), env) \
            else node.get("else", [])
        for stmt in branch:
            ev(stmt, env)
        return None

    if op == "while":
        test, body = field(node, "test"), field(node, "body")
        while ev(test, env):
            for stmt in body:
                ev(stmt, env)
        return None

    if op == "for":
        names = field(node, "var")
        body = field(node, "body")
        for item in ev(field(node, "iter"), env):
            if isinstance(names, list):
                values = list(item)
                if len(values) != len(names):
                    die(node, f"cannot unpack {len(values)} value(s) "
                              f"into {names}")
                for name, value in zip(names, values):
                    env.set(name, value)
            else:
                env.set(names, item)
            for stmt in body:
                ev(stmt, env)
        return None

    if op == "func_def":
        env.set(field(node, "name"), Func(node, env))
        return None

    if op == "call":
        fn = field(node, "fn")
        func = env.get(fn, node) if isinstance(fn, str) else ev(fn, env)
        args = [ev(a, env) for a in node.get("args", [])]
        if not callable(func):
            die(node, f"{fn if isinstance(fn, str) else label(fn)} "
                      f"is not callable (it is a {type(func).__name__})")
        return func(*args)

    if op == "return":
        raise _Return(ev(node["value"], env) if "value" in node else None)

    if op == "list":
        return [ev(item, env) for item in node.get("items", [])]

    if op == "dict":
        return {ev(k, env): ev(v, env) for k, v in node.get("pairs", [])}

    if op == "index":
        return ev(field(node, "obj"), env)[ev(field(node, "key"), env)]

    if op == "attr":
        name = field(node, "name")
        if name.startswith("_"):
            die(node, f"attribute {name!r} is not accessible (no dunder access)")
        return getattr(ev(field(node, "obj"), env), name)

    die(node, f"unknown op {op!r}; known ops: {', '.join(NODES)}")


def _store(target, value, env):
    op = target.get("op")
    if op == "var":
        env.set(field(target, "name"), value)
    elif op == "index":
        ev(field(target, "obj"), env)[ev(field(target, "key"), env)] = value
    elif op == "attr":
        name = field(target, "name")
        if name.startswith("_"):
            die(target, f"attribute {name!r} is not assignable")
        setattr(ev(field(target, "obj"), env), name, value)
    else:
        die(target, f"cannot assign to a {op!r} node "
                    f"(assignable: var, index, attr)")


def run_program(prog, env=None):
    """Validate then execute a program. Returns the global Env."""
    validate_program(prog)
    if isinstance(prog, dict):
        prog = [prog]
    env = env or Env()
    _TRACE.clear()
    try:
        for node in prog:
            ev(node, env)
    except _Return:
        raise TreeError("'return' outside of a function")
    return env


def load(path):
    text = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise TreeError(f"{path}: invalid JSON: {exc}") from None


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    flags = {a for a in argv if a.startswith("--")}
    if len(args) != 1 or flags - {"--check"}:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        prog = load(args[0])
        if "--check" in flags:
            print(f"ok: {validate_program(prog)} nodes")
            return 0
        run_program(prog)
    except TreeError as exc:
        print(f"TreeError: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
