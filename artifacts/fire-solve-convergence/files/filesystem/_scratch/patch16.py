import io
p = '/filesystem/_scratch/build_note.py'
s = io.open(p, encoding='utf-8').read()
n = 0

# ---- 1. row 12: correct the parapet figure and drop the unsupported client quote ----
a = "['12', ['Geometry: mesh built from OAS-WUI-01_revC.FCStd (of record); client issued revD on 10/09/2025 (+145 mm parapet) as \"not a change in scope of analysis\"', 'Fire std \u00a77; SOW \u00a77/\u00a78'],"
assert s.count(a) == 1, 'a'
b = ("['12', ['Geometry: the mesh was built from OAS-WUI-01_revC.FCStd, the geometry of record. The client issued revD on 10/09/2025 16:12 adding "
     "a continuous hollow parapet of 610 mm with a 50 mm coping cap and a 25 mm drip overhang, bringing total height from 2745 mm to 3355 mm, and "
     "asked only that we \"pick it up whenever convenient\" \u2014 no change order was raised', "
     "'Fire std rev4 \u00a77; SOW \u00a77 (out-of-scope list) and \u00a78 (change orders)'],"
    )
s = s.replace(a, b); n += 1

# ---- 2. row 12 action: keep revC statement, tie the cost query to the executed-CO record ----
a2 = ("'revC stands until an executed change order supersedes it (change order log holds CO-001 and CO-002 only). Run 1 executes on revC. "
      "A revD re-mesh is a new mesh and needs its own \u00a75 verification; the client\\'s cost query must not be answered on borrowed validation.'")
assert s.count(a2) == 1, 'a2'
b2 = ("'revC stands until a change order is executed (the change order log holds CO-001 and CO-002 only, neither of which covers geometry). "
      "Run 1 executes on revC. A revD re-mesh is a new geometry and a new mesh: it needs its own \u00a75 verification and its own run of record "
      "before any figure is quoted against it, and the client\\'s cost query must not be answered on borrowed validation.'")
s = s.replace(a2, b2); n += 1

# ---- 3. 6.3 row 3: remove the unsupported 'three transient cases' framing ----
a3 = ("'Six (6) cases per SOW \u00a73.1 and Exhibit A. The \"three transient cases\" framing in the delivered case archive and the 270\u00b0 "
      "\"addition\" in the client\\'s 10/09 direction are both set aside; 270\u00b0 is already procured by 3.1-D/E/F, and CO-002 names two of the six "
      "cases for a mesh pass, not a reduction in count.'")
assert s.count(a3) == 1, 'a3'
b3 = ("'Six (6) cases per SOW \u00a73.1 and Exhibit A, and six in the firm\\'s own records (Phase 1 report rev B carries the boundary-condition "
      "summary for \"each of the six SOW \u00a73.1 wildfire cases (240\u00b0/270\u00b0 \u00d7 5, 8, 12 m/s at 20 ft)\"). The client\\'s 10/09/2025 "
      "direction to \"treat 270 deg as net-new scope on top of the signed SOW\" is set aside on the count: 270\u00b0 is already procured by "
      "3.1-D/E/F. CO-002 names two of the six cases for a mesh pass, not a reduction in count. The multiplier stays at six.'")
s = s.replace(a3, b3); n += 1
io.open(p, 'w', encoding='utf-8').write(s)
print('patched', n)
