import io
p = '/filesystem/_scratch/build_note.py'
s = io.open(p, encoding='utf-8').read()

old = """ ['13', ['Domain top of the production mesh z = 40 m vs the study grids z = 60 m; declared on CO-002', 'Fire std Appendix A (top \u2265 3 \u00d7 Heskestad height)'],
  'ACCEPTED deviation, consequential', 'Meets the Appendix A minimum (3 \u00d7 11.5 m = 34.5 m), but it puts the verified and the production configurations at different heights; see \u00a75.6 and the cost consequence in \u00a76.5.'],"""
assert s.count(old) == 1, ('count', s.count(old))

new = """ ['13', ['Domain top of the production mesh z = 40 m above the floor; all three study grids were built at z = 60 m. Scoping memo \u00a75.1 records a still-air Heskestad flame height of 11.5 m for this source, against the 40 m outlet',
   'Fire std rev4 \u00a77 \u2014 a case is validated for the physical regime and the boundary conditions under which it was verified'],
  'ACCEPTED deviation, consequential',
  'Conforming as a domain size, and the 28.5 m of clearance between the 11.5 m flame height and the 40 m outlet is recorded here; but it is a change of outer boundary condition relative to the verified 60 m configuration, so the \u00a75.2 resolution evidence does not strictly bind the production mesh \u2014 see \u00a75.4 and the cost consequence in \u00a76.3.'],"""
s = s.replace(old, new)

# and remove the "55 m upwind / 2.2 m wall" phrasing if still present anywhere
io.open(p, 'w', encoding='utf-8').write(s)
print('row 13 patched ok')
