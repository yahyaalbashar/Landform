def total(items, rate):
    out = 0
    for x in items:
        out = out + x * rate
    return round(out, 2)


print(total([10, 20, 30], 1.08))
