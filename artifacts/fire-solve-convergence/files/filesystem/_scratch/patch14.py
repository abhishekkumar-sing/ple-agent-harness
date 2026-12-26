import io
p = '/filesystem/_scratch/build_note.py'
s = io.open(p, encoding='utf-8').read()
n = 0

a = " ['Domain', 'x, y = \u221260 m to +60 m; z = 0 m to 40 m (top height is a recorded deviation, CO-002; the verified study grids used 60 m)'],"
b = " ['Domain', 'x, y = \u221260 m to +60 m; z = 0 m to 40 m (top height recorded in the meshing log; the verified study grids used z = 60 m)'],"
assert s.count(a) == 1, 'a'; s = s.replace(a, b); n += 1

a2 = ("bullet('It also moves with scope. If CO-002\\'s mesh rebuild at the 60 m top is executed, or if revD is executed under a change order, "
      "the mesh changes and with it the rate; both would require a new run of record before any figure is reissued. Neither is covered by this disposition.')")
b2 = ("bullet('It also moves with scope, and two scope items already sit against it. CO-002 (approved and executed 10/09/2025; 30 h; $6,750) "
      "is a mesh-refinement pass at the 240\u00b0/8 m/s and 270\u00b0/8 m/s cases. A refined mesh on two of the six cases breaks the fixed-mesh premise "
      "of conditions 1 and 2 for those two cases: they will need their own run of record before any figure is attached to them, and the 26 h 49 m "
      "matrix total above assumes one common grid across all six. If revD is executed under a change order the same thing happens to all six, since "
      "the mesh changes and with it the rate. Neither re-basing is covered by this disposition.')")
assert s.count(a2) == 1, 'a2'; s = s.replace(a2, b2); n += 1

a3 = ("Condition 2 is met in spacing and failed in grid identity.'],")
b3 = ("Condition 2 is met in spacing and failed in grid identity. CO-002 additionally refines the mesh for the 240\u00b0/8 m/s and 270\u00b0/8 m/s cases, "
      "so those two will not even share the study grid.'],")
assert s.count(a3) == 1, 'a3'; s = s.replace(a3, b3); n += 1

io.open(p, 'w', encoding='utf-8').write(s)
print('patched', n)
