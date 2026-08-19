---
name: treelang
description: Write and edit programs as treelang JSON syntax trees instead of Python source. Use when the user asks for a treelang program, hands you a .json program with "op" nodes, or asks to run/print/edit one with run.py, show.py, or edit.py.
---

# Emitting treelang

A treelang program is a JSON array of nodes. Each node is
`{"op": "<type>", ...fields}` and may carry an `"id"` used for later edits.
There are exactly 15 ops — nothing else is valid:

`literal var assign binop compare if while for func_def call return list
dict index attr`

Read `spec.md` for the full field list. The short version:

```
literal  value                       var       name
assign   target value                binop     fn left [right]
compare  fn left right               if        test then [else]
while    test body                   for       var iter body
func_def name params body            call      fn [args]
return   [value]                     list      [items]
dict     [pairs]                     index     obj key
attr     obj name
```

`then`, `else`, `body`, `args`, `items` are **arrays of nodes**. `pairs` is
an array of `[keyNode, valueNode]`. `binop.fn` is one of `+ - * / // % **
and or`, or a unary `not` / `-` with no `right`. `compare.fn` is one of
`== != < <= > >= in "not in" is "is not"`. `call.fn` is a function name as
a string, or an `attr` node for a method call.

## Rules

1. **Emit the whole program as one JSON array**, top-level statements in
   order. No prose inside the JSON, no comments, no trailing commas.
2. **Put an `id` on every statement you might want to edit later** — loop
   headers, branches, assignments, calls. Short and meaningful (`loop`,
   `t15`, `acc`) beats `n1`. Ids must be unique.
3. **Validate before you claim it works**: `python3 run.py prog.json
   --check`, then `python3 run.py prog.json` to execute.
4. **Show a human the source, not the JSON**: `python3 show.py prog.json`
   (add `--ids` to see the ids inline).
5. **Edit by id, never by rewriting the file**:
   `python3 edit.py prog.json replace t15 '{"op":...}'`. Also `insert ID
   '{...}' [--before]`, `append ID body '{...}'`, `delete ID`, `get ID`,
   `ids`, `autoid`. A bad edit is rejected and the file is left alone.
6. **Stay inside the language.** No classes, imports, comprehensions,
   keyword arguments, `break`, `continue`, or `try`. If a task needs one of
   those, say so instead of inventing an op.

## Example 1 — fizzbuzz (control flow)

`if/else` chains nest: an `elif` is an `if` inside the outer `else`.

```json
[{"op":"for","id":"loop","var":"i",
  "iter":{"op":"call","fn":"range","args":[{"op":"literal","value":1},{"op":"literal","value":16}]},
  "body":[
    {"op":"if","id":"t15",
     "test":{"op":"compare","fn":"==","left":{"op":"binop","fn":"%","left":{"op":"var","name":"i"},"right":{"op":"literal","value":15}},"right":{"op":"literal","value":0}},
     "then":[{"op":"call","id":"p15","fn":"print","args":[{"op":"literal","value":"FizzBuzz"}]}],
     "else":[
       {"op":"if","id":"t3",
        "test":{"op":"compare","fn":"==","left":{"op":"binop","fn":"%","left":{"op":"var","name":"i"},"right":{"op":"literal","value":3}},"right":{"op":"literal","value":0}},
        "then":[{"op":"call","id":"p3","fn":"print","args":[{"op":"literal","value":"Fizz"}]}],
        "else":[
          {"op":"if","id":"t5",
           "test":{"op":"compare","fn":"==","left":{"op":"binop","fn":"%","left":{"op":"var","name":"i"},"right":{"op":"literal","value":5}},"right":{"op":"literal","value":0}},
           "then":[{"op":"call","id":"p5","fn":"print","args":[{"op":"literal","value":"Buzz"}]}],
           "else":[{"op":"call","id":"pn","fn":"print","args":[{"op":"var","name":"i"}]}]}]}]}]}]
```

## Example 2 — a function (params, accumulation, return)

