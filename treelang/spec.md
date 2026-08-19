# treelang spec (v0.1)

A program is a **JSON array of nodes**. A node is a JSON object with an
`"op"` field naming its type, plus that type's fields. Every node may also
carry `"id"` — any string or number, unique within the program — which is
what the editor uses to find it. Ids are optional and never affect
behaviour.

```json
[{"op": "call", "id": "hello", "fn": "print",
  "args": [{"op": "literal", "value": "hi"}]}]
```

Field kinds used below: *node* = one node object, *body* = JSON array of
nodes, *raw* = plain JSON (never a node). `?` marks an optional field.

## The 15 node types

| op | fields | Python |
|---|---|---|
| `literal` | `value` raw | `42`, `"hi"`, `true`→`True`, `null`→`None` |
| `var` | `name` raw | `x` |
| `assign` | `target` node, `value` node | `x = 1` |
| `binop` | `fn` raw, `left` node, `right?` node | `a + b` |
| `compare` | `fn` raw, `left` node, `right` node | `a < b` |
| `if` | `test` node, `then` body, `else?` body | `if/else` |
| `while` | `test` node, `body` body | `while c:` |
| `for` | `var` raw, `iter` node, `body` body | `for x in xs:` |
| `func_def` | `name` raw, `params` raw, `body` body | `def f(a):` |
| `call` | `fn` raw-or-node, `args?` body | `f(1)` |
| `return` | `value?` node | `return v` |
| `list` | `items?` body | `[1, 2]` |
| `dict` | `pairs?` list of `[node, node]` | `{"a": 1}` |
| `index` | `obj` node, `key` node | `d["k"]`, `xs[0]` |
| `attr` | `obj` node, `name` raw | `s.upper` |

### Details

- **binop** `fn`: `+ - * / // % **`, plus `and` / `or` (short-circuiting:
  `right` is only evaluated if needed). Omit `right` for the unary ops
  `not`, `-`, `+`.
- **compare** `fn`: `== != < <= > >= in "not in" is "is not"`.
- **for** `var` is a name, or an array of names to unpack:
  `"var": ["k", "v"]` over `d.items()`.
- **func_def** `params` is an array of names. Positional arguments only —
  there are no defaults, `*args`, or keyword arguments.
- **call** `fn` is either a builtin/user function name as a string, or a
  node evaluating to something callable — use an `attr` node for methods:
  `{"op":"call","fn":{"op":"attr","obj":{...},"name":"append"},"args":[...]}`.
- **assign** `target` must be a `var`, `index`, or `attr` node.
- **attr** reads and writes go through `getattr`/`setattr`, so all normal
  Python methods work. Names starting with `_` are rejected.

## Semantics

- Statements run top to bottom. A node used as a statement (say a bare
  `call`) is evaluated and its value discarded.
- Names resolve in the current scope, then enclosing scopes, then the
  builtins. Assignment always writes to the current scope; a function body
  gets a fresh scope, so it cannot rebind a global.
- `return` outside a function is an error. Falling off the end of a
  function returns `None`. There is no `break`, `continue`, `try`, class,
  import, lambda, comprehension, or keyword argument.
- Builtins available: `print len range str int float bool abs min max sum
  sorted reversed enumerate zip list dict set tuple round divmod chr ord
  repr type isinstance any all`.

## Validation and errors

`run.py FILE --check` validates without executing. Validation rejects an
unknown `op`, a missing required field, an unknown field (so a typo like
`"nmae"` is caught, not silently ignored), a duplicate id, and a body that
is not an array.

Runtime errors name the node and the path to it:

```
TreeError: binop#bad: TypeError: unsupported operand type(s) for +: 'int' and 'str'
  at: call#c > call#c2 > return#r > binop#bad
```

A node without an id is shown as just its op, which is why `edit.py FILE
autoid` is worth running before you start editing.

## Tools

```
python3 run.py  prog.json [--check]      execute (or just validate)
python3 show.py prog.json [--ids]        print it as Python source
python3 edit.py prog.json ids            list every id
python3 edit.py prog.json get|delete ID
python3 edit.py prog.json replace ID '{...}'
python3 edit.py prog.json insert  ID '{...}' [--before]
python3 edit.py prog.json append  ID FIELD '{...}'
python3 edit.py prog.json autoid [PREFIX]
```

`replace` keeps the old node's id unless the replacement supplies one.
Every edit is validated before it is written: an edit that would break the
tree is refused and the file is left untouched.
