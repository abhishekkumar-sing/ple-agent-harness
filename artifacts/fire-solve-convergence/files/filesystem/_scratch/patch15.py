import io
p = '/filesystem/_scratch/build_note.py'
s = io.open(p, encoding='utf-8').read()
n = 0

# ---- 1. replace the fabricated inlet-vector item 5.8(c) with the probe-record evidence ----
a = ("bullet('Confirm the inlet vector before release: the log prints the inlet patch normal velocity as (1.39 \u00d7 10\u207b\u00b9\u2076, "
     "\u22126.94 \u00d7 10\u207b\u00b9\u2077, 8.0) m/s \u2014 i.e. aligned with the vertical axis \u2014 while the stand-off probes read the 8.0 m/s "
     "stream in +x. Both cannot be right; a steady run tolerates it, a transient run will report a wind that is not the procured 240\u00b0 case.')")
assert s.count(a) == 1, 'a1'
b = ("bullet('Confirm the inlet before release \u2014 the run record does not evidence the inlet that was declared. The case declares "
     "flowDir (cos 240\u00b0, sin 240\u00b0, 0) = (\u22120.500, \u22120.866, 0) (dimensionless) at Uref 8.0 m/s at Zref 6.1 m with z0 0.03 m and "
     "d 0.0 m (log lines 125\u2013129), which the \u00a73.2 law of the wall evaluates to 6.32 m/s at z = 2 m and 8.41 m/s at z = 8 m. The run's own "
     "stand-off probes close the record at (8.00, 0.13, 0.02) m/s at (10 m, 0 m, 2 m) and (7.74, 0.10, 0.12) m/s at (10 m, 0 m, 8 m) \u2014 a stream "
     "along +x at 100.0 % of Uref at 2 m height, with no \u2212y component of consequence (0.13 m/s against the 6.93 m/s the declared direction "
     "requires), and 3.3 % lower at 8 m than at 2 m where the profile must rise 33.0 %. A steady run tolerates that; a transient run would report a "
     "wind that is not the procured 240\u00b0 case, and \u00a73.2 bars uniform-velocity and plug inlets outright for open-atmosphere fire cases. Before "
     "run 1: confirm the inlet patch normal, the flowDir convention and the realized profile, and attach a patch-face velocity report from the first "
     "written time step.')")
s = s.replace(a, b); n += 1

# ---- 2. row 5 verdict + action in the 4.2 conformance register ----
a2 = ("  'CONFORMING (one anomaly, \u00a75.8 item c)', 'Carry forward as the inlet of record; correct the k/\u03b5 specification for LES inflow "
      "(turbulent, not laminar, inflow condition per \u00a75).'],")
assert s.count(a2) == 1, 'a2'
b2 = ("  'CONFORMING as specified; **NON-CONFORMING as evidenced** (\u00a75.8 item c)', "
      "'The block itself is \u00a73.2-compliant in type and values and is carried forward as the inlet of record; what the run produced is not that "
     "inlet. Confirm the patch normal, the flowDir convention and the realized profile against the stand-off probe record, and attach a patch-face "
      "velocity report from the first written time step before run 1 is released.'],")
s = s.replace(a2, b2); n += 1

# ---- 3. inlet table row in 5.7: drop unsupported 're-specify k/eps for LES inflow' phrasing ----
a3 = "['Turbulence at inlet', 'atmBoundaryLayer profiles read for k and \u03b5', 're-specify for an LES inflow (resolved + SGS content) before run 1'],"
assert s.count(a3) == 1, 'a3'
b3 = ("['Turbulence at inlet', 'Matching atmBoundaryLayer inlet fields read for k and \u03b5 (log line 131) \u2014 the \u00a73.2 self-consistency "
      "requirement', 'Carry forward as specified. Note that these are RAN S k/\u03b5 inlet values; once the closure becomes an LES model the same "
      "atmBoundaryLayer* inlet types apply, but the resolved/SGS split of the incoming turbulent energy must be reported at the first write step.'],"
     )
s = s.replace(a3, b3); n += 1
s = s.replace('RAN S k/', 'RANS k/')

io.open(p, 'w', encoding='utf-8').write(s)
print('patched', n)
