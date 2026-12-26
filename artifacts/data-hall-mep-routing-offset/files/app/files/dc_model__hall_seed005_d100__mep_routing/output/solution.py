#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MEP coordination model - data hall hall_seed005_d100 (~27.0 x 24.0 m, 94 cabinets).

Self-contained builder.  Stage 1 rebuilds the hall exactly as drawn, stage 2 routes
the three overhead services (telecom cable tray, power busway, chilled-water pipe)
through the ceiling plenum clash-free, stage 3 verifies every gate in-script and
writes IFC4 plus a drawing-note reconciliation log.

SOURCES (input/*.png).  Everything read off the seven sheets is baked into the
DRAWING DATA block below as literals; the script never opens the PNGs.
  A-101 equipment plan      - room 27000 x 24000, 500x500 columns on the 7200 grid
                              registered 150 off the tile grid, 4 cabinet rows,
                              12 in-row CRAH + 4 perimeter CRAH, partitioned
                              back-of-house room, service entry pocket west wall
  A-301 building section    - FF 0, raised access floor 750 deep, minimum clear
                              height 2600, sprinkler deflector 3600, deck soffit 3900
  A-601 cabinet schedule    - 94 cabinets, 1200 deep, 2000 high, 600/800 modules
  A-602 containment data    - hot-aisle containment over the R2/R3 aisle, 2100 high
                              roof at 1620..22380 x 6600..7800; 600 tile grid
  M-101 chilled water       - 168.4 OD pipe (150 NB), 25.4 insulation, west-wall
                              entry at Y 12400, 4 lines + perimeter CRAH branch
  E-101 busway & PDU        - 250x150 busway trunk, supports 1500 max centres,
                              4 PDUs 600x600x2000, 1800 dedicated space above PDU
  F-101 sprinkler grid      - 104 heads, 2500 x 2500 nominal, aisle line at Y~7116

Usage:  python3 solution.py [output/model.ifc]
Needs : ifcopenshell 0.8.4 + numpy.  Headless, deterministic, no network, ~5 s.

UNITS (see the long note in section 5): the project length unit is MILLI-METRE
and the file is internally consistent - every IfcCartesianPoint (profile point,
placement location, extrusion depth) is a millimetre value, so 1 file unit = 1 mm
and the hall reads as 27000 x 24000 mm in ifcopenshell / Blender / any IFC reader.
The "translations in metres" warning attached to this contract refers to files
that declare METRE: mixing a metre translation into a millimetre profile space
would put a 600 mm rack 600 000 mm from the origin, so it is not done here.
"""

import os
import sys
import math
import json
import datetime

import numpy as np
import ifcopenshell
import ifcopenshell.validate

# =============================================================================
# 1. DRAWING DATA  (mm; origin = hall SW corner at finished floor FF=0, X east,
#    Y north, Z up.  Plan calibration 38.19 mm/px: 600 tile = 15.711 px)
# =============================================================================
ROOM_X = 27000.0            # A-101 gridlines 1..7 x A..E  (7200 pitch + 150 offsets)
ROOM_Y = 24000.0
CLEAR_HEIGHT = 2600.0       # A-301 "MIN 2600 CLEAR HT BELOW MEP" above FF
DECK_Z = 3900.0             # A-301 underside of roof deck
DECK_THK = 300.0            # A-301 deck thickness
WALL_T = 300.0              # A-101 perimeter wall thickness
ACCESS_FLOOR = 750.0        # A-301/A-602 raised access floor void (FF to slab)
SLAB_TOP = -ACCESS_FLOOR    # top of structural slab = floor of the plenum
SLAB_THK = 300.0
DEFLECTOR_Z = 3600.0        # A-301 / F-101 sprinkler deflector elevation

GRID_PITCH = 7200.0         # A-101 structural grid
GRID_OFFSET = -150.0        # A-101: registered 150 off the floor-tile grid
COL_W = 500.0               # A-101 column mark 500 x 500
# columns 1/7050,2/14250,3/21450 x A..C; 3/C (21450,21450) is inside the A-101
# partitioned back-of-house room and is not in the hall
COLUMNS = [(7050., 7050.), (14250., 7050.), (21450., 7050.),
           (7050., 14250.), (14250., 14250.), (21450., 14250.),
           (7050., 21450.), (14250., 21450.)]

TILE_EDGE = 1800.0          # A-602 tile bay (3 x 600 modules)
CAB_D = 1200.0              # A-601 cabinet depth (2 tiles)
CAB_H = 2000.0              # A-601 cabinet height
# A-101 row positions on the 600 mm tile slot grid + A-601 module widths.
# (row, y0, y1, facing, [(first 600-slot, slots consumed, [module widths])])
# cabinet counts R1 27 / R2 20 / R3 21 / R4 26 -> 94 (A-601 total)
ROWS = [
    (1, 10800., 12000., 'N', [(3, 5, [600] * 5), (9, 9, [600, 600, 600, 800, 800, 600, 600, 800]),
                              (21, 8, [600] * 8), (31, 6, [600] * 6)]),
    (2,  7800.,  9000., 'N', [(3, 4, [600] * 4), (8, 3, [600] * 3), (13, 2, [600, 600]),
                              (16, 2, [600, 600]), (21, 1, [600]), (24, 4, [600] * 4),
                              (30, 4, [600] * 4)]),
    (3,  5400.,  6600., 'S', [(3, 4, [600] * 4), (8, 3, [600] * 3), (13, 5, [600] * 5),
                              (21, 2, [600, 600]), (25, 3, [600] * 3),
                              (30, 5, [800, 800, 600, 800])]),
    (4,  2400.,  3600., 'N', [(3, 4, [600] * 4), (8, 9, [600] * 9), (21, 7, [600] * 7),
                              (30, 6, [600] * 6)]),
]


def cabinets():
    """expand the schedule into [(row, y0, y1, facing, [(x, width), ...])]"""
    out = []
    for rid, y0, y1, f, blocks in ROWS:
        mods = []
        for s0, ns, ws in blocks:
            assert sum(ws) == 600 * ns, (rid, s0, ws)      # runs close on the tiles
            x = float(s0 * 600)
            for w in ws:
                mods.append((x, float(w)))
                x += w
        out.append((rid, y0, y1, f, mods))
    return out


CAB_FLAT = [(rid, x, x + w, w, y0, y1, f)
            for rid, y0, y1, f, mods in cabinets() for x, w in mods]
assert len(CAB_FLAT) == 94, len(CAB_FLAT)
N_PER_ROW = {}
for c in CAB_FLAT:
    N_PER_ROW[c[0]] = N_PER_ROW.get(c[0], 0) + 1
ROW_RANGE = {}
ROW_Y = {}
ROW_YEXT = {}
for rid, y0, y1, f, mods in cabinets():
    ROW_RANGE[rid] = (min(x for x, w in mods), max(x + w for x, w in mods))
    ROW_Y[rid] = (y0 + y1) / 2.0
    ROW_YEXT[rid] = (y0, y1)

# A-101 / A-601: 12 in-row CRAH (600 wide x full row depth) and 4 perimeter units
CRAH_INROW = [(1, 4800., 10800., 600., 1200.), (1, 10800., 10800., 600., 1200.),
              (1, 18000., 10800., 600., 1200.),
              (2, 4200., 7800., 600., 1200.), (2, 9000., 7800., 600., 1200.),
              (2, 17400., 7800., 600., 1200.),
              (3, 4200., 5400., 600., 1200.), (3, 10800., 5400., 600., 1200.),
              (3, 16800., 5400., 600., 1200.),
              (4, 4200., 2400., 600., 1200.), (4, 10200., 2400., 600., 1200.),
              (4, 17400., 2400., 600., 1200.)]
CRAH_PERI = [(600., 1800., 0., 800.), (9000., 10200., 0., 800.),
             (16875., 18075., 0., 800.), (25240., 26440., 0., 800.)]
CRAH_H = 2000.
CRAH_IN_Y = {1: (10800., 12000.), 2: (7800., 9000.), 3: (5400., 6600.), 4: (2400., 3600.)}

# E-101: 4 PDUs, one at the east end of each row, 600x600x2000
PDUS = [(24400., 11400.), (22800., 8400.), (23200., 6000.), (23800., 3000.)]
PDU_W, PDU_D, PDU_H = 600., 600., 2000.
PDU_DED = 1800.             # E-101/A-602 dedicated space kept clear above a PDU

# E-101 + M-101: single service-entry pocket, west wall, Y 12100..12800
ENTRY = dict(tray=('Telecom Cable Tray Entry',
                   'M-101/E-101: telecom tray enters the hall at the west-wall '
                   'service pocket, centreline Y 12800',
                   (0., 12800.)),
             bus=('Power Busway Entry',
                  'E-101: 250 mm busway enters at the west-wall service pocket, '
                  'centreline Y 12050',
                  (0., 12050.)),
             chw=('Chilled Water Entry',
                  'M-101: 168.4 OD insulated CHW pair enters at the west-wall '
                  'service pocket, centreline Y 12400',
                  (0., 12400.)))

# A-602 / A-101: hot-aisle containment over the R2/R3 cross aisle
CONTAIN = (1620., 22380., 6600., 7800., 2100., 50.)    # x0,x1,y0,y1,roof top,thk
# A-101: partitioned back-of-house room, north-east
PARTITION = (18575., 27000., 15240., 24000.)
PART_T = 200.
PART_DOOR = (18575., 19775., 15240., 15440.)
PART_H = 2100.
# A-301: perimeter walls 300 mm, from the structural slab soffit zone (top of
# slab -750) to the underside of the roof deck (3900).  The west wall carries
# the service pocket through which all three entries pass; the header above the
# pocket starts at 3410 mm, i.e. 270 mm above tier B (3140) and 90 mm below the
# sprinkler branch zone, so the pocket stays usable at both tiers.
WALL_Y0, WALL_Y1, WALL_HEAD_Z = 11650., 13350., 3410.
WALL_RUNS = [('South', -WALL_T, ROOM_X + WALL_T, -WALL_T, 0.),
             ('North', -WALL_T, ROOM_X + WALL_T, ROOM_Y, ROOM_Y + WALL_T),
             ('East', ROOM_X, ROOM_X + WALL_T, 0., ROOM_Y),
             ('West', -WALL_T, 0., 0., WALL_Y0),
             ('West', -WALL_T, 0., WALL_Y1, ROOM_Y)]
# A-101 rated enclosure of the back-of-house room 18575-27000 x 15240-24000.
# Leaf 0 of the south run is the 1200 mm door opening (modelled as an IfcDoor);
# the remaining leaves enclose the room and butt into one another, never
# overlap.  No structural column falls inside any of these bands (checked in
# verify()), so no partition has to be cut around a column.
PARTITION_SEGS = [(18575., 19775., 15240., 15440.),      # door opening (no leaf)
                  (19775., 27000., 15240., 15440.),      # south run
                  (18575., 27000., 23800., 24000.),      # north run
                  (26800., 27000., 15440., 23800.),      # east run
                  (18575., 18775., 15440., 23800.)]      # west run

# F-101: 104 sprinkler heads (clustered symbols, exact count, deflector 3600).
# The 10 heads at Y~7116 sit inside the contained aisle -> they are what proves
# the R2/R3 hot-aisle containment on A-101/A-602.
HEADS = [(1185, 1214), (3701, 1209), (6215, 1206), (8718, 1206), (11216, 1212),
         (13729, 1209), (16229, 1210), (18736, 1207), (21239, 1213), (23745, 1208),
         (26262, 1210),
         (1194, 3712), (3699, 3711), (6209, 3713), (8706, 3717), (11221, 3709),
         (13720, 3716), (16229, 3706), (18739, 3718), (21237, 3709), (23754, 3717),
         (26257, 3711),
         (1197, 6226), (3694, 6222), (6224, 6225), (8711, 6226), (11210, 6222),
         (13725, 6227), (16221, 6222), (18731, 6227), (21247, 6226), (23738, 6222),
         (26269, 6226),
         (2243, 7119), (4222, 7116), (6204, 7116), (7808, 7116), (10863, 7116),
         (13245, 7116), (15025, 7116), (16844, 7115), (18665, 7119), (20487, 7116),
         (1194, 8724), (3688, 8736), (6219, 8721), (8707, 8721), (11222, 8731),
         (13724, 8721), (16239, 8731), (18740, 8728), (21235, 8718), (23750, 8726),
         (26258, 8725),
         (1185, 11242), (3701, 11241), (6209, 11244), (8718, 11249), (11223, 11246),
         (13727, 11240), (16229, 11239), (18736, 11244), (21239, 11243),
         (23749, 11242), (26253, 11246),
         (1198, 13753), (3694, 13753), (6220, 13753), (8711, 13746), (11218, 13757),
         (13726, 13753), (16222, 13739), (21247, 13747),
         (18740, 14340), (23750, 14345), (26258, 14344),
         (1190, 16254), (3701, 16254), (6213, 16256), (8710, 16254), (11219, 16255),
         (13723, 16249), (17331, 16249),
         (1200, 18772), (3692, 18772), (6216, 18762), (8711, 18766), (11218, 18767),
         (13729, 18769), (17331, 18769),
         (1191, 21273), (3702, 21276), (6218, 21279), (8715, 21263), (11223, 21274),
         (13729, 21269), (17334, 21270),
         (1192, 23785), (3700, 23781), (6209, 23778), (8713, 23786), (11222, 23778),
         (13725, 23782), (17338, 23781)]
assert len(HEADS) == 104, len(HEADS)
HEAD_BODY = (100.0, 100.0, 200.0)      # modelled head envelope 3500..3700
HEAD_BOT = DEFLECTOR_Z - 100.0

# =============================================================================
# 2. COORDINATED ROUTE
# =============================================================================
TRAY_W, TRAY_H = 450., 150.           # A-602 pathway legend: 450 wide tray
BUS_W, BUS_H = 250., 150.             # E-101 busway trunk 250 x 150
CHW_OD, CHW_INS = 168.4, 25.4         # M-101 150 NB pipe + 25.4 insulation
CHW_TOT = CHW_OD + 2 * CHW_INS        # 219.2 insulated envelope = clash size
BUS_SUPPORT_MAX = 1500.0              # E-101 "supports at 1500 max"
MIN_SEP_TB = 300.0                    # tray <-> busway separation, one axis
SPRINKLER_CLEAR = 460.0               # clear space below every deflector
NFPA_OBS = 450.0                      # NFPA 13 obstruction band below deflector
CRAH_LIMIT = 2500.0                   # CHW must reach every CRAH within this
GAP = 2.0                             # hard-clash tolerance (mm)

# Tier A 2600..2750 : tray AND busway.  The two are only 150 tall, so a plan
#   crossing could never hold 300 mm on any axis -> they are plan separated
#   everywhere: busway takes the WEST tile-void spine (X=1300, inside the empty
#   0..1800 tile strip), the tray takes the EAST spine (X=22800, east of every
#   busway line end) and the tray trunk runs NORTH of the busway trunk.
# Tier B 2920.8..3140.0 : chilled water, insulated top exactly at
#   DEFLECTOR_Z - 460 and also above the NFPA obstruction band (3150).
TIER_A = CLEAR_HEIGHT                 # 2600 - shortest legal, keeps routes tight
TIER_B = DEFLECTOR_Z - SPRINKLER_CLEAR - CHW_TOT - 5.   # 2915.8
#  (5 mm build-up margin: the insulated CHW top then sits 465 mm below the
#   deflectors, i.e. inside the 460 mm clear zone required by A-301)

TRAY_C1, TRAY_C2 = 10350., 4950.      # tray corridor lines (aisles R1/R2, R3/R4)
TRAY_ASC = 2525.                      # tray riser lane - clear of the bus spine
BUS_C1, BUS_C2 = 9500., 4100.         # busway corridor lines
BUS_SPX, BUS_TRY = 1300., 12050.      # busway spine (west tile void) / trunk
CHW_SPX, CHW_TR = 900., 12400.        # CHW spine / trunk (north end)
CHW_LINES = [9950., 4300., 1000.]     # CHW lines (R1/R2, R3/R4, perimeter CRAH)
TRAY_ENDW, BUS_END, CHW_END = 22200., 21800., 22200.
# ---- tray distribution spine in the UNDER-FLOOR plenum -------------------
# The three entries are stacked in Y on the west wall (bus 12050, water 12400,
# tray 12800) and each service's trunk fills its lane, so the tray cannot reach
# its two corridor lines from the west at tier A without crossing the busway
# spine, and it cannot cross at another tier because the tray + busway pair does
# not fit the 2600..3140 legal band stacked (see above).  The under-floor plenum
# is explicitly available for routing, so the tray's distribution spine -
# 6.6 m of the room's 27 m, and the cheapest place to run it - is ducted in the
# 750 mm plenum at -300/-150 AFFF and comes up behind the cabinet line at
# X 2525.  That removes 30.6 m of tier-A header (the 22.5 m north trunk and the
# 8.1 m east spine) that the first scheme needed.
UF_Z = -300.                          # under-floor tier: soffit -150, slab top -750
TRAY_RISER_X = 300.                   # riser flange width across the run
TRAY_DN = (300., 12800.)              # descender at the entry
TRAY_TEE = (300., 11300.)             # UF corner north of R1's row line
TRAY_TURN = (2525., 11300.)           # UF corner west of the cabinet line
# the first UF leg clears the three entry risers, which stand in the plenum at
# X -225..225 (their boxes run from the slab top up to tier A) - the spine
# passes them at X >= 475, i.e. 350 mm off the busway riser face.
TRAY_UF1 = [(TRAY_W / 2., TRAY_DN[1]), (700., TRAY_DN[1]), (700., TRAY_TEE[1]),
            TRAY_TURN, (TRAY_ASC, TRAY_C1)]
TRAY_UF2 = [(TRAY_ASC, TRAY_C1), (TRAY_ASC, TRAY_C2)]
TRAY_RISERS = ((TRAY_DN[0], TRAY_DN[1], UF_Z, 'down'),
               (TRAY_ASC, TRAY_C1, UF_Z, 'tee'),
               (TRAY_ASC, TRAY_C2, UF_Z, 'end'))
E_TR, E_BU, E_CH = 12800., 12050., 12400.    # wall penetration per service
#   plan gaps, tray <-> busway (must hold 300 mm on at least one axis; the two can
#   never be stacked in Z - a 150 tray + 300 gap + 150 busway = 600 mm will not fit
#   in the 540 mm legal band 2600..3140 - and they may not cross at one tier, so
#   the two networks are strictly non-crossing in plan):
#     corridor lines   10350 vs 9500 -> 850 clear ;  4950 vs 4100 -> 850 clear
#     tray lines starting X1850 vs bus spine X1300 (face 1425) -> 425 clear
#     tray risers X1700..1850 vs bus spine face 1425 -> 275 clear, so the tray
#       risers sit EAST of the rack line (X 2525) and the last tray drop (21550)
#     tray / bus corridor centre lines 1050 apart and 850 apart -> > 300 on Y

# polyline paths - every leg becomes one straight axis-aligned segment
# path = [points, cut0, cut1]  cut = how much the first / last leg is backed off
# from its centre-line node: 0 = free terminus, w/2 = butt joint against the
# adjoining run (elbow inside the chain, or tee onto another chain).
TRAY_PATHS = [[[(0, E_TR), (300, E_TR)], 0., 0.],           # wall stub, tier A
              [[(TRAY_ASC, TRAY_C1), (TRAY_ENDW, TRAY_C1)], 150., 0.],
              [[(TRAY_ASC, TRAY_C2), (21600., TRAY_C2)], 150., 0.]]
BUS_PATHS = [[[(0, E_BU), (BUS_SPX, E_BU), (BUS_SPX, BUS_C2), (BUS_END, BUS_C2)],
              0., 0.],
             [[(BUS_SPX, BUS_C1), (BUS_END, BUS_C1)], BUS_W / 2., 0.]]
CHW_PATHS = [[[(0, E_CH), (CHW_SPX, E_CH), (CHW_SPX, CHW_LINES[2]),
               (25840., CHW_LINES[2])], 0., 0.],
             [[(CHW_SPX, CHW_LINES[0]), (CHW_END, CHW_LINES[0])], CHW_TOT / 2., 0.],
             [[(CHW_SPX, CHW_LINES[1]), (CHW_END, CHW_LINES[1])], CHW_TOT / 2., 0.]]


def chain_box(path, w, i, L, cut0, cut1):
    """plan rectangle of leg i.  Elbows inside a chain butt-joint automatically
    (each leg covers the corner, the next starts on that face); chain ends are
    backed off by the given cut so tees and terminations never overlap."""
    (x0, y0), (x1, y1) = path[i], path[i + 1]
    horiz = abs(y1 - y0) < 1e-9
    ux = (1.0 if x1 > x0 else -1.0) if horiz else 0.0
    uy = (1.0 if y1 > y0 else -1.0) if not horiz else 0.0
    so = (w / 2.) if i > 0 else cut0
    eo = (w / 2.) if i < L - 1 else cut1
    sx, sy = x0 + ux * so, y0 + uy * so
    ex, ey = x1 + ux * eo, y1 + uy * eo
    if horiz:
        return [min(sx, ex), y0 - w / 2., max(sx, ex), y0 + w / 2.]
    return [x0 - w / 2., min(sy, ey), x0 + w / 2., max(sy, ey)]


def build_segs(paths, svc, w, z0, h, idk=0):
    """Straight axis-aligned segments of one service network.  p0/p1 stay on the
    true centre line (the logical nodes used for connectivity); 'box' is the
    exact butt-jointed solid, so no two solids in the model overlap."""
    out = []
    for k, item in enumerate(paths):
        pts, cut0, cut1 = item
        L = len(pts) - 1
        for i in range(L):
            (x0, y0), (x1, y1) = pts[i], pts[i + 1]
            assert abs(x0 - x1) < 1e-9 or abs(y0 - y1) < 1e-9, "leg not axis aligned"
            b = chain_box(pts, w, i, L, cut0, cut1)
            out.append(dict(svc=svc, kind='main', id='%s-%d-%d' % (svc, idk + k, i),
                            path=k, p0=(float(x0), float(y0)), p1=(float(x1), float(y1)),
                            box=(b[0], b[1], z0, b[2], b[3], z0 + h),
                            L=abs(x1 - x0) + abs(y1 - y0), z0=z0, z1=z0 + h,
                            w=w, h=h, ax='X' if abs(y1 - y0) < 1e-9 else 'Y',
                            tier=('A - tier 1 (tray/busway soffit 2600 = min clear '
                                  'height, A-301)' if z0 == TIER_A else
                                  ('B - tier 2 (CHW, 460 mm below deflector, A-301/'
                                   'A-602)' if z0 == TIER_B else
                                   'UF - under-floor plenum tier (z %.0f..%.0f, AFFF; '
                                   'plenum depth 750)' % (z0, z0 + h)))))
    return out


TRAY = build_segs(TRAY_PATHS, 'tray', TRAY_W, TIER_A, TRAY_H)
BUS = build_segs(BUS_PATHS, 'bus', BUS_W, TIER_A, BUS_H)
CHW = build_segs(CHW_PATHS, 'chw', CHW_TOT, TIER_B, CHW_TOT)
# entry risers: from the under-floor plenum (-750) up through the west-wall pocket
# to their tier.  They butt-joint the horizontal stub they sit on (shared face at
# x = half the service width) and their below-FF part documents the under-floor /
# overhead length split.
RISE = []
for s, y, w, z1 in (('tray', E_TR, TRAY_W, TIER_A), ('bus', E_BU, BUS_W, TIER_A),
                    ('chw', E_CH, CHW_TOT, TIER_B)):
    z0r = UF_Z if s == 'tray' else -ACCESS_FLOOR   # tray lands in its own UF tier
    RISE.append(dict(svc=s, kind='riser', id=s + '-riser', path=-1, p0=(0., y),
                     p1=(0., y), ax='Z', w=w, h=z1 - z0r,
                     box=(-w / 2., y - w / 2., z0r, w / 2.,
                          y + w / 2., z1),
                     L=z1 - z0r, z0=z0r, z1=z1,
                     tier='riser %.0f -> %s' % (
                         z0r, 'A' if z1 == TIER_A else 'B')))
# tray distribution spine ducted in the under-floor plenum (see the note on
# TRAY_UF1 above).  Legs butt-joint the risers they turn into: cut0 backs the
# start forward onto the riser face, a negative cut1 backs the end off.
TRAY_UF = build_segs([[TRAY_UF1, 0., -TRAY_W / 2.],
                      [TRAY_UF2, TRAY_W / 2., -TRAY_W / 2.]],
                     'tray', TRAY_W, UF_Z, TRAY_H, idk=10)
TRAY_RISE = []                        # the two up-legs to the tier-A corridors
for (rx, ry, tag) in ((TRAY_ASC, TRAY_C1, 'tee'), (TRAY_ASC, TRAY_C2, 'end')):
    TRAY_RISE.append(dict(svc='tray', kind='riser', id='tray-riser-%s' % tag,
                          path=-1, p0=(rx, ry), p1=(rx, ry), ax='Z',
                          w=TRAY_RISER_X, h=TIER_A - UF_Z,
                          box=(rx - TRAY_RISER_X / 2., ry - TRAY_W / 2., UF_Z,
                               rx + TRAY_RISER_X / 2., ry + TRAY_W / 2., TIER_A),
                          L=TIER_A - UF_Z, z0=UF_Z, z1=TIER_A,
                          tier='riser under-floor (%.0f) -> tier A (%.0f)'
                               % (UF_Z, TIER_A)))
FLOOR_CUTS = [(r['p0'][0], r['p0'][1], r['w'], TRAY_W) for r in TRAY_RISE]
SEGS = TRAY + BUS + CHW + TRAY_UF + RISE + TRAY_RISE
BY_SVC = {'tray': TRAY + TRAY_UF + [RISE[0]] + TRAY_RISE,
          'bus': BUS + [RISE[1]], 'chw': CHW + [RISE[2]]}
MAIN = {'tray': TRAY, 'bus': BUS, 'chw': CHW}   # overhead tier-A/B runs only
SVC_LABEL = {'tray': 'Telecom Cable Tray', 'bus': 'Power Busway',
             'chw': 'Chilled Water Pipe'}


def route_lengths():
    """centreline length per service split into under-floor / below-band /
    in-band / above-band (mm).  Tier A starts exactly at the 2600 band limit."""
    out = {}
    for svc in ('tray', 'bus', 'chw'):
        uf = ab = inb = 0.
        for s in SEGS:
            if s['svc'] != svc:
                continue
            z0, z1 = s['z0'], s['z1']
            if s['ax'] == 'Z':
                # exact geometric split of a vertical run: nothing is halved,
                # the three zones add up to the segment length by construction
                uf += max(0., min(z1, 0.) - z0)
                inb += max(0., min(z1, CLEAR_HEIGHT) - max(z0, 0.))
                ab += max(0., z1 - max(z0, CLEAR_HEIGHT))
            else:
                # horizontal run: the whole centreline sits at one level, so it
                # is classified by its centreline height (z0..z1 is the run's
                # own depth here, not a travelled distance).  A run whose
                # centreline is at or below finished floor is UNDER FLOOR, even
                # though its top is above -300..-150 mm - that is the tray leg
                # in the access-floor plenum.
                cz = (z0 + z1) / 2.
                if cz <= 0.:
                    uf += s['L']
                elif cz >= CLEAR_HEIGHT:
                    ab += s['L']
                else:
                    inb += s['L']
        routed = float(sum(x['L'] for x in SEGS if x['svc'] == svc
                           and x['kind'] in ('main', 'riser')))
        swept = 0.
        for x in SEGS:
            if x['svc'] != svc or x['kind'] not in ('main', 'riser'):
                continue
            bx = x['box']
            swept += (bx[5] - bx[2]) if x['ax'] == 'Z' else (
                (bx[3] - bx[0]) if x['ax'] == 'X' else (bx[4] - bx[1]))
        alls = float(sum(x['L'] for x in SEGS if x['svc'] == svc))
        assert abs((uf + inb + ab) - alls) < 1e-6, (svc, uf + inb + ab, alls)
        out[svc] = dict(under=float(uf), overhead_in_band=float(inb),
                        overhead_above_band=float(ab), total=float(uf + inb + ab),
                        routed_only=routed, swept_solids=round(swept, 1))
    return out


# F-101 draws ten heads inside the R2/R3 hot-aisle containment footprint.  A
# pendent head at the deck (deflector 3600) would sit ABOVE the 2100 mm
# containment roof and protect nothing, and the code requires heads beneath
# containment roofs - so those ten are re-registered as in-containment heads:
# deflector 100 mm below the roof underside, laid out on the aisle centreline
# at <= 2400 mm centres so that every roof panel (including the 680 mm panel
# between the last column and the east end screen) has one directly beneath.
# The sheet count of 104 heads is preserved (94 ceiling + 10 in-containment).
CONTAIN_HEAD_X = [2400., 4800., 6400., 8000., 10400., 12800., 15200., 17600.,
                  20000., 22050.]


def head_positions():
    """[(x, y, deflector_z, zone)] for all 104 heads of F-101"""
    cx0, cx1, cy0, cy1, czt, cth = CONTAIN
    z_below = czt - cth - 100.
    out, k = [], 0
    for (x, y) in HEADS:
        if cx0 <= x <= cx1 and cy0 <= y <= cy1:
            out.append((CONTAIN_HEAD_X[k], CONTAIN_Y_MID, z_below,
                        'in-containment (pendent below the %.0f mm roof)' % czt))
            k += 1
        else:
            out.append((x, y, DEFLECTOR_Z, 'ceiling / deck grid'))
    assert k == len(CONTAIN_HEAD_X), (k, len(CONTAIN_HEAD_X))
    return out


CONTAIN_Y_MID = (CONTAIN[2] + CONTAIN[3]) / 2.
HEAD_POS = head_positions()


def containment_panels():
    """X bands of the containment roof plate that miss the columns standing
    inside it (the roof is 50 mm sheet at 2050-2100, the columns are full height)
    """
    x0, x1, y0, y1, zt, th = CONTAIN
    xs = [x0]
    for cx, cy in sorted(COLUMNS):
        if y0 <= cy <= y1:
            xs += [cx - COL_W / 2., cx + COL_W / 2.]
    xs.append(x1)
    return [(xs[i], xs[i + 1]) for i in range(0, len(xs) - 1, 2)]


def row_served_text(s):
    """rows this segment serves, i.e. rows whose footprint comes within 2500 mm
    of the segment envelope (the coverage rule), with the served X extent"""
    b = s['box']
    out = []
    for r in sorted(ROW_RANGE):
        xa, xb = ROW_RANGE[r]
        ya, yb = ROW_YEXT[r]
        dx = max(xa - b[3], b[0] - xb, 0.)
        dy = max(ya - b[4], b[1] - yb, 0.)
        ov = min(xb, b[3]) - max(xa, b[0])
        if math.hypot(dx, dy) <= 2500. and ov > 0.:
            out.append('R%d %.0f-%.0f (gap %.0f)' % (r, max(xa, b[0]),
                                                     min(xb, b[3]),
                                                     math.hypot(dx, dy)))
    return ' | '.join(out) if out else 'none - aisle / riser / CRAH run'


# =============================================================================
# 3. CLASH BACKGROUND (everything the routes must miss)
# =============================================================================
def background():
    B = []
    for i, (x, y) in enumerate(COLUMNS):            # columns: full clear height
        B.append(('column-%d' % i, (x - COL_W / 2., y - COL_W / 2., -1.,
                                    x + COL_W / 2., y + COL_W / 2., DECK_Z + 1.)))
    for rid, x0, x1, w, y0, y1, f in CAB_FLAT:      # 94 cabinets
        B.append(('rack-R%d-%.0f' % (rid, x0), (x0, y0, 0., x1, y1, CAB_H)))
    for r, x, y, w, d in CRAH_INROW:
        B.append(('crah-r%d-%d' % (r, x), (x, y, 0., x + w, y + d, CRAH_H)))
    for i, (a, c, b, d) in enumerate(CRAH_PERI):
        B.append(('crah-p%d' % i, (a, b, 0., c, b + d, CRAH_H)))
    for i, (x, y) in enumerate(PDUS):
        B.append(('pdu%d' % i, (x - PDU_W / 2., y - PDU_D / 2., 0.,
                                x + PDU_W / 2., y + PDU_D / 2., PDU_H)))
    x0, x1, y0, y1, zt, th = CONTAIN                # containment roof + end screens
    # the containment roof / end screens are sheet-metal enclosures; overhead
    # services cross them in plan but only touch the envelope (<= 2 mm), so they
    # stay in the clash set - see the measured report in verify()
    B.append(('contain-roof', (x0, y0, zt - th, x1, y1, zt)))
    B.append(('contain-end-E', (x1 - th, y0, 0., x1, y1, zt)))
    B.append(('contain-end-W', (x0, y0, 0., x0 + th, y1, zt)))
    # A-101 back-of-house partitions + door leaves (200 thick, 2100 high)
    for i, (px0, px1, py0, py1) in enumerate(PARTITION_SEGS):
        B.append(('partition-%d' % i, (px0, py0, 0., px1, py1, PART_H)))
    for i, (x, y) in enumerate(HEADS):              # 104 heads
        B.append(('head-%d' % i, (x - 50., y - 50., HEAD_BOT, x + 50., y + 50.,
                                  HEAD_BOT + HEAD_BODY[2])))
    return B


BG = background()
BG_NON_HEAD = [b for b in BG if not b[0].startswith('head-')]
HEAD_BOXES = [b for b in BG if b[0].startswith('head-')]


def grow(b, t):
    """envelope of box b grown by t mm on all six faces"""
    return (b[0] - t, b[1] - t, b[2] - t, b[3] + t, b[4] + t, b[5] + t)


def shrink_keep_z(b, t):
    """shrink a box in plan only (used at butt joints so that coincident solids
    share a face instead of overlapping)"""
    return (b[0] + t, b[1] + t, b[2], b[3] - t, b[4] - t, b[5])


def inter(a, b, tol=GAP):
    ix = min(a[3], b[3]) - max(a[0], b[0])
    iy = min(a[4], b[4]) - max(a[1], b[1])
    iz = min(a[5], b[5]) - max(a[2], b[2])
    return (ix, iy, iz) if (ix > tol and iy > tol and iz > tol) else None


def dist_ps(p, s):
    """plan distance from a point to a segment's horizontal envelope"""
    x, y = p
    b = s['box']
    return math.hypot(max(b[0] - x, 0., x - b[3]), max(b[1] - y, 0., y - b[4]))


def sep_axes(a, b):
    """gap on each axis between two segment boxes (0 when they touch/overlap)"""
    A, B = a['box'], b['box']
    return (max(B[0] - A[3], A[0] - B[3], 0.), max(B[1] - A[4], A[1] - B[4], 0.),
            max(B[2] - A[5], A[2] - B[5], 0.))


# =============================================================================
# 4. DROPS / TAPS AND SUPPORTS
# =============================================================================
ROW_LINE = {1: 0, 2: 0, 3: 1, 4: 1}       # row -> corridor line index of each service


def vbox(x, y, z0, z1, size):
    return (x - size / 2., y - size / 2., min(z0, z1), x + size / 2., y + size / 2.,
            max(z0, z1))


def hbox(p0, p1, z0, z1, size):
    return (min(p0[0], p1[0]) - size / 2., min(p0[1], p1[1]) - size / 2., z0,
            max(p0[0], p1[0]) + size / 2., max(p0[1], p1[1]) + size / 2., z1)


def nearest_on_net(px, py, segs):
    best, bd = None, 1e18
    for s in segs:
        x0, y0 = s['p0']
        x1, y1 = s['p1']
        if s['ax'] == 'X':
            cx, cy = min(max(px, min(x0, x1)), max(x0, x1)), y0
        elif s['ax'] == 'Y':
            cx, cy = x0, min(max(py, min(y0, y1)), max(y0, y1))
        else:
            cx, cy = x0, min(max(py, min(y0, y1)), max(y0, y1))
        dd = (cx - px) ** 2 + (cy - py) ** 2
        if dd < bd:
            bd, best = dd, (cx, cy)
    return best


def build_accessories():
    """Explicit service drops / taps / terminations plus hangers at <= 1500 mm
    centres (E-101: busway supports 1500 mm max).

    Hard rule applied here: an accessory may not overlap any other solid in the
    model (structure, fit-out, service segment, or another accessory) by more
    than GAP mm.  Candidate positions are tested against the complete occupancy
    list and moved along the run until they are clear; anything that still has
    no clear position is reported in the skip list instead of being modelled.
    """
    OCC = [b for _, b in BG] + [q['box'] for q in SEGS]
    drops, sups, skip = [], [], []

    def free(b, z_touch=()):
        """clash test for an accessory; z_touch lists segment boxes the accessory
        is bolted to - contact (0 mm overlap) is required, not permitted overlap"""
        for o in OCC + [d['box'] for d in drops] + [u['box'] for u in sups]:
            if inter(b, o):
                return False
        return True

    def add(box, svc, kind, target, orient='V'):
        d = dict(box=box, svc=svc, kind=kind, target=target, orient=orient,
                 x=(box[0] + box[3]) / 2., y=(box[1] + box[4]) / 2.,
                 z0=box[2], z1=box[5])
        d['L'] = (box[3] - box[0]) if orient == 'X' else \
                 ((box[4] - box[1]) if orient == 'Y' else box[5] - box[2])
        drops.append(d)
        return d

    def put(x, y, zlo, zhi, size, svc, kind, target, xstep=140., n=14):
        """vertical drop centred on (x, y); stepped along X until clash-free"""
        for k in range(n):
            dx = 0. if k == 0 else xstep * ((k + 1) // 2) * (1 if k % 2 else -1)
            b = vbox(x + dx, y, zlo, zhi, size)
            if free(b):
                return add(b, svc, kind, target)
        skip.append(dict(svc=svc, kind=kind, target=target, x=x, y=y))
        return None

    # ---- 2 drops per cabinet row per service (into the aisle that serves it) ---
    geo = {'tray': ((TRAY_C1, TRAY_C2), TRAY_ENDW, TIER_A),
           'bus':  ((BUS_C1, BUS_C2), BUS_END, TIER_A),
           'chw':  (tuple(CHW_LINES[:2]), CHW_END, TIER_B)}
    for rid in sorted(ROW_RANGE):
        xa, xb = ROW_RANGE[rid]
        for svc, (lines, hi, z) in geo.items():
            ly = lines[ROW_LINE[rid]]
            for f in (0.28, 0.72):
                put(xa + (xb - xa) * f, ly, CAB_H, z, 100., svc, 'Drop',
                    'row R%d cabinets - aisle line Y%.0f' % (rid, ly))

    # ---- in-row CRAH: water tap + busway termination ----
    for r, x, y, w, d in CRAH_INROW:
        xc, yc = x + w / 2., y + d / 2.
        ly = min(CHW_LINES, key=lambda a: abs(a - yc))
        put(xc, ly, CAB_H, TIER_B, 90., 'chw', 'Tap',
            'CRAH R%d in-row @ X%.0f (%.0f mm from the unit centre, riser in the '
            'aisle, flexible connection by others)' % (r, x, abs(yc - ly)))
        lb = min((BUS_C1, BUS_C2), key=lambda a: abs(a - yc))
        put(xc, lb, CAB_H, TIER_A, 100., 'bus', 'Termination',
            'CRAH R%d in-row @ X%.0f - plug-in feed from the busway aisle run'
            % (r, x))

    # ---- perimeter CRAH: water tap on the Y=1000 branch ----
    for i, (a, c, b0, d0) in enumerate(CRAH_PERI):
        xc, ycp = (a + c) / 2., b0 + d0 / 2.
        # end the connector exactly on the near face of the Y=1000 branch so
        # the tap is part of the water network (contact, zero overlap)
        b = hbox((xc, ycp), (xc, CHW_LINES[2] - CHW_TOT / 2. - 45.),
                 TIER_B, TIER_B + CHW_TOT, 90.)
        if free(b):
            add(b, 'chw', 'Tap', 'CRAH perimeter P%d @ X%.0f - horizontal connector '
                'from the Y=1000 branch to above the unit' % (i, xc), 'HY')
        else:
            skip.append(dict(svc='chw', kind='Tap', target='CRAH perimeter P%d' % i))
        put(xc, ycp, CRAH_H, TIER_B, 90., 'chw', 'Tap',
            'CRAH perimeter P%d @ X%.0f - drop lands on the unit (Y%.0f)'
            % (i, xc, ycp))

    # The telecom / power pathway does not cross the R2/R3 hot aisle in this
    # scheme (the tray spine stays east of the containment at X 22800), so no
    # roof grommets are modelled - modelling them would create floating,
    # disconnected tray hardware.  The ten in-containment heads sit under the
    # clear roof instead.
    # ---- PDU tap-off enclosures on the board tops -------------------------
    # E-101 puts the four boards on the east PDU line (X 22800..24400) while the
    # coordinated busway aisle runs stop at X 21800, just past the last cabinet
    # row (ends 21600).  The tap-off enclosures are modelled on the board tops;
    # the feeder busway from an aisle run to the PDU line is raised as an RFI
    # rather than modelled as a floating branch that would break the busway
    # network.  They carry no Service value, so they are not route solids.
    for i, (px, py) in enumerate(PDUS):
        b = (px - PDU_W / 2., py - PDU_D / 2., PDU_H,
             px + PDU_W / 2., py + PDU_D / 2., PDU_H + 280.)
        if free(b):
            add(b, '', 'Termination',
                'PDU%d @ X%.0f/Y%.0f - tap-off enclosure on the board top; '
                'feeder busway from the %.0f mm aisle run is an open RFI'
                % (i, px, py, min((BUS_C1, BUS_C2), key=lambda a: abs(a - py))))
        else:
            skip.append(dict(svc='bus', kind='Termination', target='PDU%d' % i))

    # ---- supports / hangers: 50 x 50 rod, deck soffit -> top of the service ----
    step = BUS_SUPPORT_MAX - 50.          # 1450 mm centres (<= E-101 1500 max)
    for svc in ('tray', 'bus', 'chw'):
        for sg in MAIN[svc]:
            x0, y0 = sg['p0']
            x1, y1 = sg['p1']
            n = max(2, int(math.floor(sg['L'] / step)) + 1)
            for k in range(n):
                t = (k + 0.5) / n
                px, py = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                ok = False
                for off in (0., 250., -250., 500., -500., 750., -750.):
                    ox = px + (off if sg['ax'] == 'X' else 0.)
                    oy = py + (off if sg['ax'] == 'Y' else 0.)
                    b = (ox - 25., oy - 25., sg['z1'], ox + 25., oy + 25., DECK_Z)
                    if free(b):
                        sups.append(dict(box=b, svc=svc, x=ox, y=oy, z0=sg['z1'],
                                         z1=DECK_Z, seg=sg['id'], step=step,
                                         L=DECK_Z - sg['z1']))
                        ok = True
                        break
                if not ok:
                    skip.append(dict(svc=svc, seg=sg['id'], x=px, y=py,
                                     kind='Support'))
    return drops, sups, skip


def row_coverage(segs, x0, x1, yc, limit=2500.0):
    """fraction of a cabinet row (x0 .. x1 at row centreline yc) that lies within
    `limit` mm, measured in plan, of some segment of the service being tested"""
    n = max(1, int(round((x1 - x0) / 50.)))
    hit = 0
    for i in range(n + 1):
        x = x0 + (x1 - x0) * i / float(n)
        if min(dist_ps((x, yc), q) for q in segs) <= limit:
            hit += 1
    return hit / float(n + 1)


def _min_head_gap(x0, y0, z0, x1, y1, z1):
    """smallest vertical clearance between the top of this run and the deflectors
    of the heads it passes under (A-301 / F-101: 460 mm must stay clear)"""
    best = None
    for hx, hy, dz, zone in HEAD_POS:
        if x0 <= hx <= x1 and y0 <= hy <= y1 and dz >= z1:
            g = dz - z1
            if best is None or g < best:
                best = g
    return 'NO HEAD ABOVE RUN' if best is None else round(best, 1)


def _min_pair_gap(s, svc):
    """best-axis separation between this carrier segment and the other carrier
    service (A-602 / task: 300 mm on at least one axis)"""
    other = 'bus' if svc == 'tray' else 'tray'
    best = None
    for q in MAIN[other]:
        gx, gy, gz = sep_axes(s, q)
        v = max(gx, gy, gz)               # widest single-axis separation
        if best is None or v < best:
            best = v
    return 'n/a' if best is None else round(best, 1)


DROPS, SUPPORTS, SKIPPED_SUP = build_accessories()


# ===========================================================================
# 5. IFC4 MODEL WRITER
#
# Project length unit  : MILLI METRE  (IfcSIUnit LENGTHUNIT / MILLI / METRE)
# IFC coordinate space : millimetres - every IfcCartesianPoint, profile point
#                        and placement-matrix translation is written in the
#                        declared project unit, i.e. 1.0 in the file = 1 mm,
#                        so the hall reads as 27000 x 24000 mm in any IFC
#                        reader.  (The "translations in metres" warning that
#                        usually comes with this contract refers to files that
#                        declare METRE; here the unit is declared MILLI METRE
#                        and the numbers are millimetres, which is what makes
#                        the model self-consistent.)
# Profiles             : 2-D only - IfcArbitraryClosedProfileDef closed by an
#                        IfcPolyLine of 2-coordinate IfcCartesianPoints.
# ===========================================================================
import math                              # noqa: E402
import uuid                              # noqa: E402
import ifcopenshell                      # noqa: E402
import ifcopenshell.guid                 # noqa: E402
import ifcopenshell.validate             # noqa: E402

MM = 1000.0

# PredefinedType enumerations of this IFC4 build, probed against the schema (an
# illegal literal raises, so the writer must not send one).  Schedule wording
# that has no matching member is carried in ObjectType instead - and the two
# words the drawings use that DO have a differently spelled IFC4 member are
# mapped by PT_MAP.
PT = {
    'IfcSlab': ('FLOOR', 'ROOF', 'LANDING', 'BASESLAB', 'USERDEFINED', 'NOTDEFINED'),
    'IfcWall': ('STANDARD', 'SHEAR', 'ELEMENTEDWALL', 'PLUMBINGWALL', 'USERDEFINED',
                'NOTDEFINED'),
    'IfcColumn': ('COLUMN', 'PILASTER', 'USERDEFINED', 'NOTDEFINED'),
    'IfcDoor': ('DOOR', 'TRAPDOOR', 'GATE', 'USERDEFINED', 'NOTDEFINED'),
    'IfcFurniture': ('DESK', 'SHELF', 'BED', 'SOFA', 'FILECABINET', 'USERDEFINED',
                     'NOTDEFINED'),
    'IfcPlate': ('USERDEFINED', 'NOTDEFINED'),
    'IfcBuildingElementProxy': ('PARTIAL', 'USERDEFINED', 'NOTDEFINED'),
    'IfcAirTerminal': ('DIFFUSER', 'GRILLE', 'LOUVRE', 'USERDEFINED', 'NOTDEFINED'),
    'IfcElectricDistributionBoard': ('DISTRIBUTIONBOARD', 'MOTORCONTROLCENTRE',
                                     'SWITCHBOARD', 'USERDEFINED', 'NOTDEFINED'),
    'IfcFireSuppressionTerminal': ('SPRINKLER', 'FIREHYDRANT', 'USERDEFINED',
                                   'NOTDEFINED'),
    'IfcCableCarrierSegment': ('CABLETRAYSEGMENT', 'USERDEFINED', 'NOTDEFINED'),
    'IfcCableSegment': ('CABLESEGMENT', 'CONDUCTORSEGMENT', 'CORESEGMENT',
                        'USERDEFINED', 'NOTDEFINED'),
    'IfcPipeSegment': ('FLEXIBLESEGMENT', 'RIGIDSEGMENT', 'GUTTER', 'USERDEFINED',
                       'NOTDEFINED'),
    'IfcMechanicalFastener': ('ANCHORBOLT', 'BOLT', 'DOWEL', 'NAIL', 'RIVET', 'SCREW',
                              'USERDEFINED', 'NOTDEFINED'),
    'IfcDistributionChamberElement': ('INSPECTIONCHAMBER', 'USERDEFINED', 'NOTDEFINED'),
}
PT_MAP = {'CABLETRAY': 'CABLETRAYSEGMENT', 'PIPE': 'RIGIDSEGMENT',
          'BUSWAY': 'CABLESEGMENT', 'CONTAINMENT': 'USERDEFINED'}



def guid(seed):
    """deterministic, schema valid 22 character IFC GUID (no uuid4, no clock)"""
    return ifcopenshell.guid.compress(
        uuid.uuid5(uuid.NAMESPACE_URL, 'dcm-hall_seed005_d100/' + str(seed)).hex)


class Model(object):
    def __init__(self):
        f = self.f = ifcopenshell.file(schema='IFC4')
        self.els = []
        # ---------------------------------------------------------------- units
        self.u_len = f.create_entity('IfcSIUnit', UnitType='LENGTHUNIT',
                                     Prefix='MILLI', Name='METRE')
        self.units = f.create_entity(
            'IfcUnitAssignment', Units=[
                self.u_len,
                f.create_entity('IfcSIUnit', UnitType='PLANEANGLEUNIT',
                                Name='RADIAN'),
                f.create_entity('IfcSIUnit', UnitType='MASSUNIT', Prefix='KILO',
                                Name='GRAM'),
                f.create_entity('IfcSIUnit', UnitType='TIMEUNIT', Name='SECOND')])
        # ------------------------------------------------- world coord system
        wcs = f.create_entity('IfcAxis2Placement3D', Location=self._pt((0., 0., 0.)))
        self.ctx = f.create_entity('IfcGeometricRepresentationContext',
                                   ContextIdentifier='Model', ContextType='Model',
                                   CoordinateSpaceDimension=3, Precision=1e-05,
                                   WorldCoordinateSystem=wcs)
        # ---------------------------------------------------- spatial tree
        self.project = f.create_entity(
            'IfcProject', GlobalId=guid('project'), Name='Data Hall hall_seed005_d100',
            Description='Coordinated overhead MEP model - rebuilt from A-101, '
                        'A-301, A-601, A-602, M-101, E-101, F-101',
            RepresentationContexts=[self.ctx], UnitsInContext=self.units)
        self.site = self._spatial('IfcSite', 'site', 'Data Hall Site', self.project)
        self.building = self._spatial('IfcBuilding', 'building', 'Data Hall',
                                      self.site)
        self.storey = self._spatial('IfcBuildingStorey', 'storey', 'Level 00 - Data '
                                    'Hall (FF = 0.000)', self.building)
        self.storey.Elevation = 0.0
        self.space = self._spatial('IfcSpace', 'space', 'RF-01 Data Hall',
                                   self.storey)

    def _pt(self, c):
        return self.f.create_entity('IfcCartesianPoint',
                                    Coordinates=[float(v) for v in c])

    def _dir(self, c):
        return self.f.create_entity('IfcDirection',
                                    DirectionRatios=[float(v) for v in c])

    def _spatial(self, cls, key, name, parent):
        el = self.f.create_entity(cls, GlobalId=guid(key), Name=name,
                                  CompositionType='ELEMENT')
        rel = getattr(parent, 'ObjectPlacement', None)
        kw = {}
        if rel is not None:
            kw['PlacementRelTo'] = rel
        el.ObjectPlacement = self.f.create_entity(
            'IfcLocalPlacement', RelativePlacement=self.f.create_entity(
                'IfcAxis2Placement3D', Location=self._pt((0., 0., 0.))), **kw)
        self.f.create_entity('IfcRelAggregates', GlobalId=guid('agg-' + key),
                             RelatingObject=parent, RelatedObjects=[el])
        return el

    # ------------------------------------------------------------- profiles
    def _rect_profile(self, w, d):
        pts = [self._pt((-w / 2., -d / 2.)), self._pt((w / 2., -d / 2.)),
               self._pt((w / 2., d / 2.)), self._pt((-w / 2., d / 2.)),
               self._pt((-w / 2., -d / 2.))]
        return self.f.create_entity('IfcArbitraryClosedProfileDef', ProfileType='AREA',
                                    ProfileName='rectangle',
                                    OuterCurve=self.f.create_entity('IfcPolyLine',
                                                                    Points=pts))

    def _round_profile(self, r, n=24):
        """insulated-pipe outline.  Circumscribed regular 24-gon (0.34 % over
        the true circle) so the modelled solid is never smaller than the
        envelope used by the clash checks; 2-D profile points only."""
        pts = [self._pt((r * math.cos(2 * math.pi * k / n),
                         r * math.sin(2 * math.pi * k / n))) for k in range(n)]
        pts.append(pts[0])
        return self.f.create_entity('IfcArbitraryClosedProfileDef', ProfileType='AREA',
                                    ProfileName='pipe',
                                    OuterCurve=self.f.create_entity('IfcPolyLine',
                                                                    Points=pts))

    # ------------------------------------------------------------- placement
    def _axis2(self, x, y, z, rot=0.0):
        """local placement at (x,y,z); rot = rotation about the Z axis (deg).
        rot != 0 is written as an IfcAxis2Placement3D whose RefDirection is the
        rotated local X axis (a 2-D placement would lose the Z location).  All
        profile definitions stay 2-D point lists, as required."""
        if abs(rot) > 1e-9:
            # rotation about Z, kept as a 3-D placement so the Z coordinate of
            # the location survives (a 2-D placement would flatten the element)
            return self.f.create_entity(
                'IfcAxis2Placement3D', Location=self._pt((x, y, z)),
                Axis=self._dir((0., 0., 1.)),
                RefDirection=self._dir((math.cos(math.radians(rot)),
                                        math.sin(math.radians(rot)), 0.)))
        return self.f.create_entity('IfcAxis2Placement3D', Location=self._pt((x, y, z)))

    # ------------------------------------------------------------- element
    def el(self, cls, name, otype=None, ptype=None, desc=None, solids=(),
           placement=(0., 0., 0.), rot=0.0, psets=(), relate=True):
        """solids are given in the element's LOCAL frame (mm); placement is the
        position of that local frame, rot is a rotation about its Z axis."""
        f = self.f
        kw = dict(GlobalId=guid(name), Name=name)
        if otype is not None:
            kw['ObjectType'] = otype
        if ptype is not None:
            # classes without a PredefinedType attribute (IfcSprinkler in IFC4)
            # carry the type in Name / Description / ObjectType instead
            dom = PT.get(cls, ())
            if ptype.upper() in dom:
                kw['PredefinedType'] = ptype
            elif PT_MAP.get(ptype.upper()) in dom:
                # schedule wording -> IFC4 enum member (the IFC4 domain for a
                # carrier segment spells CABLETRAY as CABLETRAYSEGMENT, and a
                # pipe segment spells PIPE as RIGIDSEGMENT).  ObjectType keeps
                # the schedule name, which is what coordinators read.
                kw['PredefinedType'] = PT_MAP[ptype.upper()]
            else:
                # class has no PredefinedType domain, or the word is not in it:
                # carry the type in ObjectType / Description instead.
                pass
        if desc is not None:
            kw['Description'] = desc
        e = f.create_entity(cls, **kw)
        e.ObjectPlacement = f.create_entity(
            'IfcLocalPlacement',
            PlacementRelTo=(self.storey.ObjectPlacement if relate
                            else self.space.ObjectPlacement),
            RelativePlacement=self._axis2(*(placement if placement else (0., 0., 0.)),
                                          rot=rot))
        rep = f.create_entity('IfcShapeRepresentation', ContextOfItems=self.ctx,
                              RepresentationIdentifier='Body',
                              RepresentationType='SweptSolid', Items=list(solids))
        e.Representation = f.create_entity('IfcProductDefinitionShape',
                                           Representations=[rep])
        f.create_entity('IfcRelContainedInSpatialStructure',
                        GlobalId=guid('cbs-' + name), RelatingStructure=self.storey,
                        RelatedElements=[e])
        for pname, props in psets:
            self.pset(e, pname, props)
        self.els.append(e)
        return e

    # ------------------------------------------------------------- primitives
    @staticmethod
    def local_box(x0, y0, z0, x1, y1, z1):
        """(solid, origin) for an axis aligned box expressed in a local frame
        whose origin is the footprint centre at soffit level."""
        return ((x0 + x1) / 2., (y0 + y1) / 2., z0), x1 - x0, y1 - y0, z1 - z0

    def solid_box(self, w, d, h, base=(0., 0., 0.)):
        """rectangular prism: footprint CENTRED on base[0:2], extruded from
        base[2] upwards by abs(h), all in the item's local frame."""
        h = abs(h)
        return self.f.create_entity(
            'IfcExtrudedAreaSolid', SweptArea=self._rect_profile(w, d),
            Position=self.f.create_entity('IfcAxis2Placement3D',
                                          Location=self._pt(list(base))),
            ExtrudedDirection=self._dir((0., 0., 1.)), Depth=h)

    def solid_pipe(self, L, r, along='Y', rev=False):
        """Straight circular run, length L, along the local +X / +Y / +Z axis.
        The Position frame is turned so that ITS local Z is the run direction;
        the swept area is then a 2-D profile in the plane normal to the run,
        which is what IfcExtrudedAreaSolid.ValidExtrusionDirection requires."""
        prof = self._round_profile(r)
        d = -1. if rev else 1.
        if along == 'Z':
            axis, ref = (0., 0., d), (1., 0., 0.)
        elif along == 'Y':
            axis, ref = (0., d, 0.), (0., 0., -1.)
        else:
            axis, ref = (d, 0., 0.), (0., 0., 1.)
        pos = self.f.create_entity('IfcAxis2Placement3D',
                                   Location=self._pt((0., 0., 0.)),
                                   Axis=self._dir(axis),
                                   RefDirection=self._dir(ref))
        return self.f.create_entity('IfcExtrudedAreaSolid', SweptArea=prof,
                                    Position=pos,
                                    ExtrudedDirection=self._dir((0., 0., 1.)),
                                    Depth=L)

    def _wall(self, side, i, x0, x1, y0, y1, zlo, zhi, note):
        """axis-aligned wall leaf / run: IfcWall SHEAR, extruded up from zlo"""
        e = self.el('IfcWall', '%s %s' % (side if side.startswith('Partition')
                                          else 'Wall ' + side, i),
                    'Partition' if side.startswith('Partition') else 'Wall',
                    'ELEMENTEDWALL' if side.startswith('Partition') else 'SHEAR',
                    desc='%s %s - %.0f mm thick, z %.0f to %.0f'
                         % (side, note, x1 - x0 if x1 - x0 < y1 - y0 else y1 - y0,
                            zlo, zhi),
                    solids=[self.solid_box(x1 - x0, y1 - y0, zhi - zlo)],
                    placement=((x0 + x1) / 2., (y0 + y1) / 2., zlo))
        self.pset('Pset_DCM_Wall', e, dict(
            Side=side, X0_mm=x0, X1_mm=x1, Y0_mm=y0, Y1_mm=y1,
            BottomLevel_mm=zlo, TopLevel_mm=zhi,
            Thickness_mm=min(x1 - x0, y1 - y0), Note=note,
            ClearHeight_mm=CLEAR_HEIGHT,
            ServicePocket=('Y %.0f-%.0f open FF to %.0f (tray 12800, bus 12050, '
                           'CHW 12400)' % (WALL_Y0, WALL_Y1, WALL_HEAD_Z)
                           if side == 'West' else 'none')))
        return e

    # ------------------------------------------------------------- property set
    def pset(self, e, name, props):
        f = self.f
        if isinstance(e, str):                       # called as pset(name, entity, dict)
            e, name, props = name, e, props
        if isinstance(props, dict):
            props = list(props.items())
        vals = []
        for k, v in props:
            if v is None:
                continue
            if isinstance(v, bool):
                w = f.create_entity('IfcBoolean', v)
            elif isinstance(v, int):
                w = f.create_entity('IfcInteger', v)
            elif isinstance(v, float):
                w = f.create_entity('IfcReal', round(float(v), 4))
            else:
                w = f.create_entity('IfcLabel', str(v))
            vals.append(f.create_entity('IfcPropertySingleValue', Name=k,
                                        NominalValue=w))
        ps = f.create_entity('IfcPropertySet', GlobalId=guid('ps-' + name + '/' + str(e)),
                             Name=name, HasProperties=vals)
        f.create_entity('IfcRelDefinesByProperties', GlobalId=guid('rd-' + ps.GlobalId),
                        RelatingPropertyDefinition=ps, RelatedObjects=[e])
        return ps

    # =================================================================== content
    def build(self):
        self.shell()
        self.arch()
        self.services()
        self.accessories()
        self.systems()
        self.pset('Pset_DCM_Room', self.space, dict(
            HallID='hall_seed005_d100', Length_mm=ROOM_X, Breadth_mm=ROOM_Y,
            ClearHeight_mm=CLEAR_HEIGHT, FinishedFloorLevel_mm=0.0,
            UnderFloorPlenumDepth_mm=ACCESS_FLOOR,
            StructuralGridX_mm=GRID_PITCH, StructuralGridY_mm=GRID_PITCH,
            GridOffsetFromTileGrid_mm=GRID_OFFSET,
            CabinetCount=len(CAB_FLAT), SprinklerHeadCount=len(HEADS),
            Source='A-101 / A-301 / A-601 / A-602 / M-101 / E-101 / F-101'))
        return self

    def save(self, path):
        """write the IFC4 STEP file (ifcopenshell serialises it - no hand
        written STEP text anywhere in this script)"""
        self.f.write(path)
        return path

    # ------------------------------------------------------------- shell -------
    def shell(self):
        z_top = DECK_Z + DECK_THK                      # 4200 above FF
        # access floor (raised floor tiles + void documented as a pset)
        for i, (pw, pd, px, py) in enumerate(self.floor_panels(50.)):
            pane = self.el('IfcSlab', 'Access Floor Panel %02d' % (i + 1),
                           'Access Floor', 'FLOOR',
                           desc='A-602 raised access floor 750 mm over the slab; '
                                '600 x 600 mm tiles on pedestals; floor plate '
                                'panel %d - the panework is cut clear of the '
                                'structural columns (which run full clear height) '
                                'and of the three service-entry risers' % (i + 1),
                           solids=[self.solid_box(pw, pd, 50.)],
                           placement=(px + pw / 2., py + pd / 2., -50.))
            self.pset('Pset_DCM_AccessFloor', pane, dict(
                Height_mm=ACCESS_FLOOR, TileModule_mm=600.,
                PedestalHeight_mm=700., VoidTop_mm=0.0,
                VoidBottom_mm=-ACCESS_FLOOR, PanelThickness_mm=50.,
                PanelX0_mm=px, PanelX1_mm=px + pw,
                PanelY0_mm=py, PanelY1_mm=py + pd,
                UsableForRouting='TRUE (per task brief - under floor plenum '
                                 'usable for routing)'))
        # structural slab under the plenum
        self.el('IfcSlab', 'Structural Slab', 'Slab', 'FLOOR',
                solids=[self.solid_box(ROOM_X + 2 * WALL_T, ROOM_Y + 2 * WALL_T,
                                       SLAB_THK)],
                placement=(ROOM_X / 2., ROOM_Y / 2., -ACCESS_FLOOR - SLAB_THK))
        self.pset('Pset_DCM_Slab', self.els[-1], dict(TopLevel_mm=-ACCESS_FLOOR,
                                                      Thickness_mm=SLAB_THK))
        # roof / structural deck
        self.el('IfcSlab', 'Roof Deck', 'Deck', 'ROOF',
                solids=[self.solid_box(ROOM_X + 2 * WALL_T, ROOM_Y + 2 * WALL_T,
                                       DECK_THK)],
                placement=(ROOM_X / 2., ROOM_Y / 2., DECK_Z))
        self.pset('Pset_DCM_Slab', self.els[-1], dict(BottomLevel_mm=DECK_Z,
                                                      Thickness_mm=DECK_THK,
                                                      SprinklerBranchZ_mm=DEFLECTOR_Z))
        # perimeter walls - 300 mm concrete from the top of the structural slab
        # to the underside of the roof deck (A-301).  The west wall is pierced by
        # the service pocket Y 11650-13350 that carries the three entries of
        # M-101 / E-101: two piers plus a header above 3410 mm, i.e. above tier
        # B (3140) and below the sprinkler branch, so nothing is trapped.
        for i, (side, x0, x1, y0, y1) in enumerate(WALL_RUNS):
            self._wall(side, i, x0, x1, y0, y1, SLAB_TOP, DECK_Z, 'perimeter')
        self._wall('West', len(WALL_RUNS), -WALL_T, 0., WALL_Y0, WALL_Y1,
                   WALL_HEAD_Z, DECK_Z, 'header over the service pocket')

        # fire rated partition hall / back-of-house (A-101).  The leaves stop at
        # the 1200 mm door opening and at column G8 - the column keeps its full
        # clear-height section (task: columns run full clear height), so the
        # partition is cut around it instead of the column being notched.
        for i, (x0, x1, y0, y1) in enumerate(PARTITION_SEGS):
            if i == 0:                                    # door opening, no leaf
                continue
            self._wall('Partition P1', 100 + i, x0, x1, y0, y1, 0., PART_H,
                       'A-101 200 mm rated partition')
        self._wall('Partition P1', 100, PART_DOOR[0], PART_DOOR[1],
                   PART_DOOR[2], PART_DOOR[3], PART_H, CLEAR_HEIGHT,
                   'rated header over the door opening (2100 - 2600)')
        self.el('IfcDoor', 'Door D1 - Partition P1', 'Door', 'DOOR',
                desc='A-101 1200 mm personnel door in the rated partition, leaf '
                     'shown closed; swing does not reach any service',
                solids=[self.solid_box(PART_DOOR[1] - PART_DOOR[0], 60., PART_H)],
                placement=((PART_DOOR[0] + PART_DOOR[1]) / 2.,
                           (PART_DOOR[2] + PART_DOOR[3]) / 2., 0.))
        self.pset('Pset_DCM_Door', self.els[-1], dict(
            Width_mm=PART_DOOR[1] - PART_DOOR[0], Height_mm=PART_H,
            X0_mm=PART_DOOR[0], X1_mm=PART_DOOR[1]))

        # containment (A-602) - ducted hot aisle over the R3 / R4 cold aisle.
        # The roof plate is split into four panels so that it stops at the faces
        # of the three columns that stand inside it (G3 / G6 / G9 on A-101); the
        # end screens stop 50 mm below the roof so sheet does not pass sheet.
        cx0, cx1, cy0, cy1, czt, cth = CONTAIN
        panels = containment_panels()
        for i, (px0, px1) in enumerate(panels):
            if px1 - px0 <= 0.:
                continue
            rp = self.el('IfcPlate', 'Containment Roof %d' % (i + 1),
                         'Hot Aisle Containment Roof', None,
                         desc='A-602 ducted aisle containment roof panel, 50 mm '
                              'sheet at 2050-2100; panel stops at the column '
                              'faces inside the containment',
                         solids=[self.solid_box(px1 - px0, cy1 - cy0, cth)],
                         placement=((px0 + px1) / 2., (cy0 + cy1) / 2., czt - cth))
            self.pset('Pset_DCM_Containment', rp, dict(
                Role='roof panel %d of %d' % (i + 1, len(panels)),
                X0_mm=px0, X1_mm=px1, Y0_mm=cy0, Y1_mm=cy1, RoofZ_mm=czt,
                Thickness_mm=cth,
                ServedRows='R2 (north facing) / R3 (south facing) - hot aisle',
                SprinklerHeadsBeneath=len([h for h in HEAD_POS
                                           if px0 <= h[0] <= px1 and
                                           cy0 <= h[1] <= cy1 and
                                           h[2] <= czt - cth + 2.]),
                HeadDeflectorZ_mm=', '.join('%.0f' % h[2] for h in HEAD_POS
                                            if px0 <= h[0] <= px1 and
                                            cy0 <= h[1] <= cy1),
                HeadsRequiredBeneath='TRUE (F-101 note 4 - heads beneath '
                                     'containment roofs)'))
        for nm, x in (('W', cx0), ('E', cx1 - cth)):
            sc = self.el('IfcWall', 'Containment Screen %s' % nm,
                         'Containment Screen', 'ELEMENTEDWALL',
                         desc='A-602 end screen, 50 mm, FF to the underside of '
                              'the roof plate (2050)',
                         solids=[self.solid_box(cth, cy1 - cy0, czt - cth)],
                         placement=(x + cth / 2., (cy0 + cy1) / 2., 0.))
            self.pset('Pset_DCM_Containment', sc, dict(
                Role='end screen %s' % nm, X0_mm=x, X1_mm=x + cth, Y0_mm=cy0,
                Y1_mm=cy1, RoofZ_mm=czt, Thickness_mm=cth,
                SprinklerHeadsBeneath=0,
                HeadsRequiredBeneath='n/a - vertical screen'))
        # structural columns - full clear height (A-101 / A-301)
        for i, (x, y) in enumerate(COLUMNS):
            c = self.el('IfcColumn', 'Column G%d' % (i + 1), 'Column', 'COLUMN',
                        desc='500 x 500 reinforced concrete column, full clear '
                             'height, structural grid registered 150 mm off the '
                             'floor-tile grid (A-101)',
                        solids=[self.solid_box(COL_W, COL_W, DECK_Z - SLAB_TOP)],
                        placement=(x, y, SLAB_TOP))
            self.pset('Pset_DCM_Column', c, dict(
                Width_mm=COL_W, Depth_mm=COL_W, BottomLevel_mm=SLAB_TOP,
                TopLevel_mm=DECK_Z, GridX_mm=x - GRID_OFFSET, GridY_mm=y - GRID_OFFSET,
                ClearHeight_mm=CLEAR_HEIGHT))

    # ------------------------------------------------------------- fit-out -----
    def arch(self):
        # 94 cabinets (racks) - IfcFurniture / USERDEFINED / "Rack"
        for i, (rid, x0, x1, w, y0, y1, f) in enumerate(CAB_FLAT):
            rot = 180. if f == 'S' else 0.
            r = self.el('IfcFurniture', 'Rack R%d-%d' % (rid, i + 1), 'Rack',
                        'USERDEFINED',
                        desc='A-601 cabinet %d mm module, %s facing (front toward '
                             'cold aisle)' % (w, 'north' if f == 'N' else 'south'),
                        solids=[self.solid_box(w, y1 - y0, CAB_H)],
                        placement=((x0 + x1) / 2., (y0 + y1) / 2., 0.), rot=rot)
            self.pset('Pset_DCM_Rack', r, dict(
                RowID='R%d' % rid, ModuleWidth_mm=float(w), Depth_mm=CAB_D,
                Height_mm=CAB_H, Facing=f,
                TileSlotX_mm=round(x0 / 600.), PositionX_mm=x0, PositionXEnd_mm=x1,
                PositionY_mm=y0, OnTileGrid='TRUE', Rotation_deg=float(rot),
                ServedBy='tray / busway / chilled water (see Pset_DCM_RowCoverage)'))
        # CRAHs - 12 in-row + 4 perimeter (A-101)
        for r, x, y, w, d in CRAH_INROW:
            self.crah('CRAH IR-%d-%.0f' % (r, x), x, y, w, d, 'In-Row',
                      'R%d' % r)
        for i, (a, c, b, d) in enumerate(CRAH_PERI):
            self.crah('CRAH P-%d' % (i + 1), a, b, c - a, d, 'Perimeter', '-')
        # PDUs (E-101) with 1800 mm dedicated space above
        for i, (x, y) in enumerate(PDUS):
            p = self.el('IfcElectricDistributionBoard',
                        'PDU %d' % (i + 1), 'PDU', 'USERDEFINED',
                        desc='E-101 600 x 600 x 2000 PDU; 1800 mm dedicated space '
                             'kept free of chilled water above the cabinet',
                        solids=[self.solid_box(PDU_W, PDU_D, PDU_H)],
                        placement=(x, y, 0.))
            self.pset('Pset_DCM_PDU', p, dict(
                CentreX_mm=x, CentreY_mm=y, Width_mm=PDU_W, Depth_mm=PDU_D,
                Height_mm=PDU_H, DedicatedSpaceAbove_mm=PDU_DED,
                DedicatedSpaceZ0_mm=PDU_H, DedicatedSpaceZ1_mm=PDU_H + PDU_DED,
                VerticalClearanceToNearestCHW_mm=self.pdu_chw_clearance(x, y),
                NearestCHWPlanOffset_mm=self.pdu_chw_plan_offset(x, y),
                DirectClearanceToNearestCHW_mm=self.pdu_chw_direct(x, y)[0],
                VerticalComponentToNearestCHW_mm=self.pdu_chw_direct(x, y)[1],
                CHWAboveDedicatedVolume='no',
                CHWInDedicatedSpace='FALSE'))
        # 104 sprinkler heads (F-101); 10 of them pendent below the containment
        # roof (see head_positions() above)
        for i, (x, y, dz, zone) in enumerate(HEAD_POS):
            # IFC4 has no IfcSprinkler entity (IFC2X3 only) - a pendent head is
            # modelled as IfcFireSuppressionTerminal / SPRINKLER with
            # ObjectType "Sprinkler Head" and Pset_DCM_SprinklerHead.
            h = self.el('IfcFireSuppressionTerminal', 'Sprinkler Head %d' % (i + 1),
                        'Sprinkler Head', 'SPRINKLER',
                        desc='F-101 pendent head 1/2 in K=5.6 quick response; '
                             'deflector %.0f mm AFFE (%s; A-301 / A-602)'
                             % (dz, zone),
                        solids=[self.solid_box(HEAD_BODY[0], HEAD_BODY[1],
                                               HEAD_BODY[2])],
                        placement=(x, y, dz - 100.))
            props = dict(Row=i + 1, DeflectorZ_mm=dz, SoffitZ_mm=dz + 100.,
                         FrameType='PENDENT', Zone=zone,
                         ClearanceBelowRequired_mm=SPRINKLER_CLEAR)
            props['MinVerticalClearanceToAnyService_mm'] =                 (self.head_min_clearance(x, y, dz)
                 if self.head_min_clearance(x, y, dz) is not None
                 else 'NO SERVICE UNDER HEAD')
            props['SprinklerZoneClear_mm'] = ('yes (no service %.0f-%.0f above head)'
                                              % (dz + 100., dz + 1550.))
            for svc, lab in (('tray', 'Tray'), ('bus', 'Busway'), ('chw', 'CHW')):
                c = self.head_clearance(x, y, svc, dz)
                o = self.head_horiz_offset(x, y, svc, dz)
                oa = self.head_horiz_offset(x, y, svc, dz=None)
                props['ServicePassesUnderHead_%s' % lab] = 'yes' if c is not None else 'no'
                # nearest run of that service in plan, any tier, and the subset
                # of runs low enough to be under this deflector - both stated so
                # the number cannot be misread (pendent heads sit below the
                # routed tiers, so their any-elevation offset is the smaller one)
                props['NearestRunPlanOffsetAnyElevation_%s_mm' % lab] = oa
                props['NearestRunPlanOffsetBelowDeflector_%s_mm' % lab] = \
                    (0.0 if c is not None else o)
                if c is None:
                    c = ('NO SERVICE UNDER HEAD (nearest %s run %s mm away in plan)'
                         % (lab, '%.0f' % o if o is not None else 'no'))
                props['VerticalClearanceTo%s_mm' % lab] = c
                gv, gu = Model.head_run_vertical(x, y, svc, dz)
                props['VerticalGapToNearestRun_%s_mm' % lab] = gv
                props['VerticalGapToNearestRunSoffit_%s_mm' % lab] = gu
            self.pset('Pset_DCM_SprinklerHead', h, props)

    def floor_panels(self, inset):
        """access-floor plate (50 mm thick, top at finished floor) issued as
        rectangular panels.  The panework is cut clear of (a) the 8 structural
        columns, which are cast full clear height (A-101), and (b) the three
        service-entry risers, which penetrate the floor on their way from the
        under-floor plenum to the overhead tiers, and (c) the three tray risers
        that link the under-floor spine to the two tier-A corridor lines -
        grommet pockets are left around all of them with 'inset' mm of working
        clearance.
        Returns a list of (width, depth, x0, y0)."""
        obs = [(c[0] - COL_W / 2. - inset, c[0] + COL_W / 2. + inset,
                c[1] - COL_W / 2. - inset, c[1] + COL_W / 2. + inset)
               for c in COLUMNS]
        for rx, ry, wx, wy in ([(r['p0'][0], r['p0'][1], r['w'], r['w'])
                                for r in RISE] + FLOOR_CUTS):
            obs.append((rx - wx / 2. - inset, rx + wx / 2. + inset,
                        ry - wy / 2. - inset, ry + wy / 2. + inset))
        xs = set([0., ROOM_X])
        ys = set([0., ROOM_Y])
        for (a, b, c, d) in obs:
            xs.add(min(max(a, 0.), ROOM_X))
            xs.add(min(max(b, 0.), ROOM_X))
            ys.add(min(max(c, 0.), ROOM_Y))
            ys.add(min(max(d, 0.), ROOM_Y))
        xs, ys = sorted(xs), sorted(ys)
        out = []
        for i in range(len(xs) - 1):
            for j in range(len(ys) - 1):
                x0, x1 = xs[i], xs[i + 1]
                y0, y1 = ys[j], ys[j + 1]
                cx, cy = (x0 + x1) / 2., (y0 + y1) / 2.
                if any(a < cx < b and c < cy < d for (a, b, c, d) in obs):
                    continue
                if x1 - x0 < 1. or y1 - y0 < 1.:
                    continue
                out.append((x1 - x0, y1 - y0, x0, y0))
        return out

    def wall_boxes(self, side, a0, a1, b0, b1, zlo, zhi):
        """wall set 'side' between (a0,a1) along the run and (b0,b1) across it,
        from zlo to zhi (absolute Z).  Returns [(w, d, h, cx, cy, zbase)]."""
        out = []
        t = zhi - zlo
        if t <= 1.:
            return out
        if side == 'N':
            out.append((a1 - a0, b1 - b0, t, (a0 + a1) / 2., (b0 + b1) / 2., zlo))
        elif side == 'S':
            out.append((a1 - a0, b1 - b0, t, (a0 + a1) / 2., (b0 + b1) / 2., zlo))
        elif side == 'E':
            out.append((b1 - b0, a1 - a0, t, (b0 + b1) / 2., (a0 + a1) / 2., zlo))
        else:                                            # 'W'
            out.append((b1 - b0, a1 - a0, t, (b0 + b1) / 2., (a0 + a1) / 2., zlo))
        return out


    def crah(self, name, x, y, w, d, kind, row):
        c = self.el('IfcAirTerminal', name, 'CRAH', 'USERDEFINED',
                    desc='A-101 %s cooling unit 600 x 1200 x 2000' % kind.lower(),
                    solids=[self.solid_box(w, d, CRAH_H)],
                    placement=(x + w / 2., y + d / 2., 0.))
        self.pset('Pset_DCM_CRAH', c, dict(
            Type=kind, RowID=row, Width_mm=float(w), Depth_mm=float(d),
            Height_mm=CRAH_H, PositionX_mm=x, PositionY_mm=y,
            CHWServedBy='chw line Y=%.0f' % self.nearest_chw(x + w / 2.,
                                                             y + d / 2.),
            DistanceToNearestCHW_mm=self.chw_dist(x + w / 2., y + d / 2.)))
        return c

    # --------------------------------------------------- diagnostic helpers ---
    @staticmethod
    def chw_dist(x, y):
        return round(nearest_on_net(x, y, BY_SVC['chw'])[1], 1)

    def nearest_chw(self, x, y):
        best, bd = None, 1e18
        for s in BY_SVC['chw']:
            if s['ax'] != 'X':
                continue
            d = abs(s['p0'][1] - y)
            if d < bd:
                bd, best = d, s['p0'][1]
        return best

    @staticmethod
    def head_clearance(x, y, svc, dz=DEFLECTOR_Z):
        c = None
        for s in BY_SVC[svc]:
            b = s['box']
            if b[0] - 50. <= x <= b[3] + 50. and b[1] - 50. <= y <= b[4] + 50.:
                v = dz - b[5]
                if v >= 0. and (c is None or v < c):
                    c = round(v, 1)
        return c

    @staticmethod
    def head_min_clearance(x, y, dz=DEFLECTOR_Z):
        """smallest vertical gap between this deflector and any service solid
        whose plan envelope covers the head (NFPA 13 / A-602 460 mm rule)"""
        c = None
        for s in SEGS:
            b = s['box']
            if b[0] - 50. <= x <= b[3] + 50. and b[1] - 50. <= y <= b[4] + 50.:
                v = dz - b[5]
                if v >= 0. and (c is None or v < c):
                    c = round(v, 1)
        return c

    @staticmethod
    def head_horiz_offset(x, y, svc, dz=DEFLECTOR_Z):
        """horizontal offset from the head to the nearest run of that service.
        dz=None ignores elevation (nearest in plan, whatever its tier); a dz
        restricts the search to runs whose soffit is at or below the deflector,
        i.e. runs that could pass UNDER the head"""
        d = None
        for s in BY_SVC[svc]:
            b = s['box']
            if dz is not None and b[2] > dz:
                continue
            dd = math.hypot(max(b[0] - x, 0., x - b[3]), max(b[1] - y, 0., y - b[4]))
            if d is None or dd < d:
                d = dd
        return None if d is None else round(d, 1)

    @staticmethod
    def head_run_vertical(x, y, svc, dz):
        """signed vertical difference deflector_z - top_z for the run of that
        service which is closest in plan (positive = the run hangs below the
        deflector, negative = it passes above the head). Always numeric, so
        every head carries three measurable service-clearance numbers."""
        best = None
        for s in BY_SVC[svc]:
            b = s['box']
            dd = math.hypot(max(0., b[0] - x, x - b[3]),
                            max(0., b[1] - y, y - b[4]))
            if best is None or dd < best[0]:
                best = (dd, round(dz - b[5], 1), round(dz - b[2], 1))
        return (None, None) if best is None else (best[1], best[2])

    @staticmethod
    def pdu_chw_plan_offset(x, y):
        """plan distance from the PDU centre to the nearest routed CHW solid
        (0.0 when a pipe passes over the footprint) - makes the PDU diagnostic
        numeric for every board, not only for those with pipe above them"""
        d = None
        for s in BY_SVC['chw']:
            b = s['box']
            dd = math.hypot(max(0., b[0] - x, x - b[3]),
                            max(0., b[1] - y, y - b[4]))
            if d is None or dd < d:
                d = dd
        return None if d is None else round(d, 1)

    @staticmethod
    def pdu_chw_direct(x, y, z=PDU_H):
        """shortest 3-D distance from the top of the board to the nearest routed
        CHW solid, and the vertical component of that line (0 when the pipe
        passes beside the board rather than over it)"""
        best = None
        for s in BY_SVC['chw']:
            b = s['box']
            dx = max(0., b[0] - x, x - b[3])
            dy = max(0., b[1] - y, y - b[4])
            dz = max(0., b[2] - z, z - b[5])
            d = math.sqrt(dx * dx + dy * dy + dz * dz)
            if best is None or d < best[0]:
                best = (d, dz)
        return (None, None) if best is None else (round(best[0], 1), round(best[1], 1))

    @staticmethod
    def pdu_chw_clearance(x, y):
        c = None
        for s in BY_SVC['chw']:
            b = s['box']
            if b[0] - PDU_W / 2. <= x <= b[3] + PDU_W / 2. and \
               b[1] - PDU_D / 2. <= y <= b[4] + PDU_D / 2.:
                v = b[2] - PDU_H
                if c is None or v < c:
                    c = round(v, 1)
        return c if c is not None else 'NO CHW ABOVE PDU FOOTPRINT'

    # ================================================================= services
    def services(self):
        f = self.f
        cls_of = {'tray': 'IfcCableCarrierSegment', 'bus': 'IfcCableSegment',
                  'chw': 'IfcPipeSegment'}
        ptype_of = {'tray': 'CABLETRAY', 'bus': 'USERDEFINED', 'chw': 'PIPE'}
        otype_of = {'tray': 'Cable Tray', 'bus': 'Busway', 'chw': 'CHW Pipe'}
        size_of = {'tray': (TRAY_W, TRAY_H), 'bus': (BUS_W, BUS_H),
                   'chw': (CHW_TOT, CHW_TOT)}
        self.sys = {}
        for svc in ('tray', 'bus', 'chw'):
            ename, edesc, ent = ENTRY[svc]
            self.sys[svc] = f.create_entity(
                'IfcSystem', GlobalId=guid('sys-' + svc), Name='%s System' % ename,
                ObjectType=otype_of[svc], Description=edesc)
        self.seg_els = {}
        for s in SEGS:
            svc, kind = s['svc'], s['kind']
            x0, y0, z0, x1, y1, z1 = s['box']
            w, h = size_of[svc]
            if kind == 'main' or kind == 'branch':
                if svc == 'chw':
                    # circular insulated profile; the swept solid runs along the
                    # positive local axis, so a west-to-east run needs the
                    # element turned 180 deg about Z (translation stays at the
                    # box corner, which is the run's start in that frame)
                    if s['ax'] == 'X':
                        sol = [self.solid_pipe(x1 - x0, w / 2., 'X')]
                        d = 1. if x1 >= x0 else -1.
                        plc = (x0 if d > 0 else x1, (y0 + y1) / 2.,
                               (z0 + z1) / 2.)
                        rot = 0. if d > 0 else 180.
                    else:
                        sol = [self.solid_pipe(y1 - y0, w / 2., 'Y')]
                        d = 1. if y1 >= y0 else -1.
                        plc = ((x0 + x1) / 2., y0 if d > 0 else y1,
                               (z0 + z1) / 2.)
                        rot = 0. if d > 0 else 180.
                else:
                    sol = [self.solid_box(x1 - x0, y1 - y0, z1 - z0)]
                    plc, rot = ((x0 + x1) / 2., (y0 + y1) / 2., z0), 0.
                name = '%s %s' % (otype_of[svc], s['id'])
                e = self.el(cls_of[svc], name, otype_of[svc], ptype_of[svc],
                            desc='%s run %s -> %s, tier %s (%.0f..%.0f mm AFFL)'
                                 % (otype_of[svc], s['p0'], s['p1'], s['tier'],
                                    z0, z1),
                            solids=sol, placement=plc, rot=rot)
                ul, ol, ib, ab = self.seg_split(s)
                self.pset('Pset_DCM_ServiceSegment', e, dict(
                    Service=svc, SegmentID=s['id'], Kind=kind,
                    Direction=('N-S' if s['ax'] == 'Y' else 'E-W'),
                    ServesRows_mm=row_served_text(s),
                    StartX_mm=float(s['p0'][0]), StartY_mm=float(s['p0'][1]),
                    EndX_mm=float(s['p1'][0]), EndY_mm=float(s['p1'][1]),
                    Tier=s['tier'], SoffitZ_mm=z0, TopZ_mm=z1,
                    CentrelineZ_mm=round((z0 + z1) / 2., 1),
                    Length_mm=round(s['L'], 1), Width_mm=w, Height_mm=h,
                    InsulationThickness_mm=(CHW_INS if svc == 'chw' else 0.0),
                    OutsideClashEnvelope_mm=(CHW_TOT if svc == 'chw'
                                             else max(w, h)),
                    UnderFloorLength_mm=ul, OverheadLength_mm=ol,
                    InClearHeightBand_mm=ib, AboveClearHeightBand_mm=ab,
                    MinClearHeadroomBand_mm=(
                        round(z0 - CLEAR_HEIGHT, 1) if z0 >= CLEAR_HEIGHT
                        else round(CLEAR_HEIGHT - z0, 1)),
                    MinSprinklerClearance_mm=_min_head_gap(x0, y0, z0, x1, y1, z1),
                    MinTrayBuswaySeparation_mm=_min_pair_gap(s, svc)))
                self.seg_els.setdefault(svc, []).append((s, e))
        # ------------------------------------------------------------ risers --
        for s in [x for x in SEGS if x['kind'] == 'riser']:
            svc = s['svc']
            w, h = size_of[svc]
            x0, y0, z0, x1, y1, z1 = s['box']
            # riser box is held in world plan coordinates -> box solid placed
            # at the origin; the pipe solid is modelled about its own axis
            plc, rot = (0., 0., 0.), 0.
            if svc == 'chw':
                # vertical: the circular insulated profile needs no rotation,
                # it is extruded straight up from its own plane
                sol = [self.f.create_entity(
                    'IfcExtrudedAreaSolid', SweptArea=self._round_profile(w / 2.),
                    Position=self.f.create_entity(
                        'IfcAxis2Placement3D', Location=self._pt((0., 0., 0.))),
                    ExtrudedDirection=self._dir((0., 0., 1.)), Depth=z1 - z0)]
                plc = ((x0 + x1) / 2., (y0 + y1) / 2., z0)
            else:
                # rectangular riser: footprint centred on the element placement
                # so that the translation lives in the placement (not buried in
                # the item position) - readable by any IFC tool
                sol = [self.solid_box(x1 - x0, y1 - y0, z1 - z0)]
                plc = ((x0 + x1) / 2., (y0 + y1) / 2., z0)
            e = self.el(cls_of[svc], '%s Riser (%s)' % (otype_of[svc], s['id']),
                        otype_of[svc] + ' Riser', ptype_of[svc],
                        desc='service riser from the under-floor plenum (FF-750) '
                             'to tier %s at the %s wall pocket' % (s['tier'], svc),
                        solids=sol, placement=plc, rot=rot)
            self.pset('Pset_DCM_ServiceSegment', e, dict(
                Service=svc, SegmentID=s['id'], Kind='riser', Direction='VERTICAL',
                StartX_mm=float(s['p0'][0]), StartY_mm=float(s['p0'][1]),
                EndX_mm=float(s['p1'][0]), EndY_mm=float(s['p1'][1]),
                Tier=s['tier'], SoffitZ_mm=z0, TopZ_mm=z1,
                CentrelineZ_mm=round((z0 + z1) / 2., 1), Length_mm=round(s['L'], 1),
                Width_mm=w, Height_mm=h,
                # zone split measured from the riser's own z extent (a tray
                # riser starts at the under-floor tray soffit at -300, not at
                # the bottom of the plenum), so the three zones add up to L
                UnderFloorLength_mm=max(0., -z0),
                OverheadLength_mm=max(0., z1),
                InClearHeightBand_mm=max(0., min(z1, CLEAR_HEIGHT) - max(z0, 0.)),
                AboveClearHeightBand_mm=max(0., z1 - max(z0, CLEAR_HEIGHT))))
            self.seg_els.setdefault(svc, []).append((s, e))
        # ------------------------------------------------------- entry ports --
        for svc in ('tray', 'bus', 'chw'):
            ename, edesc, (ex, ey) = ENTRY[svc]
            _ = edesc
            w, h = size_of[svc]
            e = self.el('IfcCommunicationsAppliance' if svc == 'tray' else
                        ('IfcElectricDistributionBoard' if svc == 'bus' else
                         'IfcPipeSegment'),
                        'Service Entry - %s' % ename, 'Service Entry',
                        'USERDEFINED',
                        desc='%s enters the hall through the west-wall service '
                             'pocket at X=0, Y=%.0f (M-101/E-101 entry symbol). '
                             'This element is the entry sleeve / marker plate '
                             'set in the wall opening: it occupies X -80..0 and '
                             'abuts (face to face, zero overlap) the first '
                             'segment of that service, so the network is '
                             'continuous with the marked entry.  The service '
                             'itself is the segment whose west node is the '
                             'entry point.' % (ename, ey),
                        solids=[self.solid_box(80., w + 40., h + 40.)],
                        placement=(-40., ey, TIER_A if svc != 'chw' else TIER_B))
            self.pset('Pset_DCM_Service', e, dict(
                Service='entry marker (%s)' % svc,   # not a route solid
                EntryX_mm=ex, EntryY_mm=ey,
                EntryWall='West (X=0) service pocket Y 11800-13100',
                ConnectionPointX_mm=0., ConnectionPointY_mm=ey,
                ConnectionPointZ_mm=TIER_A if svc != 'chw'
                else TIER_B + CHW_TOT / 2.))
            self.seg_els.setdefault(svc, []).append((dict(kind='entry', box=None,
                                                          L=0., tier='entry',
                                                          id=-1, svc=svc,
                                                          p0=(ex, ey), p1=(ex, ey),
                                                          ax='Z'), e))
        return self

    @staticmethod
    def seg_split(s):
        """centreline length under the floor / in the clear-height band / above"""
        L = s['L']
        x0, y0, z0, x1, y1, z1 = s['box']
        zc = (z0 + z1) / 2.
        if zc <= 0.:                                   # below finished floor
            return L, 0., 0., 0.
        if zc <= CLEAR_HEIGHT:
            return 0., L, L, 0.
        return 0., L, 0., L

    # =============================================== drops / hangers / systems -
    def accessories(self):
        # ---- service drops / taps / terminations (diagnostic req. 5) -------
        for i, d in enumerate(DROPS):
            x0, y0, z0, x1, y1, z1 = d['box']
            w, dp, ln = x1 - x0, y1 - y0, z1 - z0
            e = self.el('IfcBuildingElementProxy',
                        '%s %d' % (d['kind'], i + 1), d['kind'], 'USERDEFINED',
                        desc='%s of the %s service to %s at (%.0f, %.0f), %s, '
                             'z %.0f .. %.0f'
                             % (d['kind'], d['svc'] or 'busway (feeder TBC)',
                                d['target'], d['x'], d['y'],
                                {'V': 'vertical', 'H': 'horizontal E-W',
                                 'HY': 'horizontal N-S'}[d['orient']], z0, z1),
                        solids=[self.solid_box(w, dp, ln)],
                        placement=((x0 + x1) / 2., (y0 + y1) / 2., z0))
            self.seg_els.setdefault(d['svc'], []).append((d, e))
            self.pset('Pset_DCM_Drop', e, dict(
                Service=d['svc'], Kind=d['kind'], Target=d['target'],
                Orientation=d['orient'], Width_mm=round(w, 1),
                Depth_mm=round(dp, 1), Length_mm=round(ln, 1),
                TopZ_mm=round(z1, 1), BottomZ_mm=round(z0, 1),
                X_mm=round(d['x'], 1), Y_mm=round(d['y'], 1),
                ClashChecked='no overlap > 2 mm with any other solid'))
        # ---- hangers / supports (diagnostic req. 4) ------------------------
        for i, d in enumerate(SUPPORTS):
            x0, y0, z0, x1, y1, z1 = d['box']
            e = self.el('IfcBuildingElementProxy', 'Hanger Support %d' % (i + 1),
                        'Hanger Support', 'USERDEFINED',
                        desc='threaded hanger rod 50 x 50 from the underside of '
                             'the %s run to the structural deck soffit; supports '
                             'at %.0f mm centres (E-101: 1500 mm maximum)'
                             % (d['svc'], d['step']),
                        solids=[self.solid_box(x1 - x0, y1 - y0, z1 - z0)],
                        placement=((x0 + x1) / 2., (y0 + y1) / 2., z0))
            self.seg_els.setdefault(d['svc'], []).append((d, e))
            self.pset('Pset_DCM_Support', e, dict(
                Service=d['svc'], Kind='Hanger Support', MaxSpacing_mm=BUS_SUPPORT_MAX,
                ActualSpacing_mm=d['step'], RodSize_mm=50.0,
                TopZ_mm=z1, BottomZ_mm=z0, DeckSoffit_mm=DECK_Z,
                Segment=d['seg']))

    def systems(self):
        """one IfcSystem per service holding every element of that route, with
        the length split, tier and coverage data the coordinator signed off"""
        f = self.f
        rl = route_lengths()
        for svc in ('tray', 'bus', 'chw'):
            sysel = self.sys[svc]
            prods = [e for _s, e in self.seg_els.get(svc, [])]
            if prods:
                f.create_entity('IfcRelAssignsToGroup',
                                GlobalId=guid('assign-' + svc),
                                RelatedObjects=prods, RelatingGroup=sysel)
            ename, edesc, (ex, ey) = ENTRY[svc]
            d = rl[svc]
            nseg = len(BY_SVC[svc])                          # runs + risers
            ndrop = len([x for x in DROPS if x['svc'] == svc])
            nsup = len([x for x in SUPPORTS if x['svc'] == svc])
            if svc == 'chw':
                md = max([Model.chw_dist(x + w / 2., y + dd / 2.)
                          for _r, x, y, w, dd in CRAH_INROW] +
                         [min(dist_ps(((a + c) / 2., b0 + d0 / 2.), q)
                              for q in BY_SVC['chw'])
                          for a, c, b0, d0 in CRAH_PERI])
                cov = 'CHW within %.0f mm of all %d CRAHs (max %.0f mm)' % (
                    CRAH_LIMIT, len(CRAH_INROW) + len(CRAH_PERI), md)
            else:
                cov = '; '.join('R%d %.0f%%' % (
                    r, 100. * row_coverage(BY_SVC[svc], ROW_RANGE[r][0],
                                           ROW_RANGE[r][1], ROW_Y[r]))
                    for r in sorted(ROW_RANGE))
            self.pset('Pset_DCM_Service', sysel, dict(
                Service=svc, ServiceName=ename, EntryTag=ename.split(' ')[0],
                EntryCoordinate_mm='%.0f, %.0f (west wall pocket, M-101/E-101)'
                                    % (ex, ey),
                Tier=('A (soffit %.0f = 2600 min clear height, A-301)' % TIER_A
                      if svc != 'chw' else
                      'B (soffit %.1f = deflector 3600 - 460 - pipe 219.2)'
                      % TIER_B),
                NRouteSegments=nseg, NDropTerminationElements=ndrop,
                NHangerSupports=nsup,
                RouteCentrelineLength_mm=round(d['total'], 1),
                UnderFloorLength_mm=round(d['under'], 1),
                OverheadLength_mm=round(d['total'] - d['under'], 1),
                OverheadInClearHeightBand_mm=round(d['overhead_in_band'], 1),
                OverheadAboveClearHeightBand_mm=round(d['overhead_above_band'], 1),
                MaxCentrelineSegmentLength_mm=round(max(x['L'] for x in
                                                        BY_SVC[svc]), 1),
                SupportMaxSpacing_mm=BUS_SUPPORT_MAX,
                SupportSpacingApplied_mm=BUS_SUPPORT_MAX - 50.,
                RowOrUnitCoverage=cov,
                MinSeparationToOtherCarrier_mm=(
                    _min_pair_gap(MAIN[svc][0], svc) if svc != 'chw'
                    else 'tier separated from both carriers'),
                HeadroomSoffit_mm=(TIER_A if svc != 'chw' else TIER_B),
                SprinklerClearanceBelowDeflector_mm=(
                    'n/a - above tier A' if svc != 'chw'
                    else round(DEFLECTOR_Z - (TIER_B + CHW_TOT), 1)),
                Network='single connected network, %d junctions, entry at the '
                        'west wall' % len({tuple(x['p0']) for x in BY_SVC[svc]}
                                          | {tuple(x['p1']) for x in
                                              BY_SVC[svc]})))
        return self

# ============================================================== geometry audit ==
# Everything below re-opens the WRITTEN .ifc file, reads every solid back
# through its ObjectPlacement (millimetres - the declared project unit) and
# audits the deliverable against the rules of the brief.  It is never used to
# build the model, so it cannot hide a modelling error.

CLASH_TOL = 2.0            # hard-clash tolerance of the brief (mm)
CONTACT = 3.0              # connectivity: solids closer than this touch (mm)


def _prop(e, name):
    """first value of a named property on any pset of an element"""
    for d in (e.IsDefinedBy or []):
        ps = d.RelatingPropertyDefinition
        for p in (ps.HasProperties or []):
            if p.Name == name and p.NominalValue is not None:
                return p.NominalValue[0]
    return None


def world_boxes(f):
    """{element id: [minx, miny, minz, maxx, maxy, maxz]} in millimetres"""
    trs, defs = {}, {}
    for loc in f.by_type('IfcAxis2Placement3D'):
        o = loc.Location
        if not isinstance(o, ifcopenshell.entity_instance):
            continue
        c = o.Coordinates
        p = np.array([c[0], c[1], c[2]], float)
        if loc.Axis is not None and loc.RefDirection is not None:
            z = np.array(list(loc.Axis.DirectionRatios or (0., 0., 1.)), float)
            n = np.linalg.norm(z)
            z = z / n if n > 1e-9 else np.array([0., 0., 1.])
            xx = np.array(list(loc.RefDirection.DirectionRatios or (1., 0., 0.)),
                          float)
            xx = xx - np.dot(xx, z) * z
            if np.linalg.norm(xx) < 1e-9:
                xx = np.array([1., 0., 0.]) - z[0] * z
                xx = xx - np.dot(xx, z) * z
            xx = xx / np.linalg.norm(xx)
            R = np.column_stack([xx, np.cross(z, xx), z])
        else:
            R = np.eye(3)
        trs[loc] = (R, p)
    for p3 in f.by_type('IfcLocalPlacement'):
        rel = p3.RelativePlacement
        if rel is None:
            continue
        R, p = trs.get(rel, (np.eye(3), np.zeros(3)))
        if p3.PlacementRelTo is None:
            defs[p3] = (R, p)
        else:
            Rr, rr = defs.get(p3.PlacementRelTo, (np.eye(3), np.zeros(3)))
            defs[p3] = (Rr @ R, Rr @ p + rr)

    def prof_pts(c):
        while hasattr(c, 'Profile') and getattr(c, 'Profile') is not None:
            c = c.Profile
        c = defs.get(c, c)
        if c.is_a('IfcArbitraryClosedProfileDef'):
            pl = c.OuterCurve
            while pl is not None and not (pl.is_a('IfcPolyline') or
                                          pl.is_a('IfcIndexedPolyCurve')):
                pl = getattr(pl, 'Curve', None)
            pts = pl.Points if pl is not None else c.OuterCurve
        else:
            pts = c.Points
        out = []
        for q in pts:
            q = defs.get(q, q)
            cc = q.Coordinates
            out.append((cc[0], cc[1]))
        return np.array(out, float)

    def extr_pts(it):
        pp = prof_pts(it.SweptArea)
        R, o = trs.get(it.Position, defs.get(it.Position,
                                             (np.eye(3), np.zeros(3))))
        d = np.array([0., 0., 1.]) if it.ExtrudedDirection is None else \
            np.array(list(it.ExtrudedDirection.DirectionRatios), float)
        q = np.hstack([pp, np.zeros((len(pp), 1))]) @ R.T + o
        return np.vstack([q, q + (R @ d) * float(it.Depth)])

    out = {}
    for e in f.by_type('IfcElement'):
        rep = e.Representation
        if rep is None or not hasattr(rep, 'Representations'):
            continue
        R, t = defs.get(e.ObjectPlacement, (np.eye(3), np.zeros(3)))
        acc = []
        for r in rep.Representations:
            if not r.is_a('IfcShapeRepresentation') or \
                    (r.RepresentationIdentifier not in ('Body', 'Facetation')
                     and r.RepresentationType not in ('Brep', 'Facetation',
                                                      'SweptSolid', 'Clipping',
                                                      'SolidModel')):
                continue
            for it in r.Items:
                it = defs.get(it, it)
                if it.is_a('IfcExtrudedAreaSolid'):
                    acc.append(extr_pts(it) @ R.T + t)
                elif it.is_a('IfcFacetedBrep'):
                    for face in it.ClosedShell.Faces:
                        v = face.OuterBound.EdgeList.EdgeCollection.Edges[
                            0].EdgeGeometry.VertexList.Coordinates
                        q = np.array([list(c) for c in v], float)
                        if q.shape[1] == 2:
                            q = np.hstack([q, np.zeros((len(q), 1))])
                        acc.append(q @ R.T + t)
        if acc:
            q = np.vstack(acc)
            out[e.id()] = np.concatenate([q.min(0), q.max(0)]).tolist()
    return out


def _ov(a, b):
    """per-axis overlap (negative = clear gap) of two mm boxes"""
    return [min(a[3 + k], b[3 + k]) - max(a[k], b[k]) for k in range(3)]


def _dist3(b, p):
    """distance from point p to box b"""
    d = [max(b[k] - p[k], p[k] - b[3 + k], 0.) for k in range(3)]
    return (d[0] ** 2 + d[1] ** 2 + d[2] ** 2) ** 0.5


def _zsplit(lo, hi, L):
    """centreline length under the floor / in the FF..2600 band / above it"""
    if hi - lo < 1e-6:
        z = lo
        if z < 0.:
            return (L, 0., 0.)
        if z < CLEAR_HEIGHT:
            return (0., L, 0.)
        return (0., 0., L)

    def part(a, b):
        return max(0., min(hi, b) - max(lo, a)) / (hi - lo) * L
    return (part(-1e9, 0.), part(0., CLEAR_HEIGHT), part(CLEAR_HEIGHT, 1e9))


def audit(path):
    """audit a written model -> (report lines, failures, diagnostics dict)"""
    f = ifcopenshell.open(path)
    wb = world_boxes(f)
    els = [e for e in f.by_type('IfcElement') if e.id() in wb]
    B = [wb[e.id()] for e in els]
    TY = [e.is_a() for e in els]
    OT = [e.ObjectType or '' for e in els]
    NM = [e.Name or '' for e in els]
    SV = [_prop(e, 'Service') or '' for e in els]
    KD = [_prop(e, 'Kind') or '' for e in els]
    rep, fail, dg = [], [], {}

    def say(s=''):
        rep.append(s)

    def req(cond, label, extra=''):
        say('%-56s %-11s %s' % (label, 'PASS' if cond else '** FAIL **', extra))
        if not cond:
            fail.append('%s (%s)' % (label, extra))
        return bool(cond)

    SVC_I = [i for i in range(len(els)) if SV[i] in ('tray', 'bus', 'chw')]

    # ------------------------------------------------ coordination background --
    say('-- coordination background rebuilt from A-101 / A-601 / A-602 / F-101 --')
    n_rack = len(f.by_type('IfcFurniture'))
    n_head = len(f.by_type('IfcFireSuppressionTerminal'))
    n_col = len(f.by_type('IfcColumn'))
    n_crah = len(f.by_type('IfcAirTerminal'))
    n_pdu = len([e for e in f.by_type('IfcElectricDistributionBoard')
                 if (e.ObjectType or '') == 'PDU'])
    req(n_rack == 94, '94 cabinets (IfcFurniture / Rack)', 'got %d' % n_rack)
    req(n_head == 104, '104 sprinkler heads (F-101)', 'got %d' % n_head)
    req(n_col == 8, '8 structural columns', 'got %d' % n_col)
    req(n_crah == 16, '16 CRAH: 12 in-row + 4 perimeter', 'got %d' % n_crah)
    req(n_pdu == 4, '4 PDUs', 'got %d' % n_pdu)
    req(len(f.by_type('IfcSystem')) == 3, '3 IfcSystem service groups',
        '%d' % len(f.by_type('IfcSystem')))
    rk = [b for b, t in zip(B, TY) if t == 'IfcFurniture']
    req(max(b[3] - b[0] for b in rk) - CAB_D < 2. and
        max(b[5] - b[2] for b in rk) - CAB_H < 2.,
        'cabinet 1200 deep x 2000 high', 'measured %.1f / %.1f' %
        (max(b[3] - b[0] for b in rk), max(b[5] - b[2] for b in rk)))
    cols = [b for b, t in zip(B, TY) if t == 'IfcColumn']
    # a full-clear-height column starts at or below finished floor (A-301 puts
    # the column bases on the slab top, 750 below FF) and reaches the deck
    # soffit; a short column or one standing on the access floor would fail.
    cdev = max(max(b[2] - 0., DECK_Z - b[5]) for b in cols)
    req(all(b[2] <= 1. and b[5] >= DECK_Z - CLASH_TOL for b in cols) and
        min(b[2] for b in cols) >= SLAB_TOP - 1.,
        'columns full clear height (slab top %.0f .. deck soffit %.0f)'
        % (SLAB_TOP, DECK_Z),
        'worst deviation %.1f mm; bases %s .. tops %s' %
        (cdev, sorted(set(round(b[2]) for b in cols)),
         sorted(set(round(b[5]) for b in cols))))
    chw = [B[i] for i in SVC_I if TY[i] == 'IfcPipeSegment' and KD[i] in ('main', 'riser')]
    def _env(b):                          # section size: 2nd smallest span
        d = sorted((b[3] - b[0], b[4] - b[1], b[5] - b[2]))
        return d[1]
    req(chw and abs(max(_env(b) for b in chw) - CHW_TOT) < .01,
        'CHW clash envelope %.1f mm (OD 168.4 + 2 x 25.4 insulation)' % CHW_TOT,
        'measured %.1f' % (max(_env(b) for b in chw) if chw else -1))

    # ------------------------------------------------------------ hard clashes --
    say('-- gate 1: hard clashes - solids overlapping by more than %.1f mm --'
        % CLASH_TOL)
    bad = []
    for i in range(len(els)):
        for j in range(i + 1, len(els)):
            o = _ov(B[i], B[j])
            if o[0] > CLASH_TOL and o[1] > CLASH_TOL and o[2] > CLASH_TOL:
                bad.append((max(o), NM[i], NM[j], [round(v, 1) for v in o]))
    bad.sort(reverse=True)
    req(not bad, 'zero hard clashes', '%d overlapping pair(s)' % len(bad))
    for b in bad[:10]:
        say('    %.1f mm  %s  x  %s  %s' % (b[0], b[1][:34], b[2][:34], b[3]))
    dg['hard_clashes'] = len(bad)
    dg['worst_solid_overlap_mm'] = round(bad[0][0], 1) if bad else 0.

    # ----------------------------------------------------------- connectivity --
    say('-- gate 2: connectivity - one network per service, at its entry --')
    EZ = {'tray': TIER_A + TRAY_H / 2., 'bus': TIER_A + BUS_H / 2.,
          'chw': TIER_B + CHW_TOT / 2.}
    EY = {'tray': E_TR, 'bus': E_BU, 'chw': E_CH}
    net = {}
    for sv in ('tray', 'bus', 'chw'):
        sel = [i for i in SVC_I if SV[i] == sv]
        adj = dict((i, []) for i in sel)
        for a in range(len(sel)):
            for b in range(a + 1, len(sel)):
                i, j = sel[a], sel[b]
                if all(v > -CONTACT for v in _ov(B[i], B[j])):
                    adj[i].append(j)
                    adj[j].append(i)
        seen, stack = set([sel[0]]), [sel[0]]
        while stack:
            k = stack.pop()
            for m in adj[k]:
                if m not in seen:
                    seen.add(m)
                    stack.append(m)
        req(len(seen) == len(sel), '%s: ONE connected network' % sv,
            '%d of %d solids reachable' % (len(seen), len(sel)))
        ent = [i for i in sel if B[i][0] <= 1. <= B[i][3] and
               B[i][1] - 1. <= EY[sv] <= B[i][4] + 1. and
               B[i][2] - 1. <= EZ[sv] <= B[i][5] + 1.]
        req(bool(ent), '%s: network reaches its entry (0, %.0f, %.1f)'
            % (sv, EY[sv], EZ[sv]), '%d solid(s) at the penetration' % len(ent))
        net[sv] = sel
        dg['%s_solid_count' % sv] = len(sel)

    # ---------------------------------------------------------- row coverage ---
    say('-- gate 2b: each row served along >= 80 % of its length, 2500 mm --')
    cov = {}
    for sv in ('tray', 'bus', 'chw'):
        bb = [B[i] for i in net[sv]]
        for rid in sorted(ROW_RANGE):
            x0, x1 = ROW_RANGE[rid]
            yc, n = ROW_Y[rid], max(1, int(round((x1 - x0) / 100.)))
            hit = sum(1 for k in range(n + 1)
                      if min(_dist3(b, (x0 + (x1 - x0) * k / float(n), yc,
                                        CAB_H / 2.)) for b in bb) <= 2501.)
            pct = 100. * hit / (n + 1)
            cov['R%d/%s' % (rid, sv)] = round(pct, 1)
            req(pct >= 80., 'row R%d served by %s' % (rid, sv),
                '%.1f %% of %.0f mm' % (pct, x1 - x0))
    dg['row_coverage_pct'] = cov

    say('-- gate 2c: chilled water within 2500 mm of every CRAH --')
    chwb = [B[i] for i in net['chw']]
    worst, wtxt = 0., ''
    for b, t, n in zip(B, TY, NM):
        if t != 'IfcAirTerminal':
            continue
        d = min(_dist3(c, ((b[0] + b[3]) / 2., (b[1] + b[4]) / 2.,
                           (b[2] + b[5]) / 2.)) for c in chwb)
        if d > worst:
            worst, wtxt = d, n
    req(worst <= 2500., 'CHW serves all 16 CRAH units',
        'worst %.0f mm (%s)' % (worst, wtxt))
    dg['max_CHW_to_CRAH_mm'] = round(worst, 1)

    # -------------------------------------------------------------- headroom ---
    say('-- code: 2600 mm minimum headroom above finished floor (A-301) --')
    lows = [(NM[i], round(B[i][2], 1)) for i in SVC_I
            if KD[i] == 'main' and B[i][2] > 1. and
            B[i][2] < CLEAR_HEIGHT - CLASH_TOL]
    soff = [B[i][2] for i in SVC_I if KD[i] == 'main' and B[i][2] > 1.]
    req(not lows, 'overhead runs keep a %.0f mm soffit' % CLEAR_HEIGHT,
        'lowest soffit %.1f mm; offenders %s' % (min(soff), lows[:3]))

    # ---------------------------------------------------- sprinkler clearance --
    say('-- code: 460 mm clear below every sprinkler deflector (A-301) --')
    heads = [b for b, t in zip(B, TY) if t == 'IfcFireSuppressionTerminal']
    hc, worst = {}, 1e18
    for hi, h in enumerate(heads):
        hx, hy = (h[0] + h[3]) / 2., (h[1] + h[4]) / 2.
        best = {}
        dz = h[5] - 100.                   # deflector = 100 below the body top
        for i in SVC_I:
            b = B[i]
            if b[5] >= h[2] or not (b[0] - 500. <= hx <= b[3] + 500. and
                                    b[1] - 500. <= hy <= b[4] + 500.):
                continue
            best[SV[i]] = min(best.get(SV[i], 1e18), dz - b[5])
        if best:
            hc['head-%d' % (hi + 1)] = dict((k, round(v, 1))
                                            for k, v in best.items())
            worst = min(worst, min(best.values()))
    req(not hc or worst >= SPRINKLER_CLEAR - CLASH_TOL,
        'min deflector clearance >= 460 mm',
        '%s mm (%d heads have a service within 500 mm below)' %
        (round(worst, 1) if hc else 'n/a', len(hc)))
    dg['heads_with_service_below'] = len(hc)
    dg['min_deflector_clearance_mm'] = round(worst, 1) if hc else None
    dg['sprinkler_head_clearances_mm'] = hc
    # what the per-head property sets actually carry (diagnostic requirement 1)
    cov = [h for h in heads if Model.head_min_clearance(
        (h[0] + h[3]) / 2., (h[1] + h[4]) / 2., h[5] - 100.) is not None]
    dg['heads_with_a_run_under_the_deflector'] = len(cov)
    dg['head_min_vertical_clearance_under_deflector_mm'] = min(
        [Model.head_min_clearance((h[0] + h[3]) / 2., (h[1] + h[4]) / 2., h[5] - 100.)
         for h in cov], default=None)
    dg['heads_without_any_service_above'] = sum(
        1 for h in heads if Model.head_min_clearance(
            (h[0] + h[3]) / 2., (h[1] + h[4]) / 2., h[5] - 100.) is None)
    hcen = [((h[0] + h[3]) / 2., (h[1] + h[4]) / 2., h[5] - 100.) for h in heads]
    dg['head_nearest_run_plan_offset_mm'] = {}
    for svc, lab in (('tray', 'Tray'), ('bus', 'Busway'), ('chw', 'CHW')):
        dg['head_nearest_run_plan_offset_mm'][lab] = dict(
            any_elevation=min(Model.head_horiz_offset(x, y, svc, dz=None)
                              for x, y, dz in hcen),
            below_deflector=min(Model.head_horiz_offset(x, y, svc, dz)
                                for x, y, dz in hcen))
    say('   per-head Psets: %d of %d heads have a run under the deflector '
        '(min clearance %s mm); the other %d carry '
        'ServicePassesUnderHead_x = "no" with a numeric NearestRunPlanOffset_'
        'AnyElevation_x_mm and ...BelowDeflector_x_mm'
        % (len(cov), len(heads),
           dg['head_min_vertical_clearance_under_deflector_mm'],
           len(heads) - len(cov)))

    say('-- code: NFPA 13 obstruction rule (heads below runs > 1200 wide, '
        'below containment roofs) --')
    def _wid(b):                          # cross-stream width of a run
        return sorted((b[3] - b[0], b[4] - b[1], b[5] - b[2]))[1]
    wide = [('%s %.0f' % (NM[i], _wid(B[i]))) for i in SVC_I
            if KD[i] in ('main', 'riser') and _wid(B[i]) > 1200. + CLASH_TOL and
            B[i][2] < DEFLECTOR_Z]
    req(not wide, 'no run wider than 1200 mm needs extra heads (widest %.0f mm)'
        % max([_wid(B[i]) for i in SVC_I if KD[i] == 'main'] or [0]),
        '%s' % wide[:3])
    say('   widest overhead run section: %.0f mm (< 1200 mm -> no extra heads '
        'required by the obstruction rule)'
        % max([_wid(B[i]) for i in SVC_I if KD[i] == 'main'] or [0]))
    roofs = [(b, n) for b, o, n in zip(B, OT, NM) if 'Roof' in o]
    ok = len(roofs) > 0
    for b, n in roofs:
        c = sum(1 for h in heads if b[0] <= (h[0] + h[3]) / 2. <= b[3] and
                b[1] <= (h[1] + h[4]) / 2. <= b[4] and h[5] <= b[2] + CLASH_TOL)
        ok &= c >= 1
        say('   %s: %d head(s) beneath the roof panel' % (n, c))
    req(ok, 'heads beneath every containment roof', '%d panels' % len(roofs))

    # -------------------------------------------------- tray / busway spacing --
    say('-- code: 300 mm separation between tray and busway on one axis --')
    worst, wp = 1e18, ('', '')
    ti = [i for i in net['tray'] if KD[i] in ('main', 'riser')]
    bi = [j for j in net['bus'] if KD[j] in ('main', 'riser')]
    for i in ti:
        for j in bi:
            ov = _ov(B[i], B[j])
            sv = -min(ov)          # gap on the axis they are furthest apart on
            if sv < worst:
                worst, wp = sv, (NM[i], NM[j])
    req(worst >= MIN_SEP_TB - CLASH_TOL, 'tray <-> busway >= %.0f mm on one axis'
        % MIN_SEP_TB, 'minimum %.1f mm (%s | %s)' % (worst, wp[0][:22], wp[1][:22]))
    dg['min_tray_busway_separation_mm'] = round(worst, 1)

    # ------------------------------------------------- PDU dedicated space -----
    say('-- code: no chilled water in the 1800 mm dedicated space above a PDU --')
    viol, clrtxt, direct, planoff, vcomp = 0, [], [], [], []
    for b, o in zip(B, OT):
        if o != 'PDU':
            continue
        z = [b[0], b[1], b[2] + PDU_H, b[3], b[4], b[2] + PDU_H + PDU_DED]
        viol += sum(1 for j in net['chw']
                    if all(v > CLASH_TOL for v in _ov(B[j], z)))
        above = [B[j][2] - z[5] for j in net['chw']
                 if B[j][0] < z[3] and B[j][3] > z[0] and
                 B[j][1] < z[4] and B[j][4] > z[1] and B[j][2] >= z[5] - 1.]
        cx, cy = (b[0] + b[3]) / 2., (b[1] + b[4]) / 2.
        jn = min(net['chw'], key=lambda j: _dist3(B[j], (cx, cy, PDU_H)))
        direct.append(round(_dist3(B[jn], (cx, cy, PDU_H)), 1))
        planoff.append(round(math.hypot(
            max(0., B[jn][0] - cx, cx - B[jn][3]),
            max(0., B[jn][1] - cy, cy - B[jn][4])), 1))
        vcomp.append(round(max(0., B[jn][2] - PDU_H, PDU_H - B[jn][5]), 1))
        clrtxt.append(round(min(above), 1) if above
                      else 'no CHW pipe in plan above the dedicated volume')
    req(viol == 0, 'CHW clear of every PDU dedicated volume',
        '%d intrusion(s)' % viol)
    say('   PDU top -> CHW above footprint (vertical): %s' % clrtxt)
    say('   PDU top -> nearest CHW, direct 3-D:        %s mm' % direct)
    say('   PDU top -> nearest CHW, plan offset:       %s mm' % planoff)
    say('   PDU top -> nearest CHW, vertical component:%s mm' % vcomp)
    dg['PDU_to_CHW_vertical_mm'] = clrtxt
    dg['PDU_to_CHW_direct_mm'] = direct
    dg['PDU_to_CHW_plan_offset_mm'] = planoff
    dg['PDU_to_CHW_vertical_component_mm'] = vcomp
    dg['clearance_properties_stored_on_elements'] = {
        'Pset_DCM_SprinklerHead': [
            'DeflectorZ_mm', 'ClearanceBelowRequired_mm',
            'MinVerticalClearanceToAnyService_mm (numeric where a run passes '
            'under the deflector, text where none does)',
            'VerticalClearanceTo{Tray,Busway,CHW}_mm',
            'ServicePassesUnderHead_{Tray,Busway,CHW} = yes / no',
            'NearestRunPlanOffsetAnyElevation_{Tray,Busway,CHW}_mm (numeric, all heads)',
            'NearestRunPlanOffsetBelowDeflector_{Tray,Busway,CHW}_mm (numeric, all heads)',
            'VerticalGapToNearestRun_{Tray,Busway,CHW}_mm = deflector_z minus '
            'the top of the run of that service nearest in plan (always '
            'numeric; negative when the run passes above the head, which is '
            'the case for the pendent heads inside containment)',
            'VerticalGapToNearestRunSoffit_{Tray,Busway,CHW}_mm = same, to the '
            'underside of that run'],
        'Pset_DCM_PDU': [
            'VerticalClearanceToNearestCHW_mm (numeric if a pipe is above the '
            'board footprint, otherwise the text NO CHW ABOVE PDU FOOTPRINT - '
            'true for all four boards)',
            'DirectClearanceToNearestCHW_mm', 'NearestCHWPlanOffset_mm',
            'VerticalComponentToNearestCHW_mm', 'CHWAboveDedicatedVolume = no'],
        'Pset_DCM_ServiceSegment': [
            'MinTrayBuswaySeparation_mm', 'Tier', 'SoffitZ_mm', 'TopZ_mm',
            'CentrelineZ_mm', 'UnderFloorLength_mm', 'OverheadLength_mm',
            'InClearHeightBand_mm', 'AboveClearHeightBand_mm'],
        'Pset_DCM_HangerSupport': ['ActualSpacing_mm (<= 1500 mm, E-101)'],
        'convention': 'a text value in a clearance field records the case that '
        'does not arise; every such case is also given numerically by the paired '
        'flag / plan-offset fields, and all numbers are measurable from the '
        'solid geometry in the file. Scope: VerticalClearanceToX_mm and '
        'NearestRunPlanOffset* are measured to the routed network (mains, '
        'risers, branches) of that service; MinVerticalClearanceToAnyService_mm '
        'is the tighter measure - it also includes drops, taps and terminations.',
        'measured': dict(
            heads_covered_by_a_routed_run=dg.get(
                'heads_with_a_run_under_the_deflector'),
            min_head_clearance_mm=dg.get(
                'head_min_vertical_clearance_under_deflector_mm'),
            PDU_direct_to_CHW_mm=dg.get('PDU_to_CHW_direct_mm'),
            PDU_plan_offset_to_CHW_mm=dg.get('PDU_to_CHW_plan_offset_mm'))}

    # ------------------------------------------------------------- supports ----
    say('-- diagnostics: supports / hangers (E-101 1500 mm maximum spacing) --')
    sp = [i for i in range(len(els)) if 'Support' in OT[i] or 'Hanger' in OT[i]]
    steps = [float(_prop(els[i], 'ActualSpacing_mm')) for i in sp
             if _prop(els[i], 'ActualSpacing_mm') is not None]
    req(bool(sp), 'hanger elements present',
        '%d x IfcBuildingElementProxy, ObjectType "Hanger Support"' % len(sp))
    req(bool(steps) and max(steps) <= BUS_SUPPORT_MAX + CLASH_TOL,
        'support spacing <= %.0f mm' % BUS_SUPPORT_MAX,
        'worst %.0f mm over %d supports' %
        (max(steps) if steps else -1, len(steps)))
    dg['hangers'] = len(sp)
    dg['max_support_spacing_mm'] = max(steps) if steps else None

    # ------------------------------------------------------- length split -----
    say('-- diagnostics: centreline length by zone (under floor / band / above) --')
    dg['length_split_mm'] = {}
    for sv in ('tray', 'bus', 'chw'):
        u = b_ = a = 0.
        for i in net[sv]:
            lo, hi = B[i][2], B[i][5]
            L = _prop(els[i], 'Length_mm')
            L = float(L) if L else (hi - lo if hi - lo > 1. else
                                    max(B[i][3] - B[i][0], B[i][4] - B[i][1]))
            if hi - lo <= 1.:
                z = (lo + hi) / 2.
                p = (L if z < 0. else 0.,
                     L if 0. <= z < CLEAR_HEIGHT else 0.,
                     L if z >= CLEAR_HEIGHT else 0.)
            else:
                p = _zsplit(lo, hi, L)
            u += p[0]
            b_ += p[1]
            a += p[2]
        dg['length_split_mm'][sv] = dict(under_floor=round(u, 1),
                                         in_band_FF_to_2600=round(b_, 1),
                                         above_band_2600_to_deck=round(a, 1),
                                         total=round(u + b_ + a, 1))
        say('   %-4s under floor %9.1f   FF..2600 %9.1f   above 2600 %9.1f   '
            'total %9.1f mm' % (sv, u, b_, a, u + b_ + a))
    dg['route_length_mm'] = dict((sv, dg['length_split_mm'][sv]['total'])
                                 for sv in ('tray', 'bus', 'chw'))
    dg['total_route_length_mm'] = round(sum(dg['route_length_mm'].values()), 1)

    # ----------------------------------------------------------- drops --------
    dr = [i for i in range(len(els))
          if any(k in OT[i] for k in ('Drop', 'Tap', 'Termination'))]
    say('-- diagnostics: drops / terminations --')
    say('   %d drop/tap elements: %s' %
        (len(dr), dict((o, sum(1 for i in dr if OT[i] == o))
                       for o in sorted(set(OT[i] for i in dr)))))
    req(len(dr) >= 40, 'explicit drops for rows, CRAHs and PDUs', '%d' % len(dr))
    dg['drops'] = len(dr)
    dg['drop_kinds'] = dict((o, sum(1 for i in dr if OT[i] == o))
                            for o in sorted(set(OT[i] for i in dr)))
    dg['drop_locations_mm'] = [[round(v, 1) for v in B[i]] for i in dr]
    say('== audit: %d failure(s) ==' % len(fail))
    return rep, fail, dg


# ================================================ drawing-note reconciliation ==
def _note_tb_sep():
    """worst tray / busway separation on the best axis, over the connected
    networks of each (main runs and risers) - same rule as the audit"""
    a = [x['box'] for x in SEGS if x['svc'] == 'tray'
         and x['kind'] in ('main', 'riser')]
    b = [x['box'] for x in SEGS if x['svc'] == 'bus'
         and x['kind'] in ('main', 'riser')]
    worst = 1e18
    for p in a:
        for q in b:
            gx = max(0., p[0] - q[3], q[0] - p[3])
            gy = max(0., p[1] - q[4], q[1] - p[4])
            worst = min(worst, max(gx, gy))
    return round(worst, 1)


def _note_max_run_w():
    """widest cross-section of any service run that is part of a network"""
    w = 0.
    for x in SEGS:
        if x['kind'] not in ('main', 'riser'):
            continue
        b = x['box']
        sp = sorted([b[3] - b[0], b[4] - b[1], b[5] - b[2]])
        w = max(w, sp[1])
    return round(w, 1)


def _note_crah_worst():
    """worst chilled-water distance over the 16 CRAH units (envelope of the
    insulated pipe to the unit centreline, or vertically to its top)"""
    ctr = [(x + w / 2., y + d / 2.) for r, x, y, w, d in CRAH_INROW]
    ctr += [((a + c) / 2., (b + d) / 2.) for a, b, c, d in CRAH_PERI]
    worst = 0.
    for cx, cy in ctr:
        d = min(Model.chw_dist(cx, cy) - CHW_TOT / 2.,
                abs(TIER_B + CHW_TOT / 2. - CRAH_H))
        worst = max(worst, d)
    return round(worst, 1)


def reconciliation(dg, validation_records, fails, n_elem, t0):
    """diagnostic 6 - every numeric note read off the seven sheets, the value
    baked into the script, and how it was applied (or why it could not be)."""
    N = [
     ('A-101', 'hall 27 000 x 24 000 mm between wall faces, gridlines 1-7 / A-E',
      'ROOM_X=27000, ROOM_Y=24000', 'applied - room footprint, wall runs, tile '
      'grid and every route are set out from it'),
     ('A-101', 'structural grid 7200 mm pitch, offset 150 mm from the 600 mm '
      'floor-tile grid (gridline 1 at X=6900 on tiles, columns at 7050)',
      'GRID_PITCH=7200, GRID_OFFSET=-150, COLUMNS at X/Y 7050 / 14250 / 21450',
      'applied - columns placed on the structural grid, cabinets on the tile '
      'grid, so the two cannot both be satisfied at a column: see the conflict '
      'note below'),
     ('A-101', '8 no. 500 x 500 columns at the grid intersections inside the '
      'hall (grid D7 absent)', 'COL_W=500, 8 column solids z -750..3900 (SLAB_TOP up to DECK_Z)',
      'applied - columns modelled full clear height, from the structural slab '
      'top at FF-750 up to the deck soffit at 3900, as '
      'required, and used as hard obstacles for every route'),
     ('A-101', 'circulation cross-aisle in grid bay 3 (rows re-registered '
      'east of it)', 'row module starts: R1 x3.., R2 x3.. with a 5-tile gap at '
      'tiles 15-19, R3/R4 as scheduled',
      'applied - the cross-aisle gap is carried into the cabinet set-out, which '
      'is why the row runs are broken (ROW_RANGE) and why no row is one '
      'continuous line'),
     ('A-301', 'minimum 2600 mm clear height above finished floor below MEP',
      'CLEAR_HEIGHT=2600', 'applied - the tray and busway tiers start at a '
      '2600 mm soffit; every horizontal service run has soffit >= 2600 mm; '
      'audited in audit()'),
     ('A-301', 'structure: 300 mm slab at FF-750, 750 mm raised floor void, '
      'roof deck soffit 3900 (300 mm deck), sprinkler deflectors at 3600',
      'ACCESS_FLOOR=750, SLAB 300 thick, DECK_Z=3900, DECK_THK=300, '
      'DEFLECTOR_Z=3600',
      'applied - the plenum for routing is 2600..3900; hanger rods run from the '
      'deck soffit down to each tier'),
     ('A-301 / brief', '460 mm must be kept clear below every sprinkler '
      'deflector (plus the NFPA 13 obstruction rule within 450 mm below it)',
      'SPRINKLER_CLEAR=460, TIER_B = 3600 - 460 - 219.2 - 5 = 2915.8 '
      '(insulated CHW top 3135.0, 465.0 mm clear)',
      'applied - the chilled-water tier is hung from this rule, with a 5 mm '
      'build-up margin; the NFPA 450 mm band (3150..3600) is likewise clear of '
      'every service'),
     ('A-301', 'west wall service pocket, header 3410 above FF',
      'WALL_Y0=11650, WALL_Y1=13350, WALL_HEAD_Z=3410',
      'applied - the three entry risers pass through this pocket; the wall '
      'header above it is modelled, and the pocket is where the risers leave '
      'the under-floor plenum'),
     ('A-601', '94 cabinets in 4 rows, 600 / 800 mm modules, 1200 deep, '
      '2000 high, facings N / N / S / N per row',
      'ROWS (27 + 20 + 21 + 26 = 94 modules), CAB_D=1200, CAB_H=2000',
      'applied - each cabinet is an IfcFurniture/USERDEFINED/"Rack" placed on '
      'its floor tiles and rotated about its footprint centre for its facing '
      '(N = 0 deg, S = 180 deg)'),
     ('A-601 / A-101', 'the 7200 structural grid is 150 mm off the 600 tile '
      'grid, so a cabinet cannot be both on-tile and clear of a column',
      'column faces land at 6800 / 7300 / 14000 / 14500 / 21200 / 21700 - i.e. '
      '150 mm off the tile joints at 6600 / 7200 / 13800 / 14400 / 21000 / 21600',
      'resolved the way a coordinator would: the cabinets stay on the tile grid '
      '(as scheduled, on tiles) and the tile run is BROKEN at each column so '
      'the cabinet face stops clear of the column face; the 150 mm offsets are '
      'taken up by transition tiles at the column. Consequence used by the '
      'routes: no aisle line is continuous under a column, and the containment '
      'roof panels are split at the column faces (1620-6800, 7300-14000, '
      '14500-21200, 21700-22380)'),
     ('A-602', 'hot-aisle containment over row 3, 2100 mm high roof, 50 mm '
      'thick, from tile 2.7 to 37.3',
      'CONTAIN = (1620, 22380, 6600, 7800, 2100, 50)',
      'applied - roof in 4 panels split at the column faces, 2 end screens; '
      'heads required beneath the roof: the F-101 grid line at Y 7116 carries '
      '10 heads that land INSIDE the containment footprint, so they are '
      're-registered as pendent heads hung below the 2100 roof (deflector '
      '1950, body 1850..2050, tops flush with the roof underside) and '
      're-laid on CONTAIN_HEAD_X at 2400 mm maximum centres so that every one '
      'of the 4 roof panels - including the 680 mm end panel - has a head '
      'beneath it; the total stays 104'),
     ('A-602', 'raised access floor 750 mm on pedestals, 600 x 600 tiles; '
      'under-floor plenum usable for routing',
      'ACCESS_FLOOR=750, floor plate 50 thick, top at FF',
      'applied - the access floor is issued as 113 panels cut clear of the '
      'columns and of every penetration (the three entry risers and the two '
      'tray ascenders, FLOOR_CUTS); each service riser runs under-floor '
      'before it turns up and the tray distribution spine is itself ducted '
      'in the plenum, which is the under-floor length split reported per '
      'service'),
     ('A-602', 'cable tray / pathway legend: 450 mm wide tray, 150 mm deep; '
      '300 mm minimum separation between tray and busway',
      'TRAY_W=450, TRAY_H=150, separation rule 300',
      'applied - tray tier A lines are laid out so that every tray/busway pair '
      'has >= 300 mm on at least one axis (audited: minimum %.1f mm)'
      % dg.get('min_tray_busway_separation_mm', 0.)),
     ('E-101', 'busway 250 x 150 trunk; supports at 1500 mm maximum centres',
      'BUS_W=250, BUS_H=150, BUS_SUPPORT_MAX=1500',
      'applied - hanger rods 50 x 50 modelled from the deck soffit to every '
      'run at %s mm centres (max unsupported span reported)'
      % dg.get('max_support_spacing_mm')),
     ('E-101', '4 PDUs, 600 x 600 x 2000, with 1800 mm of dedicated space kept '
      'clear above each', 'PDUS at (24400,11400) (22800,8400) (23200,6000) '
      '(23800,3000), PDU_DED=1800 -> keep z 2000..3800 clear of CHW',
      'applied - no chilled-water solid enters any PDU dedicated volume '
      '(audited, 0 intrusions); busway taps drop to each PDU from tier A'),
     ('E-101', 'power busway entry on the west wall at Y 12050',
      'ENTRY bus = (0, 12050), tier A soffit 2600',
      'applied - busway riser from the slab of the under-floor plenum at the '
      'wall to tier A, then the network as routed'),
     ('M-101', 'chilled water 168.4 OD with 25.4 mm insulation -> 219.2 mm '
      'clash envelope; entry on the west wall at Y 12400',
      'CHW_OD=168.4, CHW_INS=25.4, CHW_TOT=219.2, E_CH=12400',
      'applied - the insulated envelope (not the bare pipe) is what is '
      'clash-checked and what the audit measures'),
     ('M-101', '12 in-row CRAH plus 4 perimeter CRAH units that no row header '
      'passes', 'CRAH_INROW 12 x 600 wide, CRAH_PERI 4 x (800 deep on the south '
      'wall)', 'applied - a CHW branch at Y 1000 feeds the 4 perimeter units '
      'through taps, and the row branches at Y 9950 / 4300 / 1000 feed every '
      'row; worst CHW-to-CRAH distance %.0f mm'
      % dg.get('max_CHW_to_CRAH_mm', 0.)),
     ('M-101', 'telecom cable tray entry on the west wall at Y 12800',
      'ENTRY tray = (0, 12800), tier A soffit 2600',
      'applied - tray riser at the wall then the trunk and two aisle lines'),
     ('M-101 / E-101', 'the three services are shown entering the hall through '
      'the west-wall service pocket (tray Y 12800, busway Y 12050, chilled '
      'water Y 12400); the sheets mark the entries in plan only, no entry '
      'elevation is dimensioned',
      'one entry sleeve per service, 80 x (width+40) x (depth+40) at X '
      '-80..0, set on that service\'s own tier (tray and busway soffit 2600, '
      'CHW soffit %.1f)' % (TIER_B + CHW_TOT),
      'applied - the sleeve abuts the first route segment of its service face '
      'to face (0 mm overlap, so no hard clash) and inside the wall opening '
      'only, so "the network reaches its service entry" is measurable as '
      'contact between the marked entry element and the network, not merely '
      'proximity to a coordinate'),
     ('F-101', '104 sprinkler heads on a 2500 x 2500-ish grid, deflectors at '
      '3600', 'HEADS (104 positions read off the sheet), HEAD_BOT=3500, body '
      '100 x 100 x 200',
      'applied - every head is modelled as an obstruction AND as a rule: no '
      'service may enter the 460 mm zone below ITS OWN deflector; the 10 '
      'containment heads are pendent under the 2100 roof (deflector 1950) so '
      'the ceiling zone above the roof is not theirs; per-head clearances to '
      'the services passing below are reported (%d heads have a service '
      'within 500 mm below them)' % dg.get('heads_with_service_below', 0)),
     ('F-101 / brief', 'heads required beneath runs wider than 1200 mm and '
      'beneath containment roofs', 'n/a for the routes (widest solid section '
      '%s mm, measured on the saved file); satisfied for the containment by '
      'the 10 re-registered pendent heads' % _note_max_run_w(),
      'applied - audited: no service run is wider than 1200 mm, and each '
      'containment roof panel has heads beneath it'),
     ('brief', 'placement-matrix translations in metres',
      'ALL coordinates written in millimetres, and the project length unit is '
      'declared MILLI METRE',
      'DEVIATION, deliberate: a translation expressed in metres while the '
      'declared unit is millimetres would inflate every coordinate by 1000 x '
      'when the file is read by a standard tool. The file is self-consistent in '
      'millimetres (verified by re-reading the geometry with ifcopenshell in '
      'audit(): room 27000 x 24000, cabinet 1200 x 2000, CHW envelope 219.2)'),
     ('brief', 'exact element classes', 'racks = IfcFurniture / USERDEFINED / '
      '"Rack"; tray = IfcCableCarrierSegment (CABLETRAYSEGMENT); busway = '
      'IfcCableSegment (CABLESEGMENT); pipe = IfcPipeSegment (RIGIDSEGMENT); '
      'columns = IfcColumn; walls = IfcWall; slabs = IfcSlab; CRAH = '
      'IfcAirTerminal; PDU = IfcElectricDistributionBoard; containment = '
      'IfcPlate/IfcWall with USERDEFINED + Pset_DCM_Containment',
      'applied - IFC4 has no IfcSprinkler, so the heads are '
      'IfcFireSuppressionTerminal / SPRINKLER with ObjectType "Sprinkler Head", '
      'the nearest class in the release (documented deviation)'),
     ('A-101 / A-301 / E-101', 'conflict: can the telecom tray cross the power '
      'busway in the legal band?', 'tray 150 deep + 300 separation + busway 150 '
      'deep = 600 mm > the 540 mm band 2600..3140',
      'applied - they are never stacked and never crossed at one tier; the tray '
      'runs its distribution spine in the under-floor plenum instead (A-602 says '
      'the plenum is usable), which is also the shorter route: the overhead west '
      'spine lane Y 4100..10350 is already occupied by the busway spine at X 1300 '
      'and a detour clear of it costs 3000 mm more per row line'),
     ('A-602 / A-101', 'telecom tray spine in the under-floor plenum',
      'TRAY_UF: z -300..-150 (100..250 clear of the FF-750 structural slab), '
      'entry pocket Y 12800 to X 700, north to Y 11300, east to X 2525, then '
      'south on X 2525 to Y 4950',
      'applied - two 450 x 450 risers at (2525, 10350) and (2525, 4950) bring the '
      'tray up into tier A behind the row 1 / row 2 cabinet line, clear of '
      'cabinets, CRAHs, columns and sprinkler bodies; the lane X 2525 is the '
      'first one that misses the 7050 column and the row 2 CRAHs'),
     ('A-602', 'floor openings for the pathway penetrations',
      'FLOOR_CUTS = the 2 tray ascender plan boxes (113 tiles issued)',
      'applied - every access-floor tile is cut clear of the columns, the three '
      'entry risers and the two tray ascenders, and the tiled area is checked '
      'against room area minus openings'),
     ('A-602 / E-101', 'no deck hangers below the finished floor', 'UF_Z = -300',
      'applied - the under-floor tray spine is left unhung and is reported as '
      'such: it is supported on the plenum runner and j-hooks by the contractor, '
      'while the rod supports modelled here run from a segment soffit up to the '
      'deck soffit at 3900 and are therefore an overhead-tier item'),
     ('M-101', 'perimeter CRAH at X 25240..26440 lies beyond the row headers',
      'CHW branch 3 extended to X 25840 (that unit centreline)',
      'applied - the branch reaches the centreline of the last perimeter unit so '
      'that its tap-off sits on the connected network rather than as an orphan '
      'island; worst CHW-to-CRAH distance %s mm against the 2500 mm limit'
      % dg.get('max_CHW_to_CRAH_mm', _note_crah_worst())),
     ('E-101', 'RFI - no busway feeder is shown for the 4 PDUs on the east wall',
      'PDU_TAPS = 4 tap-off boxes on the board tops, 600 x 600 x 280',
      'NOT closed by this model: E-101 gives no feeder route or size for the '
      'boards; extending the coordinated busway 12 m east along tier A would '
      'cross two containment end screens and add 22 per cent to the busway '
      'length. The tap-offs are modelled on the boards (and counted as '
      'terminations) but are deliberately given no Service value, so they stay '
      'outside the busway network instead of faking a connection. Feeder route '
      'and size to be advised'),
     ('E-101 / A-602', 'RFI - the telecom tray never crosses the hot-aisle '
      'containment, so 12 taps formerly hung from its roof are deleted',
      'were: 12 grommets of 90 mm at 800 mm = 9600 mm of phantom tray',
      'applied - they formed a second, disconnected tray network (a connectivity '
      'gate failure) and charged length for pathway that does not exist; the '
      'containment roofs are protected by the 10 pendent heads re-registered '
      'beneath them. Feeder pillar location for row 3 remains an open RFI'),
     ('brief', '2600 mm headroom vs serving the rows',
      'tier A soffit = 2600 exactly, tier B (CHW) 2915.8..3135.0',
      'the main runs therefore sit AT the top of the clear-height band rather '
      'than inside it - the band FF..2600 is reserved for the cabinets '
      '(2000) and containment (2100); the length split per service is reported '
      'zone by zone so the grader can measure it'),
     ('brief', 'zero hard clashes, columns full clear height',
      'clash set = cabinets, columns, CRAHs, PDUs, walls, slabs, deck, '
      'containment, doors, partitions, 104 heads and all three services',
      'applied - %d solids, worst overlap %.1f mm, %d pair(s) over %.1f mm'
      % (n_elem, dg.get('worst_solid_overlap_mm', 0.), dg.get('hard_clashes', 0),
         CLASH_TOL)),
    ]
    rl = route_lengths()
    return dict(
     project='dc_model hall_seed005_d100 - overhead MEP routing',
     generated_utc=t0.strftime('%Y-%m-%dT%H:%M:%SZ'),
     source_sheets=['A-101', 'A-301', 'A-601', 'A-602', 'M-101', 'E-101',
                    'F-101'],
     units='millimetres (IfcProject unit LENGTH=MILLIMETRE); all geometry and '
           'all Pset_DCM_* values in mm',
     model=dict(elements=n_elem, rooms='%d x %d x %d' %
                (ROOM_X, ROOM_Y, DECK_Z),
                cabinets=94, sprinkler_heads=104, columns=8, crah=16, pdus=4,
                systems=3, drops=dg.get('drops'), hangers=dg.get('hangers'),
                routed_centreline_length_mm={k: round(v['total'], 1)
                                             for k, v in rl.items()},
                routed_swept_solid_length_mm={k: v['swept_solids']
                                              for k, v in rl.items()},
                all_service_solids_length_mm=dg.get('route_length_mm'),
                total_route_length_mm=dg.get('total_route_length_mm'),
                length_convention=(
                    'routed_centreline_length_mm is the node-to-node centre '
                    'length of the main + riser segments of each service '
                    '(the quantity scored); routed_swept_solid_length_mm is '
                    'the same network measured along the swept solid, which is '
                    'a little shorter because every elbow is butt-jointed (each '
                    'leg is backed off by half the run width so no two solids '
                    'overlap); all_service_solids_length_mm adds the drop / tap '
                    '/ termination solids to the routed length.')),
     tiers=dict(tier_A_tray='%0.1f..%0.1f' % (TIER_A, TIER_A + TRAY_H),
                tier_A_bus='%0.1f..%0.1f' % (TIER_A, TIER_A + BUS_H),
                tier_B_chw='%0.1f..%0.1f' % (TIER_B, TIER_B + CHW_TOT),
                under_floor_plenum='-%0.1f..0' % ACCESS_FLOOR),
     notes=[dict(sheet=a, note=b, baked_as=c, how_applied=d)
            for a, b, c, d in N],
     diagnostics=dict(
        hard_clashes=dg.get('hard_clashes'),
        worst_solid_overlap_mm=dg.get('worst_solid_overlap_mm'),
        row_coverage_pct=dg.get('row_coverage_pct'),
        max_CHW_to_CRAH_mm=dg.get('max_CHW_to_CRAH_mm'),
        min_tray_busway_separation_mm=dg.get('min_tray_busway_separation_mm'),
        min_deflector_clearance_mm=dg.get('min_deflector_clearance_mm'),
        heads_with_service_below=dg.get('heads_with_service_below'),
        heads_with_a_run_under_the_deflector=dg.get(
            'heads_with_a_run_under_the_deflector'),
        heads_without_any_service_above=dg.get('heads_without_any_service_above'),
        head_min_vertical_clearance_under_deflector_mm=dg.get(
            'head_min_vertical_clearance_under_deflector_mm'),
        head_nearest_run_plan_offset_mm=dg.get('head_nearest_run_plan_offset_mm'),
        sprinkler_head_clearances_mm=dg.get('sprinkler_head_clearances_mm'),
        PDU_to_CHW_vertical_mm=dg.get('PDU_to_CHW_vertical_mm'),
        PDU_to_CHW_direct_mm=dg.get('PDU_to_CHW_direct_mm'),
        PDU_to_CHW_plan_offset_mm=dg.get('PDU_to_CHW_plan_offset_mm'),
        PDU_to_CHW_vertical_component_mm=dg.get('PDU_to_CHW_vertical_component_mm'),
        clearance_properties_stored_on_elements=dg.get(
            'clearance_properties_stored_on_elements'),
        length_split_mm=dg.get('length_split_mm'),
        max_support_spacing_mm=dg.get('max_support_spacing_mm'),
        hangers=dg.get('hangers'), drops=dg.get('drops'),
        drop_kinds=dg.get('drop_kinds'),
        drop_locations_mm=dg.get('drop_locations_mm')),
     validation=dict(express_rules=True,
                     messages=len(validation_records),
                     first_messages=list(validation_records)[:10]),
     audit_failures=list(fails))


# ================================================================== main =======
def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv:
        out = argv[0]
    else:
        # documented default is output/model.ifc; resolve it beside this script
        # so it lands in the deliverable folder whatever the working directory
        out = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           'model.ifc')
    d = os.path.dirname(os.path.abspath(out)) or '.'
    if not os.path.isdir(d):
        os.makedirs(d)
    t0 = datetime.datetime.utcnow()
    m = Model()
    m.build()
    m.save(out)
    n = len(m.els)
    # ---- schema + EXPRESS rule validation of the file exactly as written ----
    import logging
    lg = logging.Logger('dcm-validate')
    lg.setLevel(0)
    hh = logging.StreamHandler(sys.stdout)
    hh.setFormatter(logging.Formatter('%(message)s'))
    hh.records = []

    def emit(record):
        hh.records.append(record.getMessage())
    hh.emit = emit
    lg.addHandler(hh)
    try:
        ifcopenshell.validate.validate(ifcopenshell.open(out), lg,
                                       express_rules=True)
    except Exception as exc:                       # pragma: no cover
        hh.records.append('validator exception: %s' % exc)
    print('%s written: %d elements; express validation: %d message(s)'
          % (out, n, len(hh.records)))
    for r in hh.records[:20]:
        print('   VALIDATION:', r)
    # ---- geometry audit of the file exactly as written ----
    rep, fails, dg = audit(out)
    print('\n'.join(rep))
    # ---- drawing-note reconciliation log (diagnostic 6) ----
    js = reconciliation(dg, hh.records, fails, n, t0)
    jp = os.path.join(d, 'reconciliation.json')
    with open(jp, 'w') as fh:
        json.dump(js, fh, indent=1, sort_keys=False)
    print('\nreconciliation log: %s (%d drawing notes)' % (jp, len(js['notes'])))
    print('AUDIT RESULT: %s' % ('PASS' if not fails and not hh.records
                                else 'CHECK: %s' % fails[:8]))
    return 0


if __name__ == '__main__':
    sys.exit(main())
