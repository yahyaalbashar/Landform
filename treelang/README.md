# treelang

An AI-native AST language. A program is a **JSON tree**, not text:

```json
[{"op": "call", "id": "hello", "fn": "print",
  "args": [{"op": "literal", "value": "hello, world"}]}]
```

There is no parser, so there is no syntax error. Fifteen node types, a
direct interpreter, a pretty-printer, and an editor that changes one node
by id. Standard library only, no dependencies; tested on Python 3.11.

## Quickstart

```bash
python3 run.py  examples/fizzbuzz.json           # execute the tree
python3 run.py  examples/fizzbuzz.json --check   # validate, don't run
python3 show.py examples/fizzbuzz.json --ids     # read it as Python source
python3 edit.py examples/fizzbuzz.json ids       # list the addressable nodes
python3 edit.py examples/fizzbuzz.json replace p15 \
    '{"op":"call","fn":"print","args":[{"op":"literal","value":"FIZZBUZZ"}]}'
python3 -m unittest discover -s tests            # 27 tests
```

`show.py` output is real Python: the test suite executes it under CPython
and asserts it prints exactly what the interpreter printed.

## Files

| file | what it is |
|---|---|
| `spec.md` | the language, in ~1.5K tokens |
| `SKILL.md` | a Claude skill: emit and edit this schema, with 3 examples |
| `run.py` | interpreter + schema + validator; errors name the node id |
| `show.py` | JSON tree → readable Python source |
| `edit.py` | `replace` / `insert` / `delete` / `append` / `get` / `ids` / `autoid`, by id |
| `bench.md` | token-cost measurements against ordinary Python |
| `bench/measure.py` | regenerates every number in `bench.md` |
| `examples/` | fizzbuzz, a function, a dict manipulation |

## Errors name the node

```
$ python3 run.py broken.json
TreeError: binop#bad: TypeError: unsupported operand type(s) for +: 'int' and 'str'
  at: call#c > call#c2 > return#r > binop#bad
```

Edits are validated before they are written, so a bad edit is refused and
the file is left untouched:

```
$ python3 edit.py prog.json replace p15 '{"op":"call","args":[]}'
TreeError: call#p15: missing required field 'fn'
```

## Does it pay off?

Measured, not asserted — see [bench.md](bench.md). The short version:

- **No syntax errors: confirmed, structurally.** Invalid trees are rejected
  before they run and before they are saved. No indentation, no unbalanced
  brackets, no `str_replace` anchor matching the wrong line.
- **Cheaper edits: not confirmed.** The tree costs ~6x Python to emit (~9x
  with ids on every node). Swapping a leaf node is competitive (16 tokens);
  inserting a statement costs 3–4x a well-aimed `str_replace`. It beats
  rewrite-the-whole-file editing after ~10–20 edits to the same program,
  and does not beat good patching at all.

What it actually buys is **addressability**: `t15` names the same branch
forever, an edit either lands on that node or fails loudly, and the result
is verified before it hits disk. Reading the program stays cheap too —
`show.py --ids` is 1.5–2.0x the Python source, so the fat JSON never has to
enter anyone's context.

## Limits

Positional arguments only — no keyword arguments, defaults, or `*args`.
No `break`, `continue`, `try`, classes, imports, lambdas, or
comprehensions. Assignment always writes to the current scope, so a
function cannot rebind a global. Attribute names starting with `_` are
rejected, which is a guardrail against typos and dunder access, not a
sandbox — the tree can still call any builtin it is given.

MIT licensed.
