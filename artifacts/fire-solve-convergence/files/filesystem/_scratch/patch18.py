import io
p = '/filesystem/_scratch/build_note.py'
s = io.open(p, encoding='utf-8').read()
n = 0

a = " ['Frequency, against the unrounded correlation', '0.866025 Hz (0.87 Hz reported)', '0.87 Hz (1 / 1.15 s = 0.869565 Hz)', '0.41 % high'],"
assert s.count(a) == 1, 'a'
b = (" ['Frequency, against the unrounded correlation', '0.866025 Hz (0.87 Hz reported)', '0.87 Hz, i.e. 0.869565 Hz implied by the reported "
     "1.15 s period', '0.41 % high  [(0.869565 \u2212 0.866025) / 0.866025); 0.46 % on the log\\'s literal 0.87 Hz'],"
    )
s = s.replace(a, b); n += 1

a2 = "      (' (period basis, against the unrounded correlation). The plateau frequency itself is not a separate measurement: the log reports one quantity, a cycle period, and the frequency quoted above is its reciprocal.', False, False)],"
assert s.count(a2) == 1, 'a2'
b2 = ("      (' (period basis, against the unrounded correlation), and the same 0.41 % for the frequency that period implies; 0.46 % if the log\\'s "
      "literal 0.87 Hz is used instead. The plateau frequency is not a separate measurement: the log reports one quantity, a cycle period, and the "
      "frequency quoted above is its reciprocal. Both percentages are quoted to two decimals, and the difference between them is entirely the "
      "rounding of the reported figure, not a difference in the flow.', False, False)],")
s = s.replace(a2, b2); n += 1

io.open(p, 'w', encoding='utf-8').write(s)
print('patched', n)
