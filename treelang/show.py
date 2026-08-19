#!/usr/bin/env python3
"""treelang pretty-printer: JSON AST -> readable Python source.

    python3 show.py prog.json         # print Python source
    python3 show.py prog.json --ids   # annotate each statement with its id
    cat prog.json | python3 show.py -

The output is for humans (and for eyeballing a diff); it is not re-parsed.
"""

import sys

from run import TreeError, field, label, load

INDENT = "    "
NESTED = {"binop", "compare"}          # parenthesised when nested


def expr(node):
    """Render one expression node as Python source."""
    if not isinstance(node, dict):
        raise TreeError(f"expected a node object, got {node!r}")
    op = node.get("op")

    if op == "literal":
        return repr(field(node, "value"))
    if op == "var":
        return str(field(node, "name"))
    if op == "binop":
        fn = field(node, "fn")
        left = _atom(field(node, "left"))
        if "right" not in node:
            return f"{fn} {left}" if fn == "not" else f"{fn}{left}"
        return f"{left} {fn} {_atom(node['right'])}"
    if op == "compare":
        return (f"{_atom(field(node, 'left'))} {field(node, 'fn')} "
                f"{_atom(field(node, 'right'))}")
    if op == "call":
        fn = field(node, "fn")
        name = fn if isinstance(fn, str) else expr(fn)
        return f"{name}({', '.join(expr(a) for a in node.get('args', []))})"
    if op == "list":
        return f"[{', '.join(expr(i) for i in node.get('items', []))}]"
    if op == "dict":
        pairs = ", ".join(f"{expr(k)}: {expr(v)}" for k, v in node.get("pairs", []))
        return "{" + pairs + "}"
    if op == "index":
        return f"{_atom(field(node, 'obj'))}[{expr(field(node, 'key'))}]"
    if op == "attr":
        return f"{_atom(field(node, 'obj'))}.{field(node, 'name')}"
    raise TreeError(f"{label(node)}: not an expression")


def _atom(node):
    """Same as expr(), parenthesised when the node could rebind loosely."""
    text = expr(node)
    return f"({text})" if node.get("op") in NESTED else text


def stmt(node, depth, ids):
    """Render one statement node as a list of source lines."""
    pad = INDENT * depth
    tag = ""
    if ids and node.get("id") is not None:
        tag = f"  # id={node['id']}"
    op = node.get("op")

    if op == "assign":
        return [f"{pad}{expr(field(node, 'target'))} = "
                f"{expr(field(node, 'value'))}{tag}"]
    if op == "if":
        lines = [f"{pad}if {expr(field(node, 'test'))}:{tag}"]
        lines += block(field(node, "then"), depth + 1, ids)
        if node.get("else"):
            lines.append(f"{pad}else:")
            lines += block(node["else"], depth + 1, ids)
        return lines
    if op == "while":
        return ([f"{pad}while {expr(field(node, 'test'))}:{tag}"]
                + block(field(node, "body"), depth + 1, ids))
    if op == "for":
        names = field(node, "var")
        target = ", ".join(names) if isinstance(names, list) else names
        return ([f"{pad}for {target} in {expr(field(node, 'iter'))}:{tag}"]
                + block(field(node, "body"), depth + 1, ids))
    if op == "func_def":
        params = ", ".join(field(node, "params"))
        return ([f"{pad}def {field(node, 'name')}({params}):{tag}"]
                + block(field(node, "body"), depth + 1, ids))
    if op == "return":
        value = f" {expr(node['value'])}" if "value" in node else ""
        return [f"{pad}return{value}{tag}"]
    return [f"{pad}{expr(node)}{tag}"]          # bare expression statement


def block(body, depth, ids):
    if not body:
        return [INDENT * depth + "pass"]
    lines = []
    for node in body:
        lines += stmt(node, depth, ids)
    return lines


def to_source(prog, ids=False):
    """Render a whole program (list of nodes) as Python source."""
    if isinstance(prog, dict):
        prog = [prog]
    return "\n".join(block(prog, 0, ids))


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    flags = {a for a in argv if a.startswith("--")}
    if len(args) != 1 or flags - {"--ids"}:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        print(to_source(load(args[0]), ids="--ids" in flags))
    except TreeError as exc:
        print(f"TreeError: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
