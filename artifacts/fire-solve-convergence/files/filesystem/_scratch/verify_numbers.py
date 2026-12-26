"""Independent re-verification of every headline number printed in the disposition."""
import math, re, io

ok = []
bad = []
def chk(name, got, want, tol=0.0):
    good = (abs(got - want) <= tol) if tol else (round(got, 6) == round(want, 6))
    (ok if good else bad).append('%-46s got %.6g want %.6g' % (name, got, want))

D = 3.0
f = 1.5 * D ** -0.5
chk('expected frequency Hz', f, 0.8660254, 1e-6)
chk('period s', 1 / f, 1.1547005, 1e-6)
chk('printed freq 2dp', round(f, 2), 0.87)
chk('printed period 2dp', round(1 / f, 2), 1.15)
chk('dev vs printed period %', 100 * (1.1547005 - 1.15) / 1.1547005, 0.407125, 1e-4)
chk('dev vs printed freq %', 100 * (0.87 - f) / f, 0.407506, 1e-4)

# write interval / end time
chk('T/25 s', (1 / f) / 25, 0.04618802, 1e-8)
chk('samples/period at 0.0460 (unrounded T)', (1 / f) / 0.0460, 25.10218, 1e-4)
chk('samples/period at 0.0460 (printed T)', 1.15 / 0.0460, 25.0, 1e-9)
chk('samples/period at 0.0462', (1 / f) / 0.0462, 24.99351, 1e-4)
chk('20 periods s', 20 / f, 23.094010, 1e-5)
chk('periods in 23.10 s', 23.10 * f, 20.00517, 1e-4)
chk('periods in 23.09 s', 23.09 * f, 19.99650, 1e-4)
chk('endTime s', 8.00 + 23.10, 31.10)
chk('periods covered by 31.10 s', 31.10 * f, 26.93357, 1e-4)
chk('periods reported vs printed T', 31.10 / 1.15, 27.0435, 1e-3)
chk('write steps total', math.floor(31.10 / 0.0460), 676)
chk('write steps in window', math.floor((31.10 - 8.00) / 0.0460), 502)
chk('approx steps at dt 2.2e-3', 31.10 / 2.2e-3, 14136.36, 1e-1)

# rate of record
rate_min = 345.0 / 40.0
chk('rate min per simulated s', rate_min, 8.625)
chk('rate h per simulated s', rate_min / 60, 0.143750, 1e-6)
chk('simulated s per wall-clock h', 60 / rate_min, 6.956522, 1e-5)
one = 31.10 * rate_min
chk('one case min', one, 268.2375, 1e-4)
chk('one case h', one / 60, 4.470625, 1e-6)
six = one * 6
chk('six cases min', six, 1609.425, 1e-3)
chk('six cases h', six / 60, 26.82375, 1e-6)
floor = 23.10 * rate_min
chk('floor case min', floor, 199.2375, 1e-4)
chk('floor 6 cases h', floor * 6 / 60, 19.92375, 1e-6)
eight = one * 8
chk('8-case variant h', eight / 60, 35.765, 1e-3)
chk('doubled case min', 2 * one, 536.475, 1e-3)

# attempt 3
chk('attempt3 min', 24060.4 / 60, 401.0067, 1e-3)
chk('attempt3 ratio to one case', (24060.4 / 60) / one, 1.495, 1e-3)
chk('attempt3 pct of matrix', 100 * (24060.4 / 60) / six, 24.916, 1e-2)
chk('attempt3 x run of record', (24060.4 / 60) / 345.0, 1.162, 1e-2)
chk('simulated s implied at authorized rate', (24060.4 / 60) / rate_min, 46.4935, 1e-3)
chk('periods implied', 46.4935 * f, 40.2643, 1e-3)
chk('authorized case core-hours at 64', one / 60 * 64, 286.12, 1e-1)
chk('attempt3 core-hours (SLURM summary)', 427.7, 427.7)
chk('attempt3 CPU-hours (SLURM summary)', 424.3, 424.3)

# courant / dt
chk('steps per simulated s at mean dt', 1 / 2.2e-3, 454.545, 1e-2)
chk('maxDeltaT over measured dt', 0.01 / 2.2e-3, 4.545455, 1e-4)
chk('headroom mean Co to cap', 0.9 / 0.47, 1.914894, 1e-4)
chk('wall clock per step s', (345 * 60) / (40.0 / 2.2e-3), 1.141875, 1e-4)
chk('delivered dt Co mean', 0.01 / 2.2e-3 * 0.47, 2.136364, 1e-4)
chk('delivered dt Co max', 0.01 / 2.2e-3 * 0.90, 4.090909, 1e-4)
chk('delivered write spacing / period', 1.00 / (1 / f), 1.152, 1e-6)
chk('delivered write spacing ratio', 1.00 / ((1 / f) / 25), 21.70, 1e-1)
chk('2000 s case wall clock h', 2000 * rate_min / 60, 287.5)
chk('2000 s over authorized', 2000 / 31.10, 64.3087, 1e-3)
chk('halved dt case h', one / 60 * 2, 8.94, 1e-2)
chk('halved dt matrix h', six / 60 * 2, 53.65, 1e-2)

# froude
gD = math.sqrt(9.81 * 3.0)
chk('sqrt(gD) m/s', gD, 5.424942, 1e-5)
for u, want in ((5, 0.921670), (8, 1.474673), (12, 2.212009)):
    chk('Fr at %d m/s' % u, u / gD, want, 1e-5)

# meshes
prod = 9872108 + 582214 + 212486 + 460872 + 87182
chk('production cell total', prod, 11214862)
chk('delta vs study fine %', 100 * (prod - 11196000) / 11196000, 0.168468, 1e-4)
chk('D*/dx fine', 3.76 / 0.5, 7.52)
chk('D*/dx medium', 3.76 / 0.7, 5.371429, 1e-5)
chk('D*/dx coarse', 3.76 / 1.0, 3.76)
chk('u* m/s', 0.41 * 8.0 / math.log(6.1 / 0.03), 0.617107, 1e-5)
chk('U(2 m) m/s', (0.41 * 8.0 / math.log(6.1 / 0.03)) / 0.41 * math.log(2.03 / 0.03), 6.320921, 1e-3)
chk('U(8 m) m/s', (0.41 * 8.0 / math.log(6.1 / 0.03)) / 0.41 * math.log(8.03 / 0.03), 8.414041, 1e-3)
chk('profile rise 2->8 m %', 100 * (8.414041 - 6.320921) / 6.320921, 33.1144, 1e-3)
chk('Uy required at 2 m (240deg)', -0.866 * 6.320921, -5.473, 1e-2)
chk('Uy required at 2 m at Uref', -0.866 * 8.0, -6.928, 1e-2)
chk('probe3 vs Uref %', 100 * 7.98 / 8.0, 99.75, 1e-6)
chk('probe4 drop vs probe3 %', 100 * (7.74 - 7.98) / 7.98, -3.0075, 1e-3)

# residuals
chk('Ux bottom/tol ratio', 3.42e-4 / 1e-4, 3.42, 1e-9)
chk('p bottom/tol ratio', 2.02e-5 / 1e-5, 2.02, 1e-9)
chk('Ux top/tol', 7.83e-4 / 1e-4, 7.83, 1e-9)
chk('p top/tol', 2.86e-5 / 1e-5, 2.86, 1e-9)
chk('Ux vs original tol 1e-5', 3.24e-4 / 1e-5, 32.4, 1e-9)

print('PASS %d' % len(ok))
for x in ok: print('  ok ', x)
print('FAIL %d' % len(bad))
for x in bad: print('  XX ', x)
