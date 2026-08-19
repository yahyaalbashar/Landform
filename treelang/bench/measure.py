#!/usr/bin/env python3
"""Reproduce every number in bench.md:  python3 bench/measure.py

Compares, for three tasks, the cost of (a) emitting the program and
(b) making one edit to it, in ordinary Python source versus a treelang
JSON tree. Every edit is applied for real and both versions are executed,
so the comparison is between two things that actually work.
"""

import contextlib
import copy
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import edit                                             # noqa: E402
import run                                              # noqa: E402
import show                                             # noqa: E402
from tokens import estimate                             # noqa: E402

# task -> (python str_replace old, new), (treelang edit.py argv)
EDITS = {
    "fizzbuzz": {
        "what": "raise the loop bound from 15 to 100",
        "py": ("range(1, 16)", "range(1, 101)"),
        "tl": ["replace", "n3", '{"op":"literal","value":101}'],
    },
    "total": {
        "what": "add an empty-input guard at the top of the function",
        "py": ("    out = 0",
               "    if items == []:\n        return 0\n    out = 0"),
        "tl": ["insert", "init", "--before",
               '{"op":"if","test":{"op":"compare","fn":"==",'
               '"left":{"op":"var","name":"items"},"right":{"op":"list"}},'
               '"then":[{"op":"return","value":{"op":"literal","value":0}}]}'],
    },
    "wordcount": {
        "what": "lower-case the input before splitting it",
        "py": ('dog".split(" ")', 'dog".lower().split(" ")'),
        "tl": ["replace", "n5",
               '{"op":"call","fn":{"op":"attr","name":"lower",'
               '"obj":{"op":"literal","value":"the quick the lazy the dog"}}}'],
    },
}


def strip_ids(node):
    """A copy of the tree with every id removed (first-emission form)."""
    if isinstance(node, list):
        return [strip_ids(n) for n in node]
    if isinstance(node, dict):
        return {k: strip_ids(v) for k, v in node.items() if k != "id"}
    return node


def output_of_python(source):
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        exec(compile(source, "<bench>", "exec"), {})
    return buffer.getvalue()


def output_of_tree(prog):
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        run.run_program(copy.deepcopy(prog))
    return buffer.getvalue()


def apply_tree_edit(prog, argv):
    """Apply an edit.py command in-process. Returns the edited tree."""
    prog = copy.deepcopy(prog)
    flags = {a for a in argv if a in edit.FLAGS}
    args = [a for a in argv if a not in edit.FLAGS]
    handler = edit.COMMANDS[args[0]][0]
    handler(prog, args[1:], flags)
    run.validate_program(prog)
    return prog


def row(cells, widths):
    return "| " + " | ".join(
        c.ljust(w) if i == 0 else c.rjust(w)
        for i, (c, w) in enumerate(zip(cells, widths))) + " |"


def table(header, rows):
    widths = [max(len(r[i]) for r in [header] + rows) for i in range(len(header))]
    lines = [row(header, widths),
             "|" + "|".join("-" * (w + 2) for w in widths) + "|"]
    lines += [row(r, widths) for r in rows]
    return "\n".join(lines)


def main():
    emit_rows, edit_rows, view_rows, session_rows, notes = [], [], [], [], []

    for task, spec in EDITS.items():
        py_path = os.path.join(ROOT, "bench", "py", f"{task}.py")
        tl_path = os.path.join(ROOT, "bench", "json", f"{task}.json")
        source = open(py_path, encoding="utf-8").read()
        with open(tl_path, encoding="utf-8") as handle:
            tree = json.load(handle)

        bare = json.dumps(strip_ids(tree), separators=(",", ":"))
        ided = json.dumps(tree, separators=(",", ":"))

        # both versions must agree before we compare their costs
        assert output_of_python(source) == output_of_tree(tree), task

        py_emit, bare_emit, ided_emit = (estimate(source), estimate(bare),
                                         estimate(ided))
        emit_rows.append([
            task, str(py_emit), str(bare_emit), f"{bare_emit / py_emit:.1f}x",
            str(ided_emit), f"{ided_emit / py_emit:.1f}x"])

        # ---- what it costs to *see* the program well enough to edit it
        annotated = show.to_source(tree, ids=True)
        view_rows.append([task, str(py_emit), str(estimate(annotated)),
                          f"{estimate(annotated) / py_emit:.1f}x",
                          str(ided_emit), f"{ided_emit / py_emit:.1f}x"])

        # ---- one edit, applied for real on both sides
        old, new = spec["py"]
        assert source.count(old) == 1, f"{task}: python anchor is not unique"
        edited_source = source.replace(old, new)
        edited_tree = apply_tree_edit(tree, spec["tl"])
        after_py = output_of_python(edited_source)
        after_tl = output_of_tree(edited_tree)
        assert after_py == after_tl, f"{task}: edits diverged\n{after_py}\n{after_tl}"
        assert edited_source != source and edited_tree != tree, f"{task}: the edit changed nothing"

        py_edit = estimate(old) + estimate(new)
        tl_edit = estimate(" ".join(spec["tl"]))
        py_rewrite = estimate(edited_source)
        tl_rewrite = estimate(json.dumps(edited_tree, separators=(",", ":")))
        edit_rows.append([
            task, spec["what"], str(py_edit), str(tl_edit),
            f"{tl_edit / py_edit:.1f}x", str(py_rewrite), str(tl_rewrite)])
        notes.append((task, after_py.strip().split("\n")[-1]))

        for count in (1, 3, 10):
            session_rows.append([
                f"{task} x{count}",
                str(py_emit + count * py_rewrite),
                str(py_emit + count * py_edit),
                str(ided_emit + count * tl_edit)])

    print("## Emission cost (estimated tokens)\n")
    print(table(["task", "python", "json (no ids)", "vs py",
                 "json (all ids)", "vs py"], emit_rows))
    print("\n## Edit cost (estimated tokens)\n")
    print(table(["task", "edit", "py patch", "tl patch", "ratio",
                 "py rewrite", "tl rewrite"], edit_rows))
    print("\n## Cost to read the program (estimated tokens)\n")
    print(table(["task", "python source", "show.py --ids", "vs py",
                 "raw json", "vs py"], view_rows))
    print("\n## Whole-session cost: emit once, then N edits (estimated tokens)\n")
    print(table(["task x edits", "py, rewrite each time", "py, ideal patch",
                 "treelang, id edit"], session_rows))
    print("\n## Post-edit output (last line, both versions agree)\n")
    for task, line in notes:
        print(f"  {task:<10} {line}")
    print("\nAll edits applied and executed; both versions produced identical "
          "output.")


if __name__ == "__main__":
    main()
