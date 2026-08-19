#!/usr/bin/env python3
"""A rough offline token estimator (no tokenizer library, no network).

    python3 tools/tokens.py file [file ...]
    echo '...' | python3 tools/tokens.py -

Heuristic, tuned for source code and JSON, within roughly +/-20% of a real
BPE tokenizer:
  * a word of <= 6 letters is one token, longer words one per 4 characters
  * a run of <= 3 digits is one token, longer runs one per 3 characters
  * a run of punctuation is one token per 2 characters (BPE merges pairs
    such as '{"' and '":' constantly in JSON)
  * a newline is one token; indentation is one token per 4 spaces; a single
    space between words is free (it merges into the following token)
Character counts, which are exact, are reported alongside.
"""

import math
import re
import sys

CHUNK = re.compile(r"[A-Za-z_]+|[0-9]+|\s+|[^\sA-Za-z0-9_]+")


def estimate(text):
    """Estimated token count for a piece of text."""
    total = 0
    for chunk in CHUNK.findall(text):
        head = chunk[0]
        if head.isspace():
            total += chunk.count("\n")
            spaces = len(chunk) - chunk.count("\n")
            if spaces > 1:
                total += math.ceil(spaces / 4)
        elif head.isdigit():
            total += 1 if len(chunk) <= 3 else math.ceil(len(chunk) / 3)
        elif head.isalpha() or head == "_":
            total += 1 if len(chunk) <= 6 else math.ceil(len(chunk) / 4)
        else:
            total += math.ceil(len(chunk) / 2)
    return total


def main(argv):
    if not argv:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    for path in argv:
        text = sys.stdin.read() if path == "-" else \
            open(path, encoding="utf-8").read()
        print(f"{estimate(text):>6} tokens  {len(text):>6} chars  {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
