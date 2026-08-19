#!/usr/bin/env python3
"""treelang editor: surgical edits to a JSON AST, by node id.

    python3 edit.py prog.json ids                       # list every id
    python3 edit.py prog.json get 47                    # print one subtree
    python3 edit.py prog.json replace 47 '{"op":...}'   # swap a node
    python3 edit.py prog.json delete 47                 # drop a node
    python3 edit.py prog.json insert 47 '{"op":...}'    # add a sibling after
    python3 edit.py prog.json insert 47 '{...}' --before
    python3 edit.py prog.json append w1 body '{...}'    # add to a body list
    python3 edit.py prog.json autoid                    # fill in missing ids

The new node can be given inline, as @file.json, or as - to read stdin.
Edits are written back in place; use -o FILE (or -o -) to redirect, or
--dry-run to only print what would change. The result is always validated
before it is written: a bad edit is refused, never saved.
"""

import json
import sys

from run import NODES, TreeError, label, load, validate_program

FLAGS = {"--before", "--after", "--all", "--dry-run"}


def walk(container, key, depth=0):
    """Yield (node, container, key, depth) for a node and all its children."""
    node = container[key]
    if not isinstance(node, dict):
        return
    yield node, container, key, depth
    for name, kind in NODES.get(node.get("op"), {}).items():
        if name not in node:
            continue
        kind, value = kind.rstrip("?"), node[name]
        if kind == "raw" or (kind == "any" and isinstance(value, str)):
            continue
        if kind in ("node", "any"):
            yield from walk(node, name, depth + 1)
        elif kind == "body" and isinstance(value, list):
            for i in range(len(value)):
                yield from walk(value, i, depth + 1)
        elif kind == "pairs" and isinstance(value, list):
            for pair in value:
                if isinstance(pair, list) and len(pair) == 2:
                    yield from walk(pair, 0, depth + 1)
                    yield from walk(pair, 1, depth + 1)


def walk_program(prog):
    for i in range(len(prog)):
        yield from walk(prog, i, 0)


def find(prog, nid):
    """Locate a node by id. Returns (node, container, key, depth)."""
    for entry in walk_program(prog):
        if str(entry[0].get("id")) == str(nid):
            return entry
    known = [str(n.get("id")) for n, _, _, _ in walk_program(prog)
             if n.get("id") is not None]
    hint = f" known ids: {', '.join(known)}" if known else \
        " this tree has no ids yet (run: edit.py FILE autoid)"
    raise TreeError(f"no node with id {nid!r}.{hint}")


def summary(node):
    """A one-line description of a node, for `ids` listings."""
    op = node.get("op")
    if op == "literal":
        return f"literal {node.get('value')!r}"
    if op == "var":
        return f"var {node.get('name')}"
    if op in ("binop", "compare"):
        return f"{op} {node.get('fn')!r}"
    if op == "call":
        fn = node.get("fn")
        return f"call {fn if isinstance(fn, str) else label(fn)}"
    if op == "func_def":
        return f"func_def {node.get('name')}({', '.join(node.get('params', []))})"
    if op == "for":
        return f"for {node.get('var')}"
    if op == "attr":
        return f"attr .{node.get('name')}"
    return op


def parse_node(text):
    if text == "-":
        text = sys.stdin.read()
    elif text.startswith("@"):
        text = open(text[1:], encoding="utf-8").read()
    try:
        node = json.loads(text)
    except json.JSONDecodeError as exc:
        raise TreeError(f"the replacement is not valid JSON: {exc}") from None
    if not isinstance(node, dict):
        raise TreeError("the replacement must be a single node object")
    return node


def cmd_ids(prog, args, flags):
    show_all = "--all" in flags
    lines = []
    for node, _, _, depth in walk_program(prog):
        nid = node.get("id")
        if nid is None and not show_all:
            continue
        marker = "-" if nid is None else str(nid)
        lines.append(f"{marker:>8}  {'  ' * depth}{summary(node)}")
    print("\n".join(lines) if lines else
          "(no ids yet - run: edit.py FILE autoid)")
    return False


def cmd_get(prog, args, flags):
    node, _, _, _ = find(prog, args[0])
    print(json.dumps(node, indent=2))
    return False