```python
def total(items, rate):
    out = 0
    for x in items:
        out = out + x * rate
    return round(out, 2)

print(total([10, 20, 30], 1.08))
```

```json
[{"op":"func_def","id":"fn","name":"total","params":["items","rate"],
  "body":[
    {"op":"assign","id":"init","target":{"op":"var","name":"out"},"value":{"op":"literal","value":0}},
    {"op":"for","id":"acc","var":"x","iter":{"op":"var","name":"items"},
     "body":[{"op":"assign","id":"step","target":{"op":"var","name":"out"},
       "value":{"op":"binop","fn":"+","left":{"op":"var","name":"out"},
         "right":{"op":"binop","fn":"*","left":{"op":"var","name":"x"},"right":{"op":"var","name":"rate"}}}}]},
    {"op":"return","id":"ret","value":{"op":"call","fn":"round","args":[{"op":"var","name":"out"},{"op":"literal","value":2}]}}]},
 {"op":"call","id":"main","fn":"print","args":[
   {"op":"call","fn":"total","args":[
     {"op":"list","items":[{"op":"literal","value":10},{"op":"literal","value":20},{"op":"literal","value":30}]},
     {"op":"literal","value":1.08}]}]}]
```

## Example 3 — dict manipulation (index targets, method calls, unpacking)

```python
counts = {}
for w in "the quick the lazy the dog".split(" "):
    if w in counts:
        counts[w] = counts[w] + 1
    else:
        counts[w] = 1
for word, n in sorted(counts.items()):
    print(word, n)
```

```json
[{"op":"assign","id":"seed","target":{"op":"var","name":"counts"},"value":{"op":"dict","pairs":[]}},
 {"op":"for","id":"scan","var":"w",
  "iter":{"op":"call","fn":{"op":"attr","name":"split","obj":{"op":"literal","value":"the quick the lazy the dog"}},
          "args":[{"op":"literal","value":" "}]},
  "body":[
    {"op":"if","id":"seen",
     "test":{"op":"compare","fn":"in","left":{"op":"var","name":"w"},"right":{"op":"var","name":"counts"}},
     "then":[{"op":"assign","id":"bump",
       "target":{"op":"index","obj":{"op":"var","name":"counts"},"key":{"op":"var","name":"w"}},
       "value":{"op":"binop","fn":"+","left":{"op":"index","obj":{"op":"var","name":"counts"},"key":{"op":"var","name":"w"}},"right":{"op":"literal","value":1}}}],
     "else":[{"op":"assign","id":"first",
       "target":{"op":"index","obj":{"op":"var","name":"counts"},"key":{"op":"var","name":"w"}},
       "value":{"op":"literal","value":1}}]}]},
 {"op":"for","id":"report","var":["word","n"],
  "iter":{"op":"call","fn":"sorted","args":[{"op":"call","fn":{"op":"attr","name":"items","obj":{"op":"var","name":"counts"}}}]},
  "body":[{"op":"call","id":"line","fn":"print","args":[{"op":"var","name":"word"},{"op":"var","name":"n"}]}]}]
```

## Editing, worked through

To change the Buzz divisor in example 1 from 5 to 7, do not re-emit the
program. Find the node, then swap it:

```
$ python3 show.py prog.json --ids     # see the source with ids attached
$ python3 edit.py prog.json ids       # or just the id tree
$ python3 edit.py prog.json get t5    # inspect the branch
$ python3 edit.py prog.json replace t5 '{"op":"if","test":{"op":"compare","fn":"==","left":{"op":"binop","fn":"%","left":{"op":"var","name":"i"},"right":{"op":"literal","value":7}},"right":{"op":"literal","value":0}},"then":[{"op":"call","fn":"print","args":[{"op":"literal","value":"Buzz"}]}],"else":[{"op":"call","fn":"print","args":[{"op":"var","name":"i"}]}]}'
```

Cheaper still: if the literal itself has an id, replace just that node with
`{"op":"literal","value":7}`. Run `edit.py prog.json autoid` once and every
node becomes individually addressable.
