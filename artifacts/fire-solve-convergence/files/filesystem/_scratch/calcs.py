import math
out=[]
def p(s=''):
    out.append(str(s)); print(s)

D=3.0; g=9.81
f_exp=1.5*D**-0.5
T_exp=1/f_exp
p(f"f_expected = 1.5*{D}^-0.5 = {f_exp:.6f} Hz -> {f_exp:.2f} Hz")
p(f"T_expected = 1/f = {T_exp:.6f} s -> {T_exp:.2f} s")
T_run=1.15; f_run=1/T_run
p(f"run showed T = {T_run:.2f} s ; implied f = {f_run:.6f} Hz -> {f_run:.2f} Hz")
dT=(T_exp-T_run)/T_exp*100; df=(f_run-f_exp)/f_exp*100
p(f"period difference = ({T_exp:.6f}-{T_run:.2f})/{T_exp:.6f} = {dT:.4f}%  (run SHORT by {dT:.2f}%)")
p(f"frequency difference = {df:.4f}% (run HIGH by {df:.2f}%)")
p(f"vs standard's printed 0.87 Hz / 1.15 s : 0.00%")
p("")
# write interval
n=25
wi_exact=T_exp/n
p(f"samples/period required >= {n}; exact bound = T/{n} = {wi_exact:.6f} s")
for w in (0.0462,0.0461,0.0460,0.0459):
    p(f"   writeInterval {w:.4f} s -> {T_exp/w:.4f} samples/period  {'OK' if T_exp/w>=25 else 'FAIL'}")
wi=0.0460
p(f"CHOSEN writeInterval = {wi:.4f} s (25.10 samples/period on unrounded T; 25.00 on printed 1.15 s)")
p(f"   with 0.0461 s -> {T_exp/0.0461:.2f} samples/period but on the printed 1.15 s -> {1.15/0.0461:.2f} (<25, fails)")
p("")
# end time
per20=20*T_exp
p(f"20 puffing periods = {per20:.6f} s")
for e in (23.09,23.10,23.00):
    p(f"   endTime {e:.2f} s -> {e/T_exp:.4f} complete periods {'OK' if e/T_exp>=20 else 'FAIL'}")
win=23.10; startup=8.00; endT=win+startup
p(f"productive window = {win:.2f} s ; recorded startup clearance = {startup:.2f} s (three-grid study fine-grid note)")
p(f"AUTHORIZED endTime (cold start, startTime 0 s) = {endT:.2f} s ; post-clearance window = {win:.2f} s = {win/T_exp:.2f} periods")
p(f"write steps at {win/1:.4f}: total floor({endT}/{wi}) = {math.floor(endT/wi)} ; in productive window = {math.floor(win/wi)}")
p(f"simulated seconds reached / period = {endT/T_exp:.2f}")
p("")
# cost
sim_rec=40.00; wc_rec=5+45/60  # hours
rate_h=wc_rec/sim_rec; rate_min=rate_h*60
p(f"run of record (fine LES grid): {sim_rec:.2f} s simulated in {wc_rec:.4f} h = 5 h 45 m")
p(f"rate = {rate_h:.6f} h/s = {rate_min:.4f} min/s ; inverse = {sim_rec/wc_rec:.4f} simulated s per wall-clock h")
for name,e in (("authorized case (31.10 s)",endT),("window only (23.10 s)",win)):
    m=e*rate_min; p(f"{name}: {e:.2f} s x {rate_min:.4f} min/s = {m:.4f} min = {m//60:.0f} h {m%60:.2f} m -> {int(m//60)} h {int(round(m%60)):02d} m")
    tot=6*m; p(f"   six cases (SOW 3.1): {tot:.4f} min = {tot/60:.4f} h -> {int(tot//60)} h {int(round(tot%60)):02d} m")
