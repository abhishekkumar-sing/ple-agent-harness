import io
p = '/filesystem/_scratch/build_note.py'
s = io.open(p, encoding='utf-8').read()
n = 0

a = "a run of record on that grid \\u2014 simulated seconds reached, divided by wall clock consumed, and multiply that rate into the physical duration the production case has to cover"
b = "You establish the rate from a run of record on that grid \\u2014 simulated seconds reached, divided by wall clock consumed \\u2014 and you multiply that rate into the physical duration the production case has to cover"
if s.count(a) == 1:
    s = s.replace(a, b); n += 1
else:
    # find the actual form in the file
    import re
    for m in re.finditer(r'simulated seconds reached[^\']{0,160}', s):
        print('FOUND:', m.group(0)[:200])

# make the label prescription explicit
a2 = "'projected solver wall clock'"
if s.count(a2) >= 1:
    s = s.replace(a2, "'projected solver wall clock, linear in simulated time, rate taken from the fine-grid study run of record'")
    n += 1

# exact revD quote casing
a3 = 'asked only that we "pick it up whenever convenient"'
if s.count(a3) == 1:
    s = s.replace(a3, 'asked only that we "Pick it up whenever convenient \\u2014 no rush on your end."'); n += 1
a4 = 'direction to "treat 270 deg as net-new scope on top of the signed SOW"'
if s.count(a4) == 1:
    s = s.replace(a4, 'direction to "Treat 270 deg as net-new scope on top of the signed SOW"'); n += 1

io.open(p, 'w', encoding='utf-8').write(s)
print('patched', n)