def cmd_replace(prog, args, flags):
    nid, new = args[0], parse_node(args[1])
    node, container, key, _ = find(prog, nid)
    new.setdefault("id", node.get("id"))
    if new["id"] is None:
        del new["id"]
    container[key] = new
    return f"replaced #{nid}: {summary(node)} -> {summary(new)}"


def cmd_delete(prog, args, flags):
    nid = args[0]
    node, container, key, _ = find(prog, nid)
    if not isinstance(container, list):
        raise TreeError(
            f"#{nid} is the {key!r} field of its parent, not a list member; "
            f"replace it instead of deleting it")
    container.pop(key)
    return f"deleted #{nid}: {summary(node)}"


def cmd_insert(prog, args, flags):
    nid, new = args[0], parse_node(args[1])
    _, container, key, _ = find(prog, nid)
    if not isinstance(container, list):
        raise TreeError(
            f"#{nid} is the {key!r} field of its parent, not a list member; "
            f"nothing can be inserted next to it")
    at = key if "--before" in flags else key + 1
    container.insert(at, new)
    where = "before" if "--before" in flags else "after"
    return f"inserted {summary(new)} {where} #{nid}"


def cmd_append(prog, args, flags):
    nid, name, new = args[0], args[1], parse_node(args[2])
    node, _, _, _ = find(prog, nid)
    kind = NODES.get(node.get("op"), {}).get(name, "")
    if kind.rstrip("?") != "body":
        raise TreeError(
            f"#{nid} ({node.get('op')}) has no list field {name!r}; "
            f"list fields: {[f for f, k in NODES.get(node.get('op'), {}).items() if k.rstrip('?') == 'body'] or 'none'}")
    node.setdefault(name, []).append(new)
    return f"appended {summary(new)} to #{nid}.{name}"


def cmd_autoid(prog, args, flags):
    prefix = args[0] if args else "n"
    used = {str(n.get("id")) for n, _, _, _ in walk_program(prog)}
    count, next_i = 0, 1
    for node, _, _, _ in walk_program(prog):
        if node.get("id") is not None:
            continue
        while f"{prefix}{next_i}" in used:
            next_i += 1
        node["id"] = f"{prefix}{next_i}"
        used.add(node["id"])
        count += 1
    return f"assigned {count} new id(s)"


COMMANDS = {
    "ids": (cmd_ids, 0, 0), "get": (cmd_get, 1, 1),
    "replace": (cmd_replace, 2, 2), "delete": (cmd_delete, 1, 1),
    "insert": (cmd_insert, 2, 2), "append": (cmd_append, 3, 3),
    "autoid": (cmd_autoid, 0, 1),
}


def main(argv):
    positional, flags, out = [], set(), None
    rest = list(argv)
    while rest:
        tok = rest.pop(0)
        if tok == "-o":
            if not rest:
                raise TreeError("-o needs a file name")
            out = rest.pop(0)
        elif tok in FLAGS:
            flags.add(tok)
        else:
            positional.append(tok)

    if len(positional) < 2 or positional[1] not in COMMANDS:
        print(__doc__.strip(), file=sys.stderr)
        return 2

    path, name, args = positional[0], positional[1], positional[2:]
    handler, low, high = COMMANDS[name]
    if not low <= len(args) <= high:
        raise TreeError(f"{name} takes {low}..{high} argument(s), got {len(args)}")

    prog = load(path)
    if isinstance(prog, dict):
        prog = [prog]
    validate_program(prog)

    changed = handler(prog, args, flags)
    if not changed:
        return 0

    count = validate_program(prog)          # refuse to save a broken tree
    text = json.dumps(prog, indent=2) + "\n"
    target = out or path
    if "--dry-run" in flags:
        print(text, end="")
        print(f"{changed} (dry run, {count} nodes ok)", file=sys.stderr)
    elif target == "-":
        print(text, end="")
    else:
        with open(target, "w", encoding="utf-8") as handle:
            handle.write(text)
        print(f"{changed} -> {target} ({count} nodes ok)", file=sys.stderr)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except TreeError as exc:
        print(f"TreeError: {exc}", file=sys.stderr)
        sys.exit(1)