p(f"8 cases if 270deg pair treated as net-new on top of six: {8*endT*rate_min:.1f} min -> {int(8*endT*rate_min//60)} h {int(round(8*endT*rate_min%60)):02d} m")
# attempt 3
a3_min=6*60+41; a3_s=24060.4
p(f"attempt 3: ExecutionTime {a3_s:.1f} s = {a3_s/3600:.4f} h = {a3_s/60:.2f} min ; SLURM 6h41m00s = {a3_min} min")
p(f"ratio to one authorized case = {a3_min/(endT*rate_min):.4f} ; to window-only case = {a3_min/(win*rate_min):.4f}")
p(f"attempt3 as share of six-case matrix = {a3_min/(6*endT*rate_min)*100:.2f}%")
p(f"401 min at authorized rate buys {a3_min/rate_min:.2f} simulated s = {a3_min/rate_min/T_exp:.2f} periods = {a3_min/(endT*rate_min):.2f} authorized cases")
p(f"CPU: 424.3 user CPU-hours; 64 cores x {a3_s/3600:.4f} h = {64*a3_s/3600:.1f} core-hours; node-hours = {a3_s/3600*64/16:.2f}")
p(f"fine-grid equivalent core-hours for one authorized case if run at 64 cores: {64*endT*rate_min/60:.1f} (perfect scaling, not established)")
p(f"if scheduled at 192 cores (3x attempt-3 allocation), naive inverse-core scaling of a 64-core wall clock: /3")
p("")
# courant
dt_mean=2.2e-3; comax=0.90; comean=0.47; dt_del=0.01
p(f"run of record mean dt = {dt_mean:.1e} s ; max Co {comax:.2f} ; mean Co {comean:.2f}")
p(f"steps per simulated second at run of record = {1/dt_mean:.1f} ; at delivered fixed dt 0.01 s = {1/dt_del:.0f} (ratio {(dt_del/dt_mean):.3f})")
p(f"delivered fixed deltaT 0.01 s => Co scales x{dt_del/dt_mean:.3f}: max Co {comax*dt_del/dt_mean:.2f}, mean Co {comean*dt_del/dt_mean:.2f} vs cap {comax}")
p(f"margin to cap at mean: cap/mean = {comax/comean:.2f}x ; headroom {100*(1-comean/comax):.1f}%")
p(f"maxDeltaT ceiling 0.0100 s is {dt_del/dt_mean:.2f}x the measured mean dt -> ceiling not active; Courant binds")
p(f"delivered endTime 2000 (s) at {rate_min:.4f} min/s = {2000*rate_min:.0f} min = {2000*rate_min/60:.2f} h per case; x6 = {2000*rate_min/60/24:.1f} days")
p(f"delivered writeInterval: writeControl timeStep 100 x dt 0.01 s = {100*dt_del:.2f} s between writes = {100*dt_del/T_exp:.2f} periods/sample -> {T_exp/(100*dt_del):.3f} samples per period (needs 25)")
p(f"Delivered block writes: 2000/0.01/100 = {2000*dt_del/100:.0f} write steps")
p("")
# Fr
for u in (5,8,12):
    p(f"Fr({u} m/s) = {u}/sqrt(9.81*3.0 m) = {u/math.sqrt(g*D):.4f}")
p(f"plateau band 3.24e-04 to 7.83e-04 vs loosened tol 1e-4 -> {3.24e-4/1e-4:.2f}x to {7.83e-4/1e-4:.2f}x ; vs original 1e-5 -> {3.24e-4/1e-5:.1f}x to {7.83e-4/1e-5:.1f}x")
p(f"cells: production 11,214,862 vs study fine 11,196,000 -> +{11214862-11196000} = +{(11214862/11196000-1)*100:.3f}%")
p(f"meshing 3 h 12 m 12 s = {(3+12/60+12/3600):.4f} h at 32 cores = {(3+12/60+12/3600)*32:.1f} core-hours (excluded from solver wall clock)")
p(f"queue-wait variant (Ellsworth: roughly doubles) -> per authorized case {2*endT*rate_min:.1f} min elapsed = {int(2*endT*rate_min//60)} h {int(round(2*endT*rate_min%60)):02d} m")
open('/filesystem/_scratch/calcs.txt','w').write('\n'.join(out))
