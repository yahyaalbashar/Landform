# Benchmark: is a JSON AST actually cheaper?

Three tasks — **fizzbuzz**, a **function** (`total(items, rate)`), and a
**dict manipulation** (word count) — written twice: once as idiomatic
Python (`bench/py/`) and once as a treelang tree (`bench/json/`). Both
versions are executed and asserted to produce identical output before any
counting happens.

Regenerate everything with `python3 bench/measure.py`.

**On the token numbers.** There is no tokenizer library here, so
`tools/tokens.py` estimates: words of ≤6 letters cost 1 token, longer ones
1 per 4 characters; digit runs of ≤3 cost 1; punctuation costs 1 per 2
characters; a newline costs 1 and indentation 1 per 4 spaces. Expect ±20%
against a real BPE tokenizer, and expect the JSON side specifically to be
*over*-estimated by perhaps 10–25%, since a real tokenizer merges the
endlessly repeated `{"op":"` and `","` sequences harder than this
heuristic does. Every conclusion below survives that correction.

## 1. Emission cost

What it costs to write the program out for the first time.

| task | python | json (no ids) | vs py | json (all ids) | vs py |
|---|---|---|---|---|---|
| fizzbuzz | 70 | 453 | 6.5x | 655 | 9.4x |
| total | 56 | 340 | 6.1x | 499 | 8.9x |
| wordcount | 75 | 477 | 6.4x | 699 | 9.3x |

The tree costs **~6x** Python to emit, **~9x** once every node carries an
id. This overhead is per-node, so it does not amortise on bigger programs —
a 500-line program stays ~6x. This is the price of the format and there is
no way to argue it down.

## 2. Edit cost

One realistic edit per task. The Python side gets the *most favourable*
treatment available: a `str_replace` with the smallest anchor that is still
unique in the file. The treelang side is the literal `edit.py` argument
string.

| task | edit | py patch | tl patch | ratio | py rewrite | tl rewrite |
|---|---|---|---|---|---|---|
| fizzbuzz | raise the loop bound from 15 to 100 | 12 | 16 | 1.3x | 70 | 655 |
| total | add an empty-input guard at the top of the function | 20 | 76 | 3.8x | 68 | 572 |
| wordcount | lower-case the input before splitting it | 13 | 47 | 3.6x | 78 | 724 |

Editing a single `literal` node is nearly free (16 tokens) and competitive
with Python. Anything that inserts a *statement* costs 3–4x more than the
Python patch, because the whole subtree has to be spelled out in JSON —
`if items == []: return 0` is 20 tokens of Python and 76 tokens of tree.

So: **the "cheaper edits" premise does not hold against a well-aimed
`str_replace`.** It holds only against re-emitting the file, which is where
the interesting comparison actually is.

## 3. Cost to read the program

You cannot patch what you cannot see, and this is where the raw-JSON number
stops mattering: nobody — human or model — needs to read the tree.
`show.py --ids` renders it as Python source with the ids attached, which is
all you need to pick an edit target.

| task | python source | show.py --ids | vs py | raw json | vs py |
|---|---|---|---|---|---|
| fizzbuzz | 70 | 140 | 2.0x | 655 | 9.4x |
| total | 56 | 85 | 1.5x | 499 | 8.9x |
| wordcount | 75 | 109 | 1.5x | 699 | 9.3x |

**1.5–2.0x, not 9x.** The fat representation stays on disk.

## 4. Whole-session cost

Emit once, then make N edits, under three workflows.

| task × edits | py, rewrite each time | py, ideal patch | treelang, id edit |
|---|---|---|---|
| fizzbuzz ×1 | 140 | 82 | 671 |
| fizzbuzz ×3 | 280 | 106 | 703 |
| fizzbuzz ×10 | 770 | 190 | 815 |
| total ×1 | 124 | 76 | 575 |
| total ×3 | 260 | 116 | 727 |
| total ×10 | 736 | 256 | 1259 |
| wordcount ×1 | 153 | 88 | 746 |
| wordcount ×3 | 309 | 114 | 840 |
| wordcount ×10 | 855 | 205 | 1169 |

Crossover against *rewrite-the-file* editing: **~11 edits** for fizzbuzz,
**~21** for wordcount, and **never** for `total`, whose edit happened to be
a statement insertion where the tree patch is more expensive per edit than
a full Python rewrite is amortised. Against *ideal patching*, treelang
never crosses over at this scale.

## Verdict

Measured honestly, on these three small programs:

- **"No syntax errors possible" — confirmed, and it is structural.** A tree
  is either valid JSON matching the schema or it is rejected by
  `run.py --check` before it runs and by `edit.py` before it is saved. There
  is no unbalanced-paren, wrong-indent, or dangling-`else` failure mode,
  and no anchor that silently matches the wrong line. Typos are caught too:
  `"nmae"` is an unknown-field error, not a mystery at runtime.
- **"Cheaper edits" — not confirmed on tokens.** ~6x to emit, and edits
  that are competitive only when they swap a leaf. The format pays for
  itself against rewrite-based workflows after ~10–20 edits to the same
  program, and does not beat a good `str_replace` at all.

What the format really buys is not tokens, it is **addressability**: `t15`
names the same branch no matter how the file is reformatted, an edit either
applies to that node or fails loudly, and the result is verified before it
is written. That is worth having where edits are frequent, automated, and
unsupervised. It is not worth having to save tokens.

Caveats worth stating: three tiny programs, one edit each, an estimated
tokenizer, and edits chosen by the same person who wrote the format. A
fairer follow-up would be a few hundred edits over a program of a few
hundred nodes, with the Python baseline patched by a model rather than by
hand.
