counts = {}
for w in "the quick the lazy the dog".split(" "):
    if w in counts:
        counts[w] = counts[w] + 1
    else:
        counts[w] = 1
for word, n in sorted(counts.items()):
    print(word, n)
