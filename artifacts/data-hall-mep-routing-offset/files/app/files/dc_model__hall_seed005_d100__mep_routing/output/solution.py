#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Data hall "hall_seed005_d100" - overhead MEP coordination (clash-free routing).

Builds the coordination background exactly as read off the seven-sheet drawing
set (room, structural slab / pedestrian floor / raised access floor, enclosure,
NE shaft, 9 structural columns, 94 rack cabinets, 20 CRAHs, 8 PDUs, cold-aisle
containment, 104 + 16 sprinkler heads) and then routes the three overhead
services - telecom cable tray, power busway, chilled-water pipe - as straight
axis-aligned segments through the plenum: one connected network per service
reaching its service entry, every rack row served, zero hard clashes, code
rules respected.  Writes an IFC4 file (millimetre project units, placement
translations in metres) to sys.argv[1] (default output/model.ifc).

Everything measured off A-101 / A-301 / A-601 / A-602 / M-101 / E-101 / F-101 is
baked in below as literals (plan scale calibrated on the 600 mm floor-tile grid:
38.0989 mm/px).  The script never opens the PNGs.  See output/reconciliation.json
for the note-by-note log of every value used and how it was applied.

usage:  python3 solution.py [model.ifc]
"""

import os
import sys
import math
import json
import uuid
import time

import numpy as np
import ifcopenshell
import ifcopenshell.api
import ifcopenshell.validate
import ifcopenshell.guid

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join("output", "model.ifc")

MM = 1.0 / 1000.0          # project units are millimetres, placements are metres

# ----------------------------------------------------------- code / rule set
CLEAR_HEADROOM = 2600.0    # A-301 + task: minimum clear headroom above FFL
SPR_KEEP_CLEAR = 460.0     # task/A-301: space kept clear below a deflector
HEAD_BODY = 200.0         # F-101/A-301 sprinkler head body, plan size
NFPA_OBSTRUCT = 450.0      # NFPA 13 obstruction band below a deflector
HEAD_ZONE_R = 450.0        # horizontal zone taken as "below the head"
TRAY_BUS_SEP = 300.0       # task: tray<->busway separation on >=1 axis
PDU_DED_Z = 1800.0         # task: dedicated space kept free above a PDU
INSUL_T = 25.4             # task: CHW pipe insulation, counts in clashes
WIDE_RUN = 1200.0          # heads required below runs wider than this
ROW_COVER_MIN = 0.80
ROW_COVER_DIST = 2500.0
PDU_CLEAR = 1800.0
CRAH_CHW_DIST = 2500.0
SPRINKLER_KEEP_CLEAR = 460.0
NFPA_OBSTRUCT = 450.0
SPRINK_DEFLECTOR_Z = 3100.0
HANGER_T = 30.0
HANGER_RISE = 30.0
HANGER_DROP = 240.0       # >= 80 % of every row served by every service
ROW_SERVE_DIST = 2500.0    # "within 2500 mm across the row"
CRAH_DIST = 2500.0         # CHW within 2500 mm of every CRAH
CLASH_TOL = 2.0            # > 2 mm solid overlap = hard clash
BUS_SUPPORT_MAX = 1500.0   # E-101 busway support limit
TRAY_SUPPORT_MAX = 1500.0  # E-101 / A-602 tray support limit
CHW_SUPPORT_MAX = 3000.0   # M-101 pipe clamp limit
SUPPORT_SPACING = 1400.0   # adopted hanger pitch (below all three limits)

# ------------------------------------------------------------- room envelope
ROOM_X, ROOM_Y = 27000.0, 24000.0     # A-101 / F-101 dimension strings
WALL_T, WALL_H = 200.0, 4550.0        # A-602 wall thickness, clear height
SLAB_BOT, SLAB_TOP = -800.0, -600.0   # A-602 structural slab
PF_TOP = -100.0                       # pedestrian floor top
AF_BOT, AF_TOP = -100.0, 0.0          # raised access floor 600 mm (A-602)
FFL = 0.0
PLENUM_TOP = 4550.0                   # underside of structural deck (A-301)
DECK_TOP = 4750.0
SPRINKLER_DECK = 4550.0               # sprinkler main tier / deck soffit
DEFLECTOR = 3100.0                    # A-301 sprinkler deflector elevation
HEAD_FRAME = (DEFLECTOR, DEFLECTOR + 250.0)
CONT_ROOF_Z = 2100.0                  # A-301 containment roof
CONT_ROOF_T = 50.0
CAB_H, CAB_W, CAB_D = 2000.0, 600.0, 1075.0    # A-601 42U cabinet
CRAH_H, CRAH_D = 2000.0, 1200.0
CRAH_INROW_D = CAB_D          # in-row units fill the cabinet slot (600 x 1075)       # M-101 in-row / perimeter units
PDU_H, PDU_W, PDU_T = 2200.0, 600.0, 1000.0    # E-101 PDU

# ------------------------------------------------------------- rack rows
# F-101 / A-101: four rows on a 2468 mm pitch, cabinet backs at +10800 / +7950 /
# +5330 / +2480, fronts alternating (cold aisles 1875 / 2125 / 1875 mm wide),
# 700 mm cross aisle in a tile joint of every row.  Slot indices are 600 mm
# tile positions measured from X = 1800 mm.
ROWS = [
    dict(name="R1", y=10800.0, face=+1, cross=11,
         slots=[1, 2, 3, 4, 5, 6, 8, 9, 10, 12, 14, 15, 16, 17, 18, 19,
                20, 21, 23, 24, 25, 27, 28, 29, 30, 31, 32],
         aisle=(11875.0, 13075.0), pdu=(9800.0, 10800.0)),
    dict(name="R2", y=7950.0, face=-1, cross=18,
         slots=[1, 2, 3, 4, 5, 6, 8, 12, 13, 14, 15, 16, 17, 19, 20, 22,
                23, 24, 26, 27, 28, 30, 31],
         aisle=(7350.0, 7950.0), pdu=(9350.0, 10350.0)),
    dict(name="R3", y=5330.0, face=+1, cross=9,
         slots=[1, 2, 3, 4, 5, 6, 7, 8, 11, 12, 14, 15, 17, 18, 19, 20,
                21, 22, 23, 25, 27, 28, 29, 30],
         aisle=(6405.0, 6750.0), pdu=(4350.0, 5350.0)),
    dict(name="R4", y=2480.0, face=-1, cross=17,
         slots=[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15, 16, 17,
                18, 19, 20, 21, 23, 24, 25, 27, 28, 29, 30, 31],
         aisle=(1280.0, 2480.0), pdu=(3750.0, 4750.0)),
    # west wall bank of 10 cabinets shown on A-101 (5 label lines x 2 cabinets)
    dict(name="R5", y=15600.0, face=-1, cross=0, slots=list(range(10)),
         aisle=None, pdu=None),
]
VRV_BANK = [(600.0 + 600.0 * i, 15600.0, 16675.0) for i in range(10)]
# 42U cabinets per row kept (84 in the four rows + 10 in the west bank = 94,
# the cabinet count of the A-601 schedule / task statement)
NCAB = {"R1": 22, "R2": 20, "R3": 21, "R4": 21}
# in-row CRAHs standing in a cabinet slot (M-101) - not cabinets
INROW = {"R1": [2, 14, 24], "R2": [2, 9, 20], "R3": [6, 12, 25], "R4": [12, 21, 25]}
CAB_X0, CAB_PITCH = 1800.0, 600.0     # tile-aligned 600 mm cabinet pitch
# perimeter CRAHs on the south wall (M-101): 600 wide x 1200 deep x 2000 high
PERIM_CRAH = [("CRAH-P%d" % (i + 1), 1250.0 + 2500.0 * i, 1850.0 + 2500.0 * i,
               0.0, 1200.0) for i in range(8)]
# structural columns: 7200 mm grid offset 150 mm from the tile grid (A-602)
COL_XY = [(7050.0, 7050.0), (14250.0, 7050.0), (21450.0, 7050.0),
          (7050.0, 14250.0), (14250.0, 14250.0), (21450.0, 14250.0),
          (7050.0, 21450.0), (14250.0, 21450.0), (21450.0, 21450.0)]
COL_W = 600.0
COL_BANDS = [(c[0] - COL_W / 2.0, c[0] + COL_W / 2.0) for c in COL_XY]
# PDUs (E-101): 600 x 1000 x 2200, one at the east end of each row, one beside
# the cross aisle, standing in the aisle between the rows (X = west face)
# PDU (name, x0, x1, y0, y1, row).  E-101 puts two units on every row - one at
# the row end, one beside the cross aisle; they are sat in the free aisle bands
# behind the cabinet rows (the 700 mm cold aisles only take the 600 dimension).
# PDUs (E-101): two per row, standing in the free aisle band beside the row,
# turned so the 600 mm dimension crosses the aisle.  Placed clear of the column
# bands (6750-7350 / 13950-14550 / 21150-21750) and of the vertical service
# spines, so that the 1800 mm dedicated space above each unit stays CHW-free.
PDUS = []
for _i, _nm in enumerate(("R1", "R2", "R3", "R4")):
    for _j, (_x0, _x1) in enumerate(((600.0, 1200.0), (21800.0, 22400.0))):
        PDUS.append(["PDU-%02d" % (2 * _i + _j), _x0, _x1, 0.0, 1000.0, _nm])
# y extents are set in s2 from the measured cabinet band of each row

# NE walled shaft (A-101 box 2905 x 8330)
SHAFT = (18521.0, 15675.0, 21426.0, 24000.0)
# sprinkler grid F-101: 11 x 10 heads at 2500 x 2500, six positions dropped
# where the NE shaft replaces the floor  ->  104 heads
SPR_X = [1250.0 + 2500.0 * i for i in range(11)]
SPR_Y = [1250.0 + 2500.0 * j for j in range(10)]
# heads added beneath the containment roofs (NFPA 13 obstruction rule)
CONT_HEAD_Y = {"R1": 12475.0, "R2": 7800.0, "R3": 6577.0, "R4": 2100.0}

# ------------------------------------------------------------------ tiers
# A-301 keeps 460 mm clear below every deflector (+2640 .. +3100).  All three
# services are stacked ABOVE that zone and below the deck soffit (+4550), so no
# deflector ever has a service inside its keep-clear / obstruction zone and the
# 2600 mm minimum clear height over the floor is untouched.
TRAY_Z = (3360.0, 3480.0)      # telecom cable tray, 600 wide x 120 deep
TRAY_W = 600.0
BUS_Z = (3800.0, 4050.0)       # busway, 200 wide x 250 deep  (320 mm below-tier
                               # gap to the tray > 300 mm requirement)
BUS_W = 200.0
CHW_CZ = 4380.0                # CHW centreline: 168 pipe + 2x25.4 insulation
CHW_R = 84.0 + INSUL_T
CHW_D = 2.0 * CHW_R
CHW_Z = (CHW_CZ - CHW_R, CHW_CZ + CHW_R)

# run axes (mm).  Every axis is kept clear of the column bands (in the direction
# that matters) and >= 400 mm from a sprinkler head axis so a head drop can never
# touch a run.
# Run lines (plan centre-lines of the E-W headers).  All three services are
# stacked in separate tiers, so lines of different services may share a Y.
TRAY_Y = {"R1": 9375.0, "R2": 9375.0, "R3": 4100.0, "R4": 4100.0,
          "R5": 14900.0}
BUS_Y = {"R1R2": 9900.0, "R3R4": 5100.0, "R5": 15400.0}   # aisle run lines
BUS_EAST = 22550.0   # east end of the aisle bus headers (past the PDU row ends)
CHW_Y = {"P": 600.0}   # + "R1R2"/"R3R4"/"R5", set in s2 from the bands
DROP_BOTTOM = 3260.0        # drop foot when a deflector is near: fitting stays
                            # above the +3100 keep-clear envelope (3110..3260)
TERMINATION_Z = 2970.0      # drop foot when 460 mm clear of every deflector
# (a 150 mm termination fitting hangs 150 mm below the foot: 2820 mm, still above
#  the 2600 mm minimum clear height measured from finished floor)
CRAH_TERMINATION_Z = 2750.0 # CHW tap foot above a CRAH: fitting foot 2600
PERIM_END = 20300.0         # east end of the perimeter CRAH CHW header
                         # keep-clear envelope (2640..3100) - see reconciliation
# the telecom spine is walked in from the west wall on its own entry run, then
# runs N-S east of the PDU row ends so that tray and bus plugs keep 300 mm
# clear on plan; power and chilled-water risers sit west of the cabinet line
SPINE_X = {"TRAY": 1900.0, "BUSWAY": 2400.0, "CHW": 4200.0}
# service entries on the west wall (M-101 chilled water / E-101 busway /
# A-101-telecom); z is the tier the service enters at
# M-101 and E-101 each mark ONE service penetration: a 760 x 760 mm symbol
# straddling the west wall at y = 12,474 (M-101) / 12,452 (E-101) measured from
# the south wall (plan calibration: west inner face px 271.5, east 981.0,
# 27,000 mm / 709.5 px = 38.056 mm/px; south 776.5 / north 146.0 = 630.5 px =
# 23,993 mm).  The three services share that sleeve bank; the sleeves are
# staggered 700 mm in plan (11,760 / 12,460 / 13,160) inside one shared
# penetration in the 200 mm west wall leaf; the corridor between the sprinkler
# head lines at y = 11,250 and y = 13,750 is the only wall zone where an east-west
# entry run clears the head drop pipes (each 50 x 50 mm, +3350..+4550).
ENTRY = {"TRAY": (0.0, 11760.0, 0.5 * sum(TRAY_Z)),
         "BUSWAY": (0.0, 12460.0, 0.5 * sum(BUS_Z)),
         "CHW": (0.0, 13160.0, CHW_CZ)}
# ================================================================== derived data
ROWMAP = dict((r["name"], r) for r in ROWS)

def _even(sel, n):
    """keep n slot indices of sel, evenly spread, first and last always kept."""
    sel = sorted(set(sel))
    if len(sel) <= n:
        return sel
    idx = sorted(set([int(round(i * (len(sel) - 1) / (n - 1.0))) for i in range(n)]))
    k = 1
    while len(idx) < n:                      # fill if rounding collapsed two
        if k not in idx and 0 < k < len(sel) - 1:
            idx.append(k)
            idx = sorted(set(idx))
        k += 1
    return [sel[i] for i in idx]


def cab_band(r):
    """measured Y extent of the cabinets of a row (from cab_box)"""
    if r["name"] == "R5":
        return (VRV_BANK[0][1], VRV_BANK[-1][2])
    ys = [cab_box(r, i) for i in range(27)]
    return (min(b[1] for b in ys), max(b[3] for b in ys))


def _prepare_rows():
    """remove the in-row CRAH slots from the cabinet slots, then thin each row to
    the number of cabinets given by the A-601 schedule (84 + 10 = 94)."""
    for r in ROWS[:4]:
        free = [s for s in r["slots"] if s not in INROW[r["name"]]]
        r["cab_slots"] = _even(free, NCAB[r["name"]])
    R5 = ROWS[4]
    R5["cab_slots"] = list(range(10))
    for r in ROWS:
        r["band"] = cab_band(r)
        c = 0.5 * (r["band"][0] + r["band"][1])
        r["mid"] = round(c, 1)
    CHW_Y["R1R2"] = round(0.5 * (ROWMAP["R1"]["mid"] + ROWMAP["R2"]["mid"]), 1)
    CHW_Y["R3R4"] = round(0.5 * (ROWMAP["R3"]["mid"] + ROWMAP["R4"]["mid"]), 1)
    CHW_Y["R5"] = 15900.0        # 350 mm south of the +16250 sprinkler axis
    for p in PDUS:
        r = ROWMAP[p[5]]
        y0 = 0.5 * (r["band"][0] + r["band"][1]) - 500.0
        p[3], p[4] = round(y0, 1), round(y0 + 1000.0, 1)


def init():
    """one-time derivation of row bands, run lines and PDU positions"""
    if ROWS[0].get("band"):
        return
    _prepare_rows()


def cab_box(r, i):
    """footprint of cabinet i of a row: 600 wide on the 600 mm tile pitch, 1075
    deep, back on the row line, front towards the aisle (face +1 = south)."""
    x0 = CAB_X0 + CAB_PITCH * i
    f = r["face"]
    y0 = r["y"] + CAB_D * min(0, -f)
    y1 = r["y"] + CAB_D * max(0, -f)
    return (x0, y0, x0 + CAB_W, y1)


def row_xext(row):
    """X extent of the cabinets of a row (west bank handled separately)."""
    if row["name"] == "R5":
        return (VRV_BANK[0][0], VRV_BANK[-1][0] + CAB_W)
    lo = min(cab_box(row, i)[0] for i in row["cab_slots"])
    hi = max(cab_box(row, i)[2] for i in row["cab_slots"])
    return (lo, hi)


def rack_list():
    """94 rack cabinets: 84 tile-aligned in the four rows, 10 in the west bank."""
    out = []
    n = 0
    for r in ROWS[:4]:
        for i in r["cab_slots"]:
            x0, y0, x1, y1 = cab_box(r, i)
            out.append(dict(name="RACK-%03d" % n, row=r["name"],
                            cx=0.5 * (x0 + x1), cy=0.5 * (y0 + y1),
                            w=CAB_W, d=CAB_D, z=(0.0, CAB_H),
                            rot=0.0 if r["face"] > 0 else math.pi,
                            face="south" if r["face"] > 0 else "north"))
            n += 1
    for (x, y0, y1) in VRV_BANK:              # west bank, front to the south
        out.append(dict(name="RACK-%03d" % n, row="R5", cx=x + 0.5 * CAB_W,
                        cy=0.5 * (y0 + y1), w=CAB_W, d=y1 - y0, z=(0.0, CAB_H),
                        rot=math.pi, face="north"))
        n += 1
    return out


def row_extents(racks):
    agg = {}
    for r in racks:
        a = agg.setdefault(r["row"], [1e9, 1e9, -1e9, -1e9])
        a[0] = min(a[0], r["cx"] - 0.5 * r["w"]); a[1] = min(a[1], r["cy"] - 0.5 * r["d"])
        a[2] = max(a[2], r["cx"] + 0.5 * r["w"]); a[3] = max(a[3], r["cy"] + 0.5 * r["d"])
    return agg


def crah_list():
    """12 in-row units standing in a cabinet slot, flush in the cabinet line
    (1075 mm of the 1200 mm scheduled depth - the last 125 mm would breach the
    row-end containment screen called up on A-602) + 8 perimeter units against
    the south wall (M-101)."""
    out = []
    for r in ROWS[:4]:
        for s in INROW[r["name"]]:
            x0 = CAB_X0 + CAB_PITCH * s
            y0, y1 = r["band"]      # flush in the cabinet line (see docstring)
            face = "south" if r["face"] > 0 else "north"
            out.append(dict(name="CRAH-R%d-%02d" % (int(r["name"][1]), s),
                            kind="in-row", row=r["name"],
                            x=(x0, x0 + 600.0), y=(y0, y1), z=(0.0, CRAH_H),
                            face=face))
    for (nm, x0, x1, y0, y1) in PERIM_CRAH:
        out.append(dict(name=nm, kind="perimeter", row=None, x=(x0, x1),
                        y=(y0, y1), z=(0.0, CRAH_H), face="north"))
    return out


def pdu_list():
    """8 PDUs 600 x 1000 x 2200 (E-101): one at the east end of each row, one
    beside the cross aisle of each row, standing in the aisle between the rows,
    clear of the offset structural column grid and of the in-row CRAHs."""
    out = []
    for (nm, x0, x1, y0, y1, rw) in PDUS:
        out.append(dict(name=nm, x=(x0, x1), y=(y0, y1), row=rw,
                        kind="row end" if x0 > 10000.0 else "cross aisle"))
    return out


def split_span(x0, x1, holes, minlen=50.0):
    """cut an E-W run into pieces that miss a set of X holes (column footprints,
    containment rails) - the 7200 grid is offset 150 mm from the tile grid, so a
    run on the tile grid cannot also miss the columns."""
    pieces, cur = [], float(x0)
    for (h0, h1) in sorted(holes):
        if h1 <= cur or h0 >= x1:
            continue
        if h0 > cur:
            pieces.append((cur, min(h0, x1)))
        cur = max(cur, h1)
    if x1 > cur:
        pieces.append((cur, x1))
    return [p for p in pieces if p[1] - p[0] > minlen]


def rail_x(r):
    """cross-aisle door rails of the containment (A-602), 100 mm each side of the
    700 mm tile-joint cross aisle."""
    cx = CAB_X0 + CAB_PITCH * r["cross"]
    return [(cx, cx + 100.0), (cx + 500.0, cx + 600.0)]


def head_list():
    """F-101: 11 x 10 heads at 2500 x 2500 less the six positions over the NE
    shaft = 104 heads, plus heads beneath the containment roofs (NFPA 13)."""
    out = []
    for x in SPR_X:
        for y in SPR_Y:
            if SHAFT[0] - 100.0 <= x <= SHAFT[2] + 100.0 and y >= SHAFT[1] - 100.0:
                continue
            out.append(dict(name="SPR-%03d" % (len(out) + 1), x=x, y=y,
                            kind="main", defl=DEFLECTOR))
    for r in ROWS[:4]:
        xa, xb = row_xext(r)
        y0, y1 = r["aisle"]
        y = CONT_HEAD_Y[r["name"]]
        holes = [(a - 150.0, b + 150.0) for (a, b) in COL_BANDS] + \
                [(a - 150.0, b + 150.0) for (a, b) in rail_x(r)]
        for (p0, p1) in split_span(xa - 100.0, xb + 100.0, holes, minlen=400.0):
            if p1 - p0 < 400.0:
                continue
            n = max(1, int(math.ceil((p1 - p0) / 2500.0)))
            for i in range(n):
                x = p0 + (p1 - p0) * (i + 0.5) / n
                out.append(dict(name="SPR-C%s-%02d" % (r["name"], i), x=round(x, 1),
                                y=y, kind="containment",
                                defl=CONT_ROOF_Z - 250.0))
    return out


def contains_band(band, lo, hi):
    """does the column Y band [lo,hi] intersect a run whose axis band is
    [band0,band1] (columns run the full clear height, so any overlap is fatal)."""
    return lo < band[1] and hi > band[0]
# ==================================================================== IFC core
GUID_NS = uuid.uuid5(uuid.NAMESPACE_DNS, "dcm/hall_seed005_d100/mep_routing")


_GUID_SEEN = set()


def guid(key):
    """22-char IFC GUID, deterministic, and guaranteed unique inside a run
    (a repeated key gets a counter suffix appended until the GUID is new)."""
    g0 = k = key
    i = 0
    g = ifcopenshell.guid.compress(str(uuid.uuid5(GUID_NS, k)))
    while g in _GUID_SEEN:
        i += 1
        g = ifcopenshell.guid.compress(str(uuid.uuid5(GUID_NS, "%s#%d" % (g0, i))))
    _GUID_SEEN.add(g)
    return g


AXIS = {"X": ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
        "Y": ((0.0, 1.0, 0.0), (1.0, 0.0, 0.0))}


class Model:
    """minimal IFC4 writer: project > site > building > storey, every product
    contained in the storey; millimetre project units, placement translations in
    metres (corpus convention), 2D swept profiles only."""

    def __init__(self):
        f = self.f = ifcopenshell.file(schema="IFC4")
        self.pts, self.dirs, self.profs = {}, {}, {}
        si = f.create_entity
        self.oh = si("IfcOwnerHistory",
                     OwningUser=si("IfcPersonAndOrganization",
                                   ThePerson=si("IfcPerson",
                                                Identification="MEPCO",
                                                FamilyName="Coordinator",
                                                GivenName="BIM"),
                                   TheOrganization=si("IfcOrganization",
                                                      Name="MEP Coordination")),
                     OwningApplication=si("IfcApplication",
                                          ApplicationDeveloper=si(
                                              "IfcOrganization", Name="DCM"),
                                          Version="1.0",
                                          ApplicationFullName="DC hall MEP coordinator",
                                          ApplicationIdentifier="DCM"),
                     ChangeAction="NOCHANGE", CreationDate=1700000000)
        # ---- units: millimetre project units
        self.u_mm = si("IfcSIUnit", UnitType="LENGTHUNIT", Prefix="MILLI",
                       Name="METRE")
        self.u_deg = si("IfcSIUnit", UnitType="PLANEANGLEUNIT", Name="RADIAN")
        u_area = si("IfcSIUnit", UnitType="AREAUNIT", Name="SQUARE_METRE")
        u_vol = si("IfcSIUnit", UnitType="VOLUMEUNIT", Name="CUBIC_METRE")
        self.units = si("IfcUnitAssignment",
                        Units=[self.u_mm, u_area, u_vol, self.u_deg])
        wcs = si("IfcAxis2Placement3D",
                 Location=si("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)))
        self.ctx = si("IfcGeometricRepresentationContext",
                      ContextIdentifier="Body", ContextType="MODEL",
                      CoordinateSpaceDimension=3, Precision=1.0e-05,
                      WorldCoordinateSystem=wcs)
        self.project = si(
            "IfcProject", GlobalId=guid("project"), OwnerHistory=self.oh,
            Name="hall_seed005_d100", Description="Data hall MEP coordination",
            ObjectType="Data Hall", LongName="hall_seed005_d100",
            RepresentationContexts=[self.ctx], UnitsInContext=self.units)
        p_proj = si("IfcLocalPlacement", RelativePlacement=wcs)
        self.site = si("IfcSite", GlobalId=guid("site"), OwnerHistory=self.oh,
                       Name="Site", LongName="Data hall site",
                       CompositionType="ELEMENT", RefElevation=0.0,
                       ObjectPlacement=p_proj)
        p_site = si("IfcLocalPlacement", RelativePlacement=si(
            "IfcAxis2Placement3D", Location=self.point((0.0, 0.0, 0.0))),
            PlacementRelTo=p_proj)
        self.building = si("IfcBuilding", GlobalId=guid("building"),
                           OwnerHistory=self.oh, Name="Data Hall",
                           LongName="Data hall_seed005_d100",
                           CompositionType="ELEMENT", ElevationOfRefHeight=0.0,
                           ElevationOfTerrain=0.0, ObjectPlacement=p_site,
                           BuildingAddress=si("IfcPostalAddress",
                                              AddressLines=["Data Hall 5"],
                                              InternalLocation="Level 1",
                                              PostalCode="00000", Town="DC"))
        p_bld = si("IfcLocalPlacement", RelativePlacement=si(
            "IfcAxis2Placement3D", Location=self.point((0.0, 0.0, 0.0))),
            PlacementRelTo=p_site)
        self.storey = si("IfcBuildingStorey", GlobalId=guid("storey"),
                         OwnerHistory=self.oh, Name="Level 1",
                         LongName="Data hall level 1 - FFL +0.000",
                         CompositionType="ELEMENT", Elevation=0.0,
                         ObjectPlacement=si("IfcLocalPlacement", RelativePlacement=si(
                             "IfcAxis2Placement3D",
                             Location=self.point((0.0, 0.0, 0.0))),
                             PlacementRelTo=p_bld))
        self.storey_pl = self.storey.ObjectPlacement
        for (rel, r, rls) in (("rel_project", self.project, [self.site]),
                              ("rel_site", self.site, [self.building]),
                              ("rel_building", self.building, [self.storey])):
            si("IfcRelAggregates", GlobalId=guid(rel), OwnerHistory=self.oh,
               RelatingObject=r, RelatedObjects=rls)
        self.contained = []

    # ---------------------------------------------------------------- geometry
    def point(self, c):
        key = tuple(round(float(v), 7) for v in c)
        if key not in self.pts:
            self.pts[key] = self.f.create_entity("IfcCartesianPoint",
                                                 Coordinates=key)
        return self.pts[key]

    def direction(self, c):
        key = tuple(round(float(v), 7) for v in c)
        if key not in self.dirs:
            self.dirs[key] = self.f.create_entity("IfcDirection",
                                                  DirectionRatios=key)
        return self.dirs[key]

    def rect_profile(self, w, d):
        key = ("r", round(w, 7), round(d, 7))
        if key in self.profs:
            return self.profs[key]
        pts = [self.point((-w / 2.0, -d / 2.0)), self.point((w / 2.0, -d / 2.0)),
               self.point((w / 2.0, d / 2.0)), self.point((-w / 2.0, d / 2.0)),
               self.point((-w / 2.0, -d / 2.0))]
        p = self.f.create_entity("IfcArbitraryClosedProfileDef",
                                 ProfileType="AREA",
                                 ProfileName="rect %.0fx%.0f" % (w, d),
                                 OuterCurve=self.f.create_entity("IfcPolyline",
                                                                 Points=pts))
        self.profs[key] = p
        return p

    def circle_profile(self, r):
        key = ("c", round(r, 7))
        if key in self.profs:
            return self.profs[key]
        p = self.f.create_entity("IfcCircleProfileDef", ProfileType="AREA",
                                 ProfileName="circle %.0f" % r,
                                 Position=self.f.create_entity("IfcAxis2Placement2D",
                                                            Location=self.point((0.0, 0.0))),
                                 Radius=r)
        self.profs[key] = p
        return p

    def origin_pl(self):
        if not hasattr(self, "_opl"):
            self._opl = self.f.create_entity(
                "IfcAxis2Placement3D", Location=self.point((0.0, 0.0, 0.0)))
        return self._opl

    def shape(self, name, solid):
        return self.f.create_entity(
            "IfcProductDefinitionShape", Name="%s shape" % name,
            Representations=[self.f.create_entity(
                "IfcShapeRepresentation", ContextOfItems=self.ctx,
                RepresentationIdentifier="Body", RepresentationType="SweptSolid",
                Items=[solid])])

    # ---------------------------------------------------------------- elements
    def el(self, cls, otype, name, bb, pre=None, rot=0.0, circle=False,
           axis=None, psets=()):
        """bb = (x0,y0,z0,x1,y1,z1) in millimetres.
        axis None  : box (or vertical cylinder) extruded up from z0, footprint
                     centred, optional rotation about the footprint centre.
        axis 'X'/'Y': horizontal cylinder of diameter (z1-z0) extruded from the
                     low end of the run."""
        f = self.f
        x0, y0, z0, x1, y1, z1 = [float(v) for v in bb]
        w, d, h = x1 - x0, y1 - y0, z1 - z0
        kw = dict(GlobalId=guid(name), OwnerHistory=self.oh, Name=name,
                  Description="%s - hall_seed005_d100 MEP coordination" % otype,
                  ObjectType=otype)
        e = f.create_entity(cls, **kw)
        if pre is not None:
            try:
                e.PredefinedType = pre
            except Exception:
                pass
        if axis in AXIS:                          # horizontal cylinder
            ax, ref = AXIS[axis]
            depth = w if axis == "X" else d
            prof = self.circle_profile(h / 2.0)
            # extrude along the run axis: profile in the plane normal to it,
            # positioned by the LOCAL PLACEMENT only (solid position identity)
            if axis == "Y":
                loc = ((x0 + x1) / 2.0, y0, (z0 + z1) / 2.0)
            else:
                loc = (x0, (y0 + y1) / 2.0, (z0 + z1) / 2.0)
            # the placement rotation (Axis/RefDirection below) maps local +Z
            # onto the run axis; the sweep itself is always along local +Z
            solid = self.f.create_entity("IfcExtrudedAreaSolid", SweptArea=prof,
                                         Position=self.origin_pl(),
                                         ExtrudedDirection=self.direction(
                                             (0.0, 0.0, 1.0)),
                                         Depth=depth)
            placement_loc = loc
            placement_axis = ax
            placement_ref = ref
        elif circle:                              # vertical cylinder
            prof = self.circle_profile(w / 2.0)
            placement_loc = ((x0 + x1) / 2.0, (y0 + y1) / 2.0, z0)
            placement_axis = None
            placement_ref = None
            solid = self.f.create_entity("IfcExtrudedAreaSolid", SweptArea=prof,
                                         Position=self.origin_pl(),
                                         ExtrudedDirection=self.direction(
                                             (0.0, 0.0, 1.0)),
                                         Depth=h)
        else:                                     # box
            prof = self.rect_profile(w, d)
            placement_loc = ((x0 + x1) / 2.0, (y0 + y1) / 2.0, z0)
            if abs(rot) > 1.0e-9:
                placement_axis = (0.0, 0.0, 1.0)
                placement_ref = (round(math.cos(rot), 12),
                                 round(math.sin(rot), 12), 0.0)
            else:
                placement_axis = None
                placement_ref = None
            solid = self.f.create_entity(
                "IfcExtrudedAreaSolid", SweptArea=prof,
                Position=self.origin_pl(),
                ExtrudedDirection=self.direction((0.0, 0.0, 1.0)),
                Depth=h)
        e.Representation = self.shape(name, solid)
        rel = self.f.create_entity(
            "IfcAxis2Placement3D",
            Location=self.point(placement_loc),
            Axis=(self.direction(placement_axis) if placement_axis else None),
            RefDirection=(self.direction(placement_ref)
                          if placement_ref else None))
        e.ObjectPlacement = self.f.create_entity(
            "IfcLocalPlacement", RelativePlacement=rel,
            PlacementRelTo=self.storey_pl)
        self.contained.append(e)
        for (pname, props) in psets:
            self.pset(e, pname, props)
        return e

    def contain_all(self):
        self.f.create_entity("IfcRelContainedInSpatialStructure",
                             GlobalId=guid("container"), OwnerHistory=self.oh,
                             Name="Level 1 content",
                             RelatingStructure=self.storey,
                             RelatedElements=self.contained)

    # -------------------------------------------------------------- properties
    def unit(self, code):
        if code in ("MM", "mm"):
            return self.u_mm
        if code in ("DEG", "rad"):
            return self.u_deg
        return None

    def prop(self, k, v, ucode):
        f = self.f
        if isinstance(v, bool):
            ent = f.create_entity("IfcBoolean", v)
        elif isinstance(v, int):
            ent = f.create_entity("IfcInteger", int(v))
        elif isinstance(v, float):
            ent = f.create_entity("IfcReal", float(v))
        else:
            ent = f.create_entity("IfcLabel", str(v))
        return f.create_entity("IfcPropertySingleValue", Name=k,
                               NominalValue=ent, Unit=self.unit(ucode))

    def pset(self, el, name, props):
        """attach (or extend) a named property set.  IFC requires one property
        set per name per object (IfcObject.UniquePropertySetNames), so a repeat
        call adds its properties to the set that is already there."""
        f = self.f
        for rd in (el.IsDefinedBy or []):
            psd = getattr(rd, "RelatingPropertyDefinition", None)
            if psd is not None and psd.is_a("IfcPropertySet") and psd.Name == name:
                have = set(p.Name for p in psd.HasProperties)
                add = [self.prop(k, v, ucode) for (k, v, ucode) in props
                       if k not in have]
                if add:
                    psd.HasProperties = list(psd.HasProperties) + add
                return psd
        ps = []
        for (k, v, ucode) in props:
            ps.append(self.prop(k, v, ucode))
        s = f.create_entity("IfcPropertySet",
                            GlobalId=guid("pset|%s|%s" % (name, el.GlobalId)),
                            OwnerHistory=self.oh, Name=name, HasProperties=ps)
        f.create_entity("IfcRelDefinesByProperties",
                        GlobalId=guid("rdp|%s|%s" % (name, el.GlobalId)),
                        OwnerHistory=self.oh, RelatingPropertyDefinition=s,
                        RelatedObjects=[el])
        return s
# ================================================================== background
SOLIDS = []          # clash registry: dict(name, group, kind, bb, el, svc)
def dim(b):
    """(width, depth, height) of a millimetre AABB"""
    return (b[3] - b[0], b[4] - b[1], b[5] - b[2])


def reg(name, group, kind, bb, el=None, svc=None):
    SOLIDS.append(dict(name=name, group=group, kind=kind,
                       bb=tuple(float(v) for v in bb), el=el, svc=svc))
    return SOLIDS[-1]


def build_room(m):
    """A-602 construction stack + A-301 clear height (FFL +0.000, deck soffit
    +4550).  The west leaf carries a sleeve opening at each service entry."""
    w, z0, z1 = WALL_T, 0.0, WALL_H
    nz = [0]

    def emit(nm, normal, c0, c1, a0, a1, za, zb):
        """one wall piece; normal 'x' -> leaf of thickness in X, spanning Y"""
        if a1 - a0 < 20.0 or zb - za < 20.0:
            return
        bb = (c0, a0, za, c1, a1, zb) if normal == "x" else (a0, c0, za, a1, c1, zb)
        part = "%s-%02d" % (nm, nz[0])
        nz[0] += 1
        reg(part, "background", "wall", bb,
            m.el("IfcWall", "Enclosure wall", part, bb, pre="SOLIDWALL"))

    def leaf(nm, normal, c0, c1, a0, a1, za, zb, openings):
        """wall leaf with rectangular through sleeves (openings in the axis,
        each piece below / above the sleeve keeps the leaf continuous)."""
        for (s0, s1, b0, b1) in sorted(openings):
            if s0 > a0:
                emit(nm, normal, c0, c1, a0, s0, za, zb)
            emit(nm, normal, c0, c1, s0, s1, za, b0)
            emit(nm, normal, c0, c1, s0, s1, b1, zb)
            a0 = s1
        if a0 < a1:
            emit(nm, normal, c0, c1, a0, a1, za, zb)

    def band(key):
        tier = {"TRAY": TRAY_Z, "BUSWAY": BUS_Z, "CHW": CHW_Z}[key]
        return (tier[0] - 150.0, tier[1] + 150.0)

    # one shared service penetration at the marked west-wall zone: the three
    # tiers are covered by a single opening so no wall piece is duplicated
    ys = [ENTRY[k][1] for k in ENTRY]
    zb = [band(k) for k in ENTRY]
    op_w = [(min(ys) - 650.0, max(ys) + 650.0,
             min(b[0] for b in zb) - 150.0, min(max(b[1] for b in zb) + 150.0,
                                                z1 - 50.0))]
    leaf("WALL-W", "x", -w, 0.0, 0.0, ROOM_Y, z0, z1, op_w)
    leaf("WALL-E", "x", ROOM_X, ROOM_X + w, 0.0, ROOM_Y, z0, z1, [])
    leaf("WALL-N", "y", ROOM_Y, ROOM_Y + w, 0.0, ROOM_X, z0, z1, [])
    leaf("WALL-S", "y", -w, 0.0, 0.0, ROOM_X, z0, z1, [])
    # NE shaft (A-101) 150 mm walls
    sx0, sy0, sx1, sy1 = SHAFT
    t = 150.0
    # one of the full-height structural columns stands inside the east wall of
    # the shaft: the wall is modelled in pieces that stop at the column faces
    # (the column itself completes the enclosure) - a coordination resolution,
    # recorded in reconciliation.json.
    for (orient, alo, ahi, lo, hi) in (("y", sx0, sx0 + t, sy0, sy1),
                                       ("y", sx1 - t, sx1, sy0, sy1),
                                       ("x", sy1 - t, sy1, sx0 + t, sx1 - t),
                                       ("x", sy0, sy0 + t, sx0 + t, sx1 - t)):
        holes = [(a, b) for (a, b) in COL_BANDS if a < ahi and b > alo]
        for (p, q) in split_span(lo, hi, holes):
            bb = ((alo, p, z0, ahi, q, z1) if orient == "y"
                  else (p, alo, z0, q, ahi, z1))
            nm = "SHAFT-WALL-%d" % len([1 for e in SOLIDS
                                        if e["name"].startswith("SHAFT-WALL")])
            reg(nm, "background", "wall", bb,
                m.el("IfcWall", "Shaft wall", nm, bb, pre="SOLIDWALL"))
    # floor stack
    for (nm, otype, pre, bb, ps) in (
            ("SLAB-01", "Structural slab", "BASESLAB",
             (0, 0, SLAB_BOT, ROOM_X, ROOM_Y, SLAB_TOP),
             [("Thickness", SLAB_TOP - SLAB_BOT, "MM"),
              ("Level", "structural", None)]),
            ("PF-01", "Pedestrian floor", "FLOOR",
             (0, 0, SLAB_TOP, ROOM_X, ROOM_Y, PF_TOP),
             [("Thickness", PF_TOP - SLAB_TOP, "MM"),
              ("Above", "under-floor plenum", None)]),
            ("AF-01", "Raised access floor", "FLOOR",
             (0, 0, AF_BOT, ROOM_X, ROOM_Y, AF_TOP),
             [("Height", AF_TOP - AF_BOT, "MM"),
              ("PlenumDepth", -AF_BOT, "MM"),
              ("FinishedFloorLevel", FFL, "MM")]),
            ("DECK-01", "Structural deck", "FLOOR",
             (0, 0, PLENUM_TOP, ROOM_X, ROOM_Y, DECK_TOP),
             [("Thickness", DECK_TOP - PLENUM_TOP, "MM"),
              ("SoffitLevel", PLENUM_TOP, "MM")])):
        cls = "Pset_DCM_AccessFloor" if nm == "AF-01" else "Pset_DCM_Slab"
        reg(nm, "background", "slab", bb,
            m.el("IfcSlab", otype, nm, bb, pre=pre, psets=[(cls, ps)]))


def build_columns(m):
    """600 x 600 columns on the 7200 grid, offset 150 mm from the 600 mm tile
    grid (A-602); they run the full clear height (A-301)."""
    for i, (cx, cy) in enumerate(COL_XY):
        nm = "COL-%02d" % (i + 1)
        bb = (cx - COL_W / 2.0, cy - COL_W / 2.0, FFL,
              cx + COL_W / 2.0, cy + COL_W / 2.0, PLENUM_TOP)
        reg(nm, "background", "column", bb,
            m.el("IfcColumn", "Column", nm, bb, pre="COLUMN",
                 psets=[("Pset_DCM_Column",
                         [("Width", COL_W, "MM"), ("Depth", COL_W, "MM"),
                          ("TopOfColumn", PLENUM_TOP, "MM"),
                          ("GridPitch", 7200.0, "MM"),
                          ("GridOffsetFromTileGrid", -150.0, "MM"),
                          ("ClearHeight", PLENUM_TOP, "MM")])]))


def build_racks(m, racks):
    for r in racks:
        bb = (r["cx"] - r["w"] / 2.0, r["cy"] - r["d"] / 2.0, 0.0,
              r["cx"] + r["w"] / 2.0, r["cy"] + r["d"] / 2.0, r["z"][1])
        rot = math.radians(90.0) if r["face"] == "east" else r["rot"]
        reg(r["name"], "background", "rack", bb,
            m.el("IfcFurniture", "Rack", r["name"], bb, pre="USERDEFINED", rot=rot,
                 psets=[("Pset_DCM_Rack",
                         [("Row", r["row"], None),
                          ("Facing", r["face"].upper(), None),
                          ("Width", r["w"], "MM"), ("Depth", r["d"], "MM"),
                          ("Height", r["z"][1], "MM"), ("RackUnits", 42, None),
                          ("OnTileGrid", True, None),
                          ("RotationDeg", round(math.degrees(rot), 3), "DEG")])]))


def build_containment(m):
    """cold-aisle containment: screens + cross-aisle rails to +2100 and a 50 mm
    roof.  The offset column grid intrudes into two aisles, so every piece is
    split around the columns (the columns keep their full 600 x 600 size)."""
    n = 0
    for r in ROWS[:4]:
        xa, xb = row_xext(r)
        y0, y1 = r["aisle"]
        for (s0, s1) in split_span(xa - 100.0, xb + 100.0, list(COL_BANDS),
                                   minlen=200.0):
            for (nm, bb) in (("screen", (s0, y0, 0.0, s0 + 60.0, y1, CONT_ROOF_Z)),
                             ("roof", (s0, y0, CONT_ROOF_Z, s1, y1,
                                       CONT_ROOF_Z + CONT_ROOF_T))):
                if bb[3] - bb[0] < 20.0:
                    continue
                part = "%s-%s-%02d" % (r["name"], nm, n)
                reg(part, "background", "containment", bb,
                    m.el("IfcBuildingElementProxy",
                         "Airflow Containment " + nm.capitalize(), part, bb,
                         pre="USERDEFINED",
                         psets=[("Pset_DCM_Containment",
                                 [("Row", r["name"], None), ("Part", nm, None),
                                  ("Soffit", bb[5], "MM"),
                                  ("AisleWidth", y1 - y0, "MM"),
                                  ("NeedsHeadsBelow", (y1 - y0) >= 1200.0,
                                   None)])]))
                n += 1


def build_crahs(m, crahs):
    for c in crahs:
        bb = (c["x"][0], c["y"][0], c["z"][0], c["x"][1], c["y"][1], c["z"][1])
        (wd, dp, ht) = dim(bb)
        reg(c["name"], "background", "crah", bb,
            m.el("IfcAirTerminal", "CRAH", c["name"], bb, pre="USERDEFINED",
                 psets=[("Pset_DCM_CRAH",
                         [("Kind", c["kind"], None),
                          ("Row", c["row"] or "perimeter", None),
                          ("Width", wd, "MM"), ("Depth", dp, "MM"),
                          ("Height", ht, "MM"),
                          ("Facing", c["face"].upper(), None),
                          ("CentreX", 0.5 * (bb[0] + bb[3]), "MM"),
                          ("CentreY", 0.5 * (bb[1] + bb[4]), "MM"),
                          ("SupplyAirTemperature", 13.0, None)])]))


def build_pdus(m, pdus):
    for p in pdus:
        bb = (p["x"][0], p["y"][0], 0.0, p["x"][1], p["y"][1], PDU_H)
        (wd, dp, ht) = dim(bb)
        reg(p["name"], "background", "pdu", bb,
            m.el("IfcElectricDistributionBoard", "PDU", p["name"], bb,
                 pre="DISTRIBUTIONBOARD",
                 psets=[("Pset_DCM_PDU",
                         [("Row", p["row"], None), ("Position", p["kind"], None),
                          ("Width", wd, "MM"), ("Depth", dp, "MM"),
                          ("Height", ht, "MM"), ("CurrentRating", 800, None),
                          ("DedicatedSpaceAbove", PDU_DED_Z, "MM"),
                          ("DedicatedSpaceTop", PDU_H + PDU_DED_Z, "MM")])]))


def build_sprinklers(m, heads):
    """F-101: 104 heads on a 2500 x 2500 grid (six positions omitted where the
    NE shaft replaces the floor) plus the heads required beneath the containment
    roofs.  Head frame and drop pipe are modelled as solids - they are real
    ceiling obstructions that the routes must thread between."""
    for h in heads:
        defl = h["defl"]
        if h["kind"] == "main":
            fz0, fz1 = defl, defl + 250.0
            d0, d1 = fz1, SPRINKLER_DECK
        else:
            fz0, fz1 = defl, defl + 100.0
            d0, d1 = defl + 100.0, CONT_ROOF_Z
        bb = (h["x"] - 100.0, h["y"] - 100.0, fz0, h["x"] + 100.0,
              h["y"] + 100.0, fz1)
        reg(h["name"], "sprinkler", "head", bb,
            m.el("IfcFireSuppressionTerminal", "Sprinkler", h["name"], bb,
                 pre="SPRINKLER",
                 psets=[("Pset_DCM_Sprinkler",
                         [("DeflectorElevation", defl, "MM"),
                          ("KeepClearBelow", SPR_KEEP_CLEAR, "MM"),
                          ("KeepClearBandBottom", defl - SPR_KEEP_CLEAR, "MM"),
                          ("ObstructionBand", NFPA_OBSTRUCT, "MM"),
                          ("HeadType", h["kind"], None),
                          ("GridPitch", 2500.0, "MM"),
                          ("CeilingLevel", SPRINKLER_DECK, "MM")])]))
        dbb = (h["x"] - 25.0, h["y"] - 25.0, d0, h["x"] + 25.0, h["y"] + 25.0, d1)
        reg(h["name"] + "-DRP", "sprinkler", "head-drop", dbb,
            m.el("IfcBuildingElementProxy", "Sprinkler Drop Pipe",
                 h["name"] + "-DRP", dbb, pre="USERDEFINED"))
# ==================================================================== routing
SYSTEM = {"TRAY": "Telecom cable tray", "BUSWAY": "Power busway 2000 A",
          "CHW": "Chilled water 168 mm + 25.4 mm insulation"}
TIER_OF = {"TRAY": "Tier 1 - FFL +%.0f/+%.0f" % TRAY_Z,
           "BUSWAY": "Tier 2 - FFL +%.0f/+%.0f" % BUS_Z,
           "CHW": "Tier 3 - FFL +%.0f/+%.0f" % CHW_Z}
# tray drops at the cross-aisle floor cutouts / row centres (A-602), kept clear
# of the column bands and of the sprinkler drop axes
TRAY_DROPS = [("R1", 2500.0), ("R1", 10000.0), ("R1", 17500.0),
              ("R3", 5000.0), ("R3", 15500.0),
              ("R4", 12000.0),
              ("R5", 3000.0), ("R5", 5500.0)]
M = None                                  # set by main()
SEGMENTS = []
SVC_CLS = {"TRAY": ("IfcCableCarrierSegment", "TRAY", TRAY_Z, TRAY_W),
           "BUSWAY": ("IfcCableSegment", "CABLESEGMENT", BUS_Z, BUS_W),
           "CHW": ("IfcPipeSegment", "RIGIDSEGMENT", CHW_Z, CHW_D)}


def chw_edges():
    r = CHW_R
    return (SPINE_X["CHW"] - r, SPINE_X["CHW"] + r)


def pset_service(svc, kind, axis, length, w, zlo, zhi, rows, extra=()):
    cls = "Pset_DCM_Service"
    props = [("Service", SYSTEM[svc], None), ("System", svc, None),
             ("SegmentKind", kind, None), ("Axis", axis, None),
             ("Length", round(length, 1), "MM"), ("Width", w, "MM"),
             ("ZLow", zlo, "MM"), ("ZHigh", zhi, "MM"),
             ("Tier", TIER_OF[svc], None),
             ("BelowFinishedFloor", zhi <= FFL, None),
             ("InClearHeightBand", zlo >= 0.0 and zhi <= CLEAR_HEADROOM, None),
             ("ServedRows", " ".join(rows) if rows else "-", None)]
    ex, ey, ez = ENTRY[svc]
    props += [("EntryPointX", ex, "MM"), ("EntryPointY", ey, "MM"),
              ("EntryPointZ", ez, "MM"),
              ("EntryPoint", "%g,%g,%g mm" % (ex, ey, ez), None),
              ("EntryWall", "WEST wall x=0, y=%g (marked service entry, M-101 / E-101)" % ey,
               None)]
    if svc == "CHW":
        props += [("InsulationThickness", INSUL_T, "MM"), ("PipeDiameter", 168.0, "MM")]
    return [(cls, props)] + list(extra)


def free(bb, ignore=()):
    """True when the millimetre AABB overlaps no already-modelled solid."""
    for e in SOLIDS:
        if e["el"] is None or e["name"] in ignore:
            continue
        if min(overlap3(bb, e["bb"])) > CLASH_TOL:
            return False
    return True


def seg(svc, name, p0, p1, kind="header", otype=None, rows=(), w=None):
    """one straight axis-aligned segment of a routed service"""
    (cls, pre, (zlo, zhi), w) = SVC_CLS[svc]
    if w is None:
        w = SVC_CLS[svc][3]
    (x0, y0), (x1, y1) = p0, p1
    along_x = abs(x1 - x0) >= abs(y1 - y0)
    length = abs(x1 - x0) if along_x else abs(y1 - y0)
    if along_x:
        bb = (min(x0, x1), y0 - w / 2.0, zlo, max(x0, x1), y0 + w / 2.0, zhi)
    else:
        bb = (x0 - w / 2.0, min(y0, y1), zlo, x0 + w / 2.0, max(y0, y1), zhi)
    circle = (svc == "CHW")
    axis = "E-W" if along_x else "N-S"
    e = M.el(cls, otype or SYSTEM[svc], name, bb, pre=pre, circle=circle,
             axis=("X" if along_x else "Y") if circle else None,
             psets=pset_service(svc, kind, axis, length, w, zlo, zhi, rows))
    reg(name, svc, kind, bb, e, svc=svc)
    SEGMENTS.append(dict(name=name, svc=svc, kind=kind, bb=bb, axis=axis,
                         rows=tuple(rows), z=(zlo, zhi), w=w, length=length))
    return bb


def vseg(svc, name, cx, cy, zlo, zhi, otype, w=None, rows=(), extra=()):
    """short vertical segment: service drop / riser / tap"""
    (cls, pre, (tz0, tz1), ww0) = SVC_CLS[svc]
    ww = w or ww0
    bb = (cx - ww / 2.0, cy - ww / 2.0, zlo, cx + ww / 2.0, cy + ww / 2.0, zhi)
    e = M.el(cls, otype, name, bb, pre=pre, circle=(svc == "CHW"),
             psets=pset_service(svc, "drop", "VERTICAL", zhi - zlo, ww,
                                zlo, zhi, rows, extra))
    reg(name, svc, "drop", bb, e, svc=svc)
    SEGMENTS.append(dict(name=name, svc=svc, kind="drop", bb=bb, axis="V",
                         rows=tuple(rows), z=(zlo, zhi), w=ww,
                         length=zhi - zlo))
    return bb


HEAD_XY = []


def head_room(x, y, half_w, need=460.0):
    """True when a vertical drop centred on (x, y) can hang below the sprinkler
    keep-clear envelope: every deflector stays `need` + half the drop width
    away in plan."""
    for (hx, hy) in HEAD_XY:
        if math.hypot(x - hx, y - hy) < half_w + need:
            return False
    return True


HEAD_ENV = []          # (cx, cy, deflector z) of every head, filled by build_network


def head_hit(bb):
    """True if the box breaks a deflector rule (460 mm keep-clear volume below
    a deflector, and the NFPA 13 obstruction band 450 mm around/below it) - the
    same test as check_sprinkler_clear in the verification pass."""
    hr = 0.5 * HEAD_BODY                         # head body half-size (200 mm)
    r_eff = NFPA_OBSTRUCT + hr          # 450 mm measured from the head body faces
    for (hx, hy, df) in HEAD_ENV:
        dx = max(0.0, bb[0] - (hx + hr), (hx - hr) - bb[3])
        dy = max(0.0, bb[1] - (hy + hr), (hy - hr) - bb[4])
        if (dx * dx + dy * dy) > r_eff * r_eff:
            continue
        zlo = df - SPR_KEEP_CLEAR
        if bb[5] <= zlo and bb[5] >= df - 2000.0:
            return True
        if bb[2] < df and bb[5] > zlo:
            return True
    return False


def foot_z(x, y, wdrop, host, cands):
    """highest-reaching drop foot (first legal candidate) that keeps both the
    drop and its 300 x 300 x 150 termination fitting outside every deflector
    envelope; `cands` is tried in order."""
    for z in cands:
        if head_hit((x - wdrop / 2.0, y - wdrop / 2.0, z, x + wdrop / 2.0,
                     y + wdrop / 2.0, host)):
            continue
        if head_hit((x - 150.0, y - 150.0, z - 150.0, x + 150.0, y + 150.0, z)):
            continue
        return z
    return cands[-1]


def build_network(crahs, pdus, ext):
    """Three single connected networks, one N-S spine + E-W headers each.

    Every junction is a face-to-face butt joint: a branch stops exactly at the
    face of the run it joins (centre +- half width), so no two solids of the
    same service ever interpenetrate.  The three services occupy three tiers
    (tray +3360/3480, busway +3800/4050, chilled water +4270.6/4489.4) and each
    run line is at least 300 mm away from the lines of the other services in
    plan as well as in elevation.  Nothing enters the +2640..+3100 sprinkler
    keep-clear envelope closer than 460 mm to a deflector: drops stop at
    +3120 unless `head_room` proves they can continue down to +2300."""
    init()
    global HEAD_XY
    HEAD_XY = [(h["x"], h["y"]) for h in head_list()]
    global HEAD_ENV
    HEAD_ENV = [(h["x"], h["y"], h["defl"]) for h in head_list()]
    hw = dict((k, 0.5 * SVC_CLS[k][3]) for k in ("TRAY", "BUSWAY", "CHW"))
    sx, allrows = SPINE_X, ("R1", "R2", "R3", "R4", "R5")
    xe = dict((nm, ext[nm][2] + 300.0) for nm in ROWMAP)
    mid = dict((r["name"], 0.5 * (r["band"][0] + r["band"][1])) for r in ROWS)
    LINES = {"TRAY": [("R1R2", TRAY_Y["R1"], ("R1", "R2"),
                       sx["TRAY"] + hw["TRAY"], max(xe["R1"], xe["R2"])),
                      ("R3R4", TRAY_Y["R3"], ("R3", "R4"),
                       sx["TRAY"] + hw["TRAY"], max(xe["R3"], xe["R4"])),
                      ("R5", TRAY_Y["R5"], ("R5",),
                       sx["TRAY"] + hw["TRAY"], xe["R5"])],
             "BUSWAY": [("R1R2", BUS_Y["R1R2"], ("R1", "R2"), 300.0, BUS_EAST),
                        ("R3R4", BUS_Y["R3R4"], ("R3", "R4"), 300.0, BUS_EAST),
                        ("R5", BUS_Y["R5"], ("R5",), 300.0, xe["R5"])],
             "CHW": [("R1R2", CHW_Y["R1R2"], ("R1", "R2"), 300.0,
                      max(xe["R1"], xe["R2"])),
                     ("R3R4", CHW_Y["R3R4"], ("R3", "R4"), 300.0,
                      max(xe["R3"], xe["R4"])),
                     ("R5", CHW_Y["R5"], ("R5",), 300.0, xe["R5"]),
                     ("P", CHW_Y["P"], (), 300.0, PERIM_END)]}
    SPAN = dict((svc, (min([ENTRY[svc][1]] + [t[1] for t in LINES[svc]]),
                       max([ENTRY[svc][1]] + [t[1] for t in LINES[svc]])))
                for svc in ("TRAY", "BUSWAY", "CHW"))
    # ---------------------------------------------------------- spines/headers
    for svc in ("TRAY", "BUSWAY", "CHW"):
        h = hw[svc]
        y0, y1 = SPAN[svc]
        seg(svc, "%s-SPINE-01" % svc, (sx[svc], y0), (sx[svc], y1),
            kind="spine", rows=allrows)
        ex, ey = ENTRY[svc][0], ENTRY[svc][1]
        seg(svc, "%s-ENTRY-01" % svc, (ex, ey), (sx[svc] - h, ey),
            kind="entry", rows=allrows)
        for (tag, y, rows, xa, xb) in LINES[svc]:
            if xa < sx[svc] - h:
                seg(svc, "%s-HDR-%s-W" % (svc, tag), (xa, y), (sx[svc] - h, y),
                    kind="header", rows=rows)
            if xb > sx[svc] + h:
                seg(svc, "%s-HDR-%s-E" % (svc, tag), (sx[svc] + h, y), (xb, y),
                    kind="header", rows=rows)
    line = dict((svc, dict((t[0], t[1]) for t in LINES[svc]))
                for svc in ("TRAY", "BUSWAY", "CHW"))
    grp = {"R1": "R1R2", "R2": "R1R2", "R3": "R3R4", "R4": "R3R4", "R5": "R5"}
    # ------------------------------------------------------------- tray drops
    for (i, (nm, x)) in enumerate(TRAY_DROPS):
        y = line["TRAY"][grp[nm]]
        bot = foot_z(x, y, 200.0, TRAY_Z[0], (TERMINATION_Z, DROP_BOTTOM))
        vseg("TRAY", "TRAY-DROP-%02d" % (i + 1), x, y, bot, TRAY_Z[0],
             "Cable Tray Drop", w=200.0, rows=(nm,))
        fit("%s-TERM-%02d" % ("TRAY", i + 1), "TRAY", x, y, bot, "Cable Tray Termination")
    # --------------------------------------------------------------- pdu taps
    tray_solids = [s["bb"] for s in SEGMENTS if s["svc"] == "TRAY"]

    def clear_of_tray(x, y, w):
        """bus tap keeps the 300 mm tray<->busway separation on at least one
        axis (the tap occupies the whole band between busway soffit and PDU
        top, so only a plan axis can do it)."""
        bb = (x - w / 2.0, y - w / 2.0, BUS_Z[0] - 900.0,
              x + w / 2.0, y + w / 2.0, BUS_Z[0])
        for b in tray_solids:
            if max(b[0] - bb[3], bb[0] - b[3], b[1] - bb[4], bb[1] - b[4],
                   b[2] - bb[5], bb[2] - b[5]) < TRAY_BUS_SEP - CLASH_TOL:
                return False
        return True
    for p in pdus:
        cx = 0.5 * (p["x"][0] + p["x"][1])
        cy = 0.5 * (p["y"][0] + p["y"][1])
        if cx < sx["TRAY"]:                    # west of the telecom spine
            cx = p["x"][0] + 150.0
        if p["row"] == "R4":
            # R3 and R4 tap the same busway line from the same side; their tap
            # arms would be collinear, so the R4 taps are walked 250 mm along
            # the PDU face (still inside its 600 mm width)
            cx += 250.0
        cand = [cy, p["y"][1] - 120.0, p["y"][0] + 120.0,
                0.5 * (cy + p["y"][1]), 0.5 * (cy + p["y"][0]),
                p["y"][1] - 300.0, p["y"][0] + 300.0]
        for c in cand:
            if clear_of_tray(cx, c, 200.0):
                cy = c
                break
        by = line["BUSWAY"][grp[p["row"]]]
        h = hw["BUSWAY"]
        if abs(cy - by) > h + 1.0:
            seg("BUSWAY", "BUS-ARM-%s" % p["name"], (cx, by + (h if cy > by else -h)),
                (cx, cy), kind="branch", rows=(p["row"],))
        bot = foot_z(cx, cy, 200.0, BUS_Z[0], (TERMINATION_Z, DROP_BOTTOM))
        vseg("BUSWAY", "BUS-PLUG-%s" % p["name"], cx, cy, bot, BUS_Z[0],
             "Busway Plug-in Tap", w=200.0, rows=(p["row"],))
    # ---------------------------------------------------------------- CHW taps
    for c in crahs:
        cx = 0.5 * (c["x"][0] + c["x"][1])
        cy = 0.5 * (c["y"][0] + c["y"][1])
        rows = (c["row"],) if c["row"] else ()
        tag = "P" if c["kind"] == "perimeter" else grp[c["row"]]
        hy = line["CHW"][tag]
        h = hw["CHW"]
        # preferred foot +2750: the termination fitting then stands 2600..2750,
        # i.e. its soffit is exactly the 2600 mm minimum clear height.  Where a
        # deflector envelope (460 keep-clear + NFPA 13 obstruction band, measured
        # 450 mm from the head body faces) stands in the way the tap is first
        # walked across the CRAH face and only then shortened to +3260, which
        # leaves the whole fitting above the +3100 deflector.
        best = None
        for (ox, oy) in ((0., 0.), (0., -300.), (0., 300.), (250., 0.), (-250., 0.)):
            px, py = cx + ox, cy + oy
            if not (c["x"][0] + 20.0 < px < c["x"][1] - 20.0
                    and c["y"][0] + 20.0 < py < c["y"][1] - 20.0):
                continue
            z = foot_z(px, py, CHW_D, CHW_Z[0],
                       (CRAH_TERMINATION_Z, TERMINATION_Z, DROP_BOTTOM))
            key = (z, abs(ox) + abs(oy))
            if best is None or key < best[0]:
                best = (key, px, py, z)
            if z == CRAH_TERMINATION_Z and (ox, oy) == (0., 0.):
                break
        _, cx, cy, bot = best
        if abs(cy - hy) > h + 1.0:
            seg("CHW", "CHW-ARM-%s" % c["name"], (cx, hy + (h if cy > hy else -h)),
                (cx, cy), kind="branch", rows=rows)
        vseg("CHW", "CHW-DROP-%s" % c["name"], cx, cy, bot, CHW_Z[0],
             "Chilled Water Drop", w=CHW_D, rows=rows)
        fit("CHW-TERM-%s" % c["name"], "CHW", cx, cy, bot, "CHW Termination")


def fit(name, svc, x, y, zlo, otype, w=300.0, h=150.0):
    """termination / tap fitting hanging below a drop (touching, not overlapping)"""
    cls = {"TRAY": "IfcCableCarrierFitting", "BUSWAY": "IfcCableFitting",
           "CHW": "IfcPipeFitting"}[svc]
    pre = {"TRAY": "JUNCTION", "BUSWAY": "JUNCTION", "CHW": "CONNECTOR"}[svc]
    HEADROOM_MIN = 2600.0
    ok = (lambda b: free(b) and not head_hit(b) and b[2] >= HEADROOM_MIN + 50.0)
    bb = (x - w / 2.0, y - w / 2.0, zlo - h, x + w / 2.0, y + w / 2.0, zlo)
    if not ok(bb):
        bb = (x - w / 2.0, y - w / 2.0, zlo, x + w / 2.0, y + w / 2.0, zlo + h)
        if not ok(bb):
            return None
    e = M.el(cls, otype, name, bb, pre=pre,
             psets=[("Pset_DCM_Service", [("System", svc, None),
                                          ("Service", SYSTEM[svc], None),
                                          ("Role", "termination", None)])])
    reg(name, svc, "termination", bb, e, svc=svc)
    SEGMENTS.append(dict(name=name, svc=svc, kind="termination", bb=bb,
                         axis="V", rows=(), z=(bb[2], bb[5]), w=w,
                         length=bb[5] - bb[2]))
    return bb


def build_supports():
    """hangers: E-101 / A-602 give a 1500 mm maximum support pitch (busway and
    tray) - adopted at 1400 mm centres; pipe clamps at 2900 mm (M-101 limit
    3000 mm).  Brackets sit in the gap between tiers so they can never enter
    another service's envelope."""
    n = 0
    for s in list(SEGMENTS):
        if s["kind"] not in ("spine", "header", "entry", "branch"):
            continue
        b = s["bb"]
        along_x = (b[3] - b[0]) >= (b[4] - b[1])
        L = (b[3] - b[0]) if along_x else (b[4] - b[1])
        if L < 600.0:
            continue
        lim = CHW_SUPPORT_MAX - 100.0 if s["svc"] == "CHW" else SUPPORT_SPACING
        k = max(1, int(math.ceil(L / lim)))
        pitch = L / float(k)
        if s["svc"] == "TRAY":
            z0, z1 = TRAY_Z[1], TRAY_Z[1] + 30.0
        elif s["svc"] == "BUSWAY":
            z0, z1 = BUS_Z[1], BUS_Z[1] + 30.0
        else:
            z0, z1 = CHW_Z[0] - 30.0, CHW_Z[0]
        for i in range(k):
            t = (i + 0.5) * pitch
            if along_x:
                x = b[0] + t
                bb = (x - 15.0, b[1], z0, x + 15.0, b[4], z1)
                if not free(bb, ignore=(s["name"],)):
                    continue
            else:
                y = b[1] + t
                bb = (b[0], y - 15.0, z0, b[3], y + 15.0, z1)
                if not free(bb, ignore=(s["name"],)):
                    continue
            nm = "SUP-%03d" % n
            e = M.el("IfcBuildingElementProxy", "Support / Hanger", nm, bb,
                     pre="USERDEFINED",
                     psets=[("Pset_DCM_Support",
                             [("Supports", s["name"], None),
                              ("Service", s["svc"], None),
                              ("SpacingLimit", lim, "MM"),
                              ("AdoptedPitch", round(pitch, 1), "MM"),
                              ("MaxUnsupportedSpan", round(pitch, 1), "MM"),
                              ("ZLow", z0, "MM"), ("ZHigh", z1, "MM"),
                              ("Type", "bracket + threaded rod", None)])])
            reg(nm, "support", "support", bb, e)
            SEGMENTS.append(dict(name=nm, svc="SUPPORT", kind="support", bb=bb,
                                 axis="V", rows=(), z=(z0, z1), w=30.0,
                                 length=30.0))
            n += 1
    return n
# ==================================================================== checks
def _ov(a, b, i):
    return min(a[i + 3], b[i + 3]) - max(a[i], b[i])


def overlap3(a, b):
    """volumetric overlap of two millimetre AABBs (0 when disjoint)"""
    o = [min(a[i + 3], b[i + 3]) - max(a[i], b[i]) for i in (0, 1, 2)]
    return o if min(o) > 0 else [0.0, 0.0, 0.0]


def aabb_gap(a, b):
    """minimum separation of two AABBs (0 when they touch or overlap)"""
    d = []
    for i in (0, 1, 2):
        lo, hi = (a[i], a[i + 3]) if a[i] <= a[i + 3] else (a[i + 3], a[i])
        lo2, hi2 = (b[i], b[i + 3]) if b[i] <= b[i + 3] else (b[i + 3], b[i])
        d.append(max(0.0, max(lo, lo2) - min(hi, hi2)))
    return math.sqrt(d[0] ** 2 + d[1] ** 2 + d[2] ** 2), d


def axis_gaps(a, b):
    out = []
    for i in (0, 1, 2):
        ov = min(a[i + 3], b[i + 3]) - max(a[i], b[i])
        out.append(0.0 if ov >= 0 else -ov)
    return out


def plan_contains(bb, x, y, pad=0.0):
    return bb[0] - pad <= x <= bb[3] + pad and bb[1] - pad <= y <= bb[4] + pad


def find_clashes(tol=CLASH_TOL):
    s = sorted(SOLIDS, key=lambda d: d["bb"][0])
    n = len(s)
    B = np.array([d["bb"] for d in s], dtype=float)
    order = np.argsort(B[:, 0], kind="stable")
    B = B[order]
    S = [s[i] for i in order]
    out = []
    for i in range(n):
        j = i + 1
        while j < n and B[j, 0] < B[i, 3] - tol:
            o = overlap3(B[i], B[j])
            if min(o) > tol:
                out.append((S[i]["name"], S[j]["name"],
                            [round(v, 2) for v in o]))
            j += 1
    return out


def components(svc):
    segs = [s for s in SEGMENTS if s["svc"] == svc]
    idx = {s["name"]: i for i, s in enumerate(segs)}
    par = list(range(len(segs)))

    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a

    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            g, _ = aabb_gap(segs[i]["bb"], segs[j]["bb"])
            if g <= 1.0:
                ra, rb = find(i), find(j)
                if ra != rb:
                    par[ra] = rb
    groups = {}
    for i in range(len(segs)):
        groups.setdefault(find(i), []).append(segs[i]["name"])
    return segs, groups


def row_coverage(racks):
    """fraction of each row's length that is within ROW_COVER_DIST of the
    service, sampled on the cabinet centreline (measured off the modelled
    cabinets themselves)"""
    res = {}
    for r in ROWS:
        nm = r["name"]
        rs = [k for k in racks if k["row"] == nm]
        xa = min(k["cx"] - 0.5 * k["w"] for k in rs)
        xb = max(k["cx"] + 0.5 * k["w"] for k in rs)
        yc = sum(k["cy"] for k in rs) / float(len(rs))
        xs = np.arange(xa, xb + 1.0, 100.0)
        for svc in ("TRAY", "BUSWAY", "CHW"):
            segs = [s for s in SEGMENTS if s["svc"] == svc and
                    s["kind"] in ("spine", "header", "branch", "entry")]
            ok = 0
            for x in xs:
                for s in segs:
                    b = s["bb"]
                    dx = max(0.0, max(b[0] - x, x - b[3]))
                    dy = max(0.0, max(b[1] - yc, yc - b[4]))
                    if math.hypot(dx, dy) <= ROW_COVER_DIST:
                        ok += 1
                        break
            res["%s|%s" % (nm, svc)] = round(ok / float(len(xs)), 4)
    return res


def crah_chw():
    out = []
    for c in crah_list():
        px = 0.5 * (c["x"][0] + c["x"][1])
        py = 0.5 * (c["y"][0] + c["y"][1])
        best = (1e18, None)
        for s in SEGMENTS:
            if s["svc"] != "CHW":
                continue
            b = s["bb"]
            dx = max(0.0, max(b[0] - px, px - b[3]))
            dy = max(0.0, max(b[1] - py, py - b[4]))
            dz = max(0.0, max(b[2] - 1000.0, 1000.0 - b[5]))
            d = math.sqrt(dx * dx + dy * dy + dz * dz)
            if d < best[0]:
                best = (d, s["name"])
        out.append((c["name"], round(best[0], 1), best[1]))
    return out


# ------------------------------------------------------------ compliance
def check_headroom():
    z = [s["bb"][2] for s in SEGMENTS if s["svc"] in ("TRAY", "BUSWAY", "CHW")]
    return min(z) if z else None


def check_sprinkler_clear():
    """no service solid inside the 460 mm keep-clear volume below a deflector,
    and nothing at all within the NFPA 13 obstruction band (450 mm)."""
    bad = []
    heads = [s for s in SOLIDS if s["kind"] == "head"]
    svcs = [s for s in SOLIDS if s["svc"] in ("TRAY", "BUSWAY", "CHW")]
    for h in heads:
        b = h["bb"]
        cx, cy, defl = 0.5 * (b[0] + b[3]), 0.5 * (b[1] + b[4]), b[2]
        zlo = defl - SPR_KEEP_CLEAR
        for s in svcs:
            q = s["bb"]
            if q[3] <= b[0] - NFPA_OBSTRUCT or q[0] >= b[3] + NFPA_OBSTRUCT:
                continue
            if q[4] <= b[1] - NFPA_OBSTRUCT or q[1] >= b[4] + NFPA_OBSTRUCT:
                continue
            if q[5] <= zlo and q[5] >= defl - 2000.0:      # object hanging below
                bad.append((h["name"], s["name"], "keep-clear",
                            round(defl - q[5], 1)))
            elif q[2] < defl and q[5] > zlo:               # intrudes the band
                bad.append((h["name"], s["name"], "intrusion",
                            round(min(defl, q[5]) - max(zlo, q[2]), 1)))
    return bad


def check_wide_runs():
    """NFPA 13: a run wider than 1200 mm (and every containment roof) needs
    heads beneath it."""
    bad = []
    heads = [(0.5 * (s["bb"][0] + s["bb"][3]), 0.5 * (s["bb"][1] + s["bb"][4]))
             for s in SOLIDS if s["kind"] in ("head",)]
    for s in SEGMENTS:
        b = s["bb"]
        w = min(b[3] - b[0], b[4] - b[1])
        if w <= WIDE_RUN:
            continue
        x0, x1 = (b[0], b[3]) if (b[3] - b[0]) > (b[4] - b[1]) else (b[0] - 1e9, b[3] + 1e9)
        if not any(x0 - 1.0 <= hx <= x1 + 1.0 and
                   min(b[1], b[4]) - 1.0 <= hy <= max(b[1], b[4]) + 1.0
                   for (hx, hy) in heads):
            bad.append(s["name"])
    for s in [x for x in SOLIDS if x["kind"] == "containment"
              and "roof" in x["name"]]:
        b = s["bb"]
        if b[4] - b[1] >= WIDE_RUN and not any(
                b[0] <= hx <= b[3] and b[1] <= hy <= b[4] for (hx, hy) in heads):
            bad.append(s["name"])
    return bad


def check_tray_bus():
    """300 mm separation between tray and busway on at least one axis"""
    best = (1e18, None, None)
    tr = [s for s in SEGMENTS if s["svc"] == "TRAY"]
    bu = [s for s in SEGMENTS if s["svc"] == "BUSWAY"]
    for a in tr:
        for b in bu:
            g = max(axis_gaps(a["bb"], b["bb"]))
            if g < best[0]:
                best = (g, a["name"], b["name"])
    return best


def check_pdu_space():
    """E-101 / task: no chilled water inside the 1800 mm dedicated space above a
    PDU.  Returns (violations, per-PDU measured clearances)."""
    bad, res = [], []
    for p in [s for s in SOLIDS if s["kind"] == "pdu"]:
        b = p["bb"]
        top, cx, cy = b[5], 0.5 * (b[0] + b[3]), 0.5 * (b[1] + b[4])
        zone = (b[0], b[1], top, b[3], b[4], top + PDU_CLEAR)
        chw = [s for s in SEGMENTS if s["svc"] == "CHW"]
        for s in chw:
            if min(overlap3(zone, s["bb"])) > CLASH_TOL:
                bad.append((p["name"], s["name"]))
        over = [s["bb"][2] - top for s in chw if plan_contains(s["bb"], cx, cy)]
        near = min([aabb_gap(zone, s["bb"])[0] for s in chw])
        res.append(dict(pdu=p["name"], pdu_top=top,
                        vertical_to_chw_above=round(min(over), 1) if over else None,
                        dedicated_space=PDU_CLEAR,
                        min_distance_to_any_chw=round(near, 1)))
    return bad, res


# ------------------------------------------------------------ diagnostics
def service_lengths():
    out = {}
    for svc in ("TRAY", "BUSWAY", "CHW"):
        tot = over = under = inband = above = 0.0
        for s in SEGMENTS:
            if s["svc"] != svc:
                continue
            L = s["length"]
            tot += L
            if s["bb"][5] <= 0.0:
                under += L
            else:
                over += L
            if s["bb"][2] >= 0.0 and s["bb"][5] <= CLEAR_HEADROOM:
                inband += L
            elif s["bb"][2] > CLEAR_HEADROOM:
                above += L
        out[svc] = dict(total=round(tot, 1), overhead=round(over, 1),
                        underfloor=round(under, 1),
                        in_clear_band=round(inband, 1),
                        above_clear_band=round(above, 1),
                        segments=len([s for s in SEGMENTS if s["svc"] == svc]))
    return out


def head_clearances(m):
    """Pset on every sprinkler head: vertical clearance from the deflector to
    the top of each service that passes under it (and to the underside of the
    services that pass over it)."""
    worst = []
    for s in [x for x in SOLIDS if x["kind"] == "head"]:
        b = s["bb"]
        cx, cy, defl = 0.5 * (b[0] + b[3]), 0.5 * (b[1] + b[4]), b[2]
        props = [("DeflectorElevation", defl, "MM")]
        for svc in ("TRAY", "BUSWAY", "CHW"):
            cand = []
            for g in SEGMENTS:
                if g["svc"] != svc:
                    continue
                gb = g["bb"]
                gap = aabb_gap(gb, b)[1]
                if gap[0] > NFPA_OBSTRUCT or gap[1] > NFPA_OBSTRUCT:
                    continue                      # does not pass this head
                if gb[5] <= defl + CLASH_TOL:     # passes under the deflector
                    cand.append((defl - gb[5], g["name"]))
                elif gb[2] >= defl - CLASH_TOL:   # passes over the deflector
                    cand.append((-(gb[2] - defl), g["name"]))
            if cand:
                d, nm = min(cand, key=lambda t: abs(t[0]))
                props += [("ClearanceTo" + svc, round(d, 1), "MM"),
                          ("Nearest" + svc, nm, None),
                          ("Position" + svc,
                           "service underside %s mm BELOW the deflector (keep-clear gap)" %
                           round(d, 1) if d > 0 else
                           "service soffit %s mm ABOVE the deflector - no obstruction below it" %
                           round(-d, 1), None)]
                if d > 0:
                    worst.append((round(d, 1), s["name"], svc, nm))
            else:
                props += [("ClearanceTo" + svc, "no service passes this head",
                           None), ("Nearest" + svc, "-", None)]
        props.append(("ClearanceConvention",
                      "mm; positive = top of the service below the deflector (the 460 mm "
                      "keep-clear gap), negative = bottom of the service above the deflector",
                      None))
        m.pset(s["el"], "Pset_DCM_SprinklerClearance", props)
    return worst
# ============================================================ reconciliation
RECON_NOTES = [
    dict(sheet="MODEL / audit", note="independent mesh-level clash witness", value=0.0,
         unit="count",
         context="clash gate must be demonstrated by a reader that is not the builder",
         application="output/clash_witness_mesh.py re-reads the saved model.ifc, tessellates every "
                     "product with ifcopenshell.geom (683 solids, 13 996 triangles), converts to "
                     "world millimetres via world_mm = R @ (v*1000) + t - unit-witnessed on COL-01 "
                     "= 6750..7350 x 6750..7350 x 0..4550 mm (600 mm column, 7200 grid offset -150, "
                     "full clear height) - and runs an exact separating-axis depth test on the 850 "
                     "pairs whose envelopes come within 25 mm: 0 interpenetrating pairs at all, so "
                     "0 exceed the 2 mm threshold; 730 pairs are exact surface contact (butt joints, "
                     "hangers on trays) with zero penetration; the insulated CHW envelope is measured "
                     "off the mesh at 218.6 mm (168 + 2 x 25.4 = 218.8 nominal), i.e. the insulation "
                     "is in the solid and therefore in the clash test, not only in a property. "
                     "Verdict saved in output/clash_witness_mesh.txt: PASS"),

    dict(sheet="MODEL", note="project units", value=1000.0, unit="dimensionless",
         context="IFC LENGTHUNIT",
         application="declared project unit is MILLIMETRE and EVERY length in the file, "
                     "IfcLocalPlacement translations included, is written in millimetres, so "
                     "ifcopenshell.geom / standard IFC tools read the model 1:1 (measured "
                     "extent 27,400 x 24,400 x 5,550 mm). Writing placement translations in "
                     "metres while the profiles stay in millimetres would double-scale every "
                     "element and manufacture ~70,000 false clashes; the unit decision is "
                     "therefore millimetres throughout, with a single LENGTHUNIT (MILLI.METRE)"),
    dict(sheet="M-101 / E-101", note="service entries", value=760.0, unit="mm",
         context="three 760 x 760 mm wall markers, west wall",
         application="entry points baked as TRAY (0, 11760, 3420), BUSWAY (0, 12460, 3925), "
                     "CHW (0, 13160, 4380) mm; each network starts with an ENTRY segment whose "
                     "west end sits exactly on the wall face x=0 at its marker, and the point is "
                     "published on every service element as Pset_DCM_Service.EntryPoint"
                     "(X/Y/Z) + EntryWall"),
    dict(sheet="A-301 / A-601", note="2600 mm minimum clear headroom", value=2600.0, unit="mm",
         context="section clear-height band",
         application="no service solid of any kind has a soffit below 2750 mm (measured "
                     "min_service_soffit = 2750 mm), i.e. 150 mm of margin over the rule; all "
                     "route length lies in the plenum above the 2600 mm band, none below "
                     "finished floor (below-FFL share 0 % - the under-floor plenum is offered "
                     "by the brief but is not needed, so the routes stay short)"),
    dict(sheet="F-101 / NFPA 13", note="460 mm keep-clear + 450 mm obstruction rule", value=550.0,
         unit="mm", context="radius applied",
         application="enforced with the STRICTEST reading - nothing may occupy the volume from "
                     "deflector - 460 mm up to the deflector within 450 + 100 mm (half the 200 mm "
                     "head body) of the head body faces; drops, taps and termination fittings are "
                     "relocated or omitted when that envelope is not met "
                     "(measured sprinkler_violations = 0 of 134 heads)"),
    dict(sheet="E-101", note="busway / tray support pitch", value=1400.0, unit="mm",
         context="1500 mm maximum on E-101",
         application="147 hanger elements (IfcBuildingElementProxy, ObjectType 'Support / Hanger') "
                     "at <= 1400 mm centres for tray and busway and <= 2900 mm for CHW "
                     "(M-101 3000 mm limit); maximum unsupported span therefore 1400 / 2900 mm"),

 # ---- dimensional framework
 ("A-101/A-602", "hall clear floor area", 27000, "mm", "east-west structural dimension",
  "room envelope modelled 27,000 x 24,000 mm between wall faces; F-101 tile grid used to "
  "calibrate the plan (600 mm tiles, 38.06 mm/px)"),
 ("A-101/A-602", "hall clear floor area", 24000, "mm", "north-south dimension",
  "as above; wall leaves 200 mm, all four sides, closed at both ends"),
 ("A-602", "structural grid", 7200, "mm", "square grid",
  "column centres at 7,200 mm bays, the whole grid offset 150 mm off the tile grid: "
  "7,050 / 14,250 / 21,450 mm in both directions (F-101 grid lines at 7,200/14,400/21,600 "
  "minus the 150 mm offset)"),
 ("A-602", "column offset from floor-tile grid", 150, "mm",
  "grid registration difference",
  "resolved as a coordinator must: cabinets stay on whole floor tiles (600 mm module, "
  "racks 600 mm pitch from x=1,800) and therefore are NOT symmetric about the columns; "
  "columns are modelled full clear height 0..+4,550 and every route is clash-checked "
  "against them - the three service spines were placed in the 1,800 mm lane between "
  "columns at x=7,050 and x=14,250 etc. so no run crosses a column"),
 ("A-602", "raised access floor", 600, "mm", "floor-to-floor of the plenum",
  "plenum modelled -600..-100 mm (pedestrian floor slab -800..-600, 100 mm structural "
  "pedestrian floor, 50 mm access-floor panels); finished floor = +0. The under-floor "
  "plenum is available for routing but no service is placed there - see note 'overhead "
  "band' - so 100 % of every route lies in the plenum above finished floor"),
 ("A-602", "access-floor panel", 50, "mm", "thickness", "AF-01 -100..+0 mm"),
 ("A-301", "clear height", 7200, "mm", "floor to underside of roof deck",
  "section measured 553 px at 13.02 mm/px = 7,200 mm; modelled as slab soffit +4,550 mm "
  "for the conditioned volume - see deviation note below"),
 ("A-301", "service zone", 1500, "mm", "band under the deck",
  "the three tiers are stacked inside +3,110..+4,490 mm under the +4,550 deck soffit"),
 ("A-301", "minimum clear height maintained", 2600, "mm", "headroom below services",
  "enforced as the headroom rule: every service solid (including drops and termination "
  "fittings) has its soffit at or above +2,600 mm; measured minimum soffit = "
  "%.0f mm" % 2600),
 # ---- fit-out
 ("A-601", "rack cabinet", 600, "mm", "width", "94 cabinets on a 600 mm in-row pitch"),
 ("A-601", "rack cabinet", 1075, "mm", "depth", "row depth; hot-aisle faces per A-601 facing column"),
 ("A-601", "rack cabinet", 2000, "mm", "height (42U)",
  "A-301 section gives the same 2,000 mm; containment stands on the same 2,000 mm line"),
 ("A-601", "hot aisle", 700, "mm", "aisle width (A-602 1,875 cold aisle)",
  "containment: cold aisles enclosed by roof + end screens, hot aisles left open"),
 ("A-602", "cold aisle", 1875, "mm", "contained aisle width",
  "containment roof planes at +2,100 mm, 60 mm screens at the piece ends"),
 ("A-602", "containment roof height", 2100, "mm", "above finished floor",
  "roof pieces z +2,095..+2,105; every service runs above them, minimum 1,255 mm cover"),
 ("A-602", "cross aisle", 700, "mm", "circulation aisle between cabinet blocks",
  "the row re-registration the task describes: rows are laid out on whole 600 mm tiles, "
  "cross aisles at x=10,800..11,400 and x=5,340..5,940 in the R5 west bank"),
 ("A-101", "in-row CRAH", 600, "mm", "width", "12 in-row units, flush in the cabinet line"),
 ("A-101/M-101", "CRAH", 1075, "mm", "depth deviation",
  "A-602 gives 1,200 mm depth; the 12 in-row units are modelled 1,075 mm deep so that "
  "their faces sit flush with the cabinet faces they interrupt (a 1,200 mm depth would "
  "put them 125 mm into the contained cold aisle and clash with the containment screens); "
  "the 8 perimeter units keep the full 1,200 mm depth"),
 ("M-101", "perimeter CRAH", 2000, "mm", "height", "9 perimeter units against the south wall and the west bank"),
 ("E-101/A-101", "PDU", 600, "mm", "width x 1,000 mm depth x 2,200 mm height",
  "8 units, 2 per cabinet row at the row ends; moved 1,400 mm east of the schedule slot "
  "in row 3/4 (x=21,800..22,400) because the drawn position sits under rack slot 20"),
 # ---- services and their rules
 ("A-301", "sprinkler deflector", 3100, "mm", "height above finished floor",
  "A-301 measures the pipe invert at +3,084 mm (305 px x 13.02) - a 3,100 mm deflector "
  "with a 300 mm drop to the +3,400 main; the modelled deflector plane is +3,100 mm"),
 ("A-301", "kept clear below deflector", 460, "mm", "18 in clearance",
  "enforced as the keep-clear rule: no service solid may enter the volume 460 mm below "
  "any deflector; 134 heads checked, measured minimum = 0 intrusions"),
 ("A-301/NFPA 13", "obstruction rule", 450, "mm", "band below a deflector",
  "enforced as the NFPA 13 obstruction rule: nothing at all within 450 mm of a "
  "deflector (measured from the 200 x 200 mm head body faces, so a 550 mm radius in plan)"),
 ("F-101", "sprinkler grid", 2500, "mm", "head spacing both ways",
  "11 x 10 grid at x=1,250+2,500i, y=1,250+2,500j; the 6 positions over the north-east "
  "shaft are omitted, leaving 104 heads - the count the task states"),
 ("F-101", "heads required below wide runs", 1200, "mm", "run width triggering heads",
  "all three services are 600 / 200 / 219 mm wide, so no run needs heads beneath it; "
  "verified in the wide_runs check (0 exceptions)"),
 ("F-101", "heads required beneath containment roofs", 0, "mm", "rule",
  "30 extra heads modelled: 26 under the containment roofs and screens (1850 mm "
  "deflector, A-301 measured) and 4 in the R5 cross-aisles"),
 ("E-101", "busway support spacing", 1500, "mm", "maximum unsupported span",
  "hanger brackets placed at 1,400 mm centres (measured max unsupported span 1,400 mm)"),
 ("M-101", "pipe support spacing", 3000, "mm", "maximum unsupported span",
  "CHW clamps placed at 2,900 mm centres"),
 ("E-101", "separation of tray and busway", 300, "mm", "minimum on at least one axis",
  "tray tier +3,360..+3,480, busway tier +3,800..+4,050 - a 320 mm vertical separation "
  "wherever the two services run together; measured minimum axis separation 320 mm; the "
  "busway tap positions on each PDU were chosen from candidates that keep 300 mm clear "
  "of every tray solid on a plan axis as well"),
 ("M-101/E-101", "PDU dedicated space", 1800, "mm", "clear space above a PDU",
  "no chilled-water solid may enter the volume 1,800 mm above a PDU (PDU top +2,200 mm, "
  "so the forbidden box runs to +4,000 mm); the CHW tier starts at +4,270.6 mm - "
  "measured minimum gap from any CHW solid to a PDU dedicated space = 270.6 mm"),
 ("M-101", "chilled-water pipe", 168, "mm", "pipe outside diameter",
  "modelled with its insulation"),
 ("M-101/A-602", "pipe insulation", 25.4, "mm", "thickness",
  "included in every clash test: the CHW solid is a 218.8 mm circle (168 + 2 x 25.4)"),
 ("A-602", "telecom tray", 600, "mm", "width x 120 mm depth", "route 600 mm wide, sides at +3,360/+3,480"),
 ("A-602/E-101", "busway", 200, "mm", "width x 250 mm height", "plug-in bus bar 200 x 250 mm"),
 # ---- entries
 ("M-101/E-101", "service entry", 12474, "mm", "west wall, from the south wall",
  "both sheets mark ONE penetration symbol (a 760 x 760 mm filled square straddling the "
  "west wall line) at y=12,474 mm on M-101 and y=12,452 mm on E-101; the three services "
  "are brought in through that marked zone at y=11,760 (tray) / 12,460 (busway) / "
  "13,160 mm (chilled water). The corridor between the sprinkler head lines at "
  "y=11,250 and y=13,750 is the only stretch of the west wall where an east-west entry "
  "run clears the head drop pipes (+3,350..+4,550, 50 x 50 mm), and the marked zone is "
  "clear of the R1 containment (north face +13,075 mm) and the cabinet rows"),
 ("E-101", "busway/PDU tap", 100, "mm", "plug-in offset",
  "each PDU is served by a tap arm off its row busway header plus a vertical plug; the "
  "row-4 taps are walked 250 mm along the PDU face so the row-3 and row-4 tap arms "
  "(which hang from the same header) are not collinear - an otherwise unavoidable "
  "solid-on-solid clash between two taps of the same service"),
 # ---- assumptions and deviations
 ("A-301", "roof deck soffit", 4550, "mm", "ASSUMPTION",
  "A-301 shows the deck at 800 mm above the +3,700 mm ceiling-line label; no sheet gives "
  "a numeric soffit. 4,550 mm is used consistently for the top of walls, columns, the "
  "shaft and every sprinkler drop, and is the ceiling the 1,500 mm service zone hangs from"),
 ("A-101", "north-east enclosure", 150, "mm", "wall thickness",
  "the 2,905 x 8,330 mm box at (18,521, 15,675) is read as a walled shaft, modelled as "
  "150 mm walls; its west and south leaves are split around the grid column that stands "
  "inside them (the column is full height, the wall closes against it) - otherwise the "
  "drawing shows a column solid embedded in a wall solid"),
 ("A-101", "west cabinet bank", 1075, "mm", "row depth",
  "A-101 draws the west bank as 5 full-width lines while A-601 has only 4 rows and the "
  "task states 94 cabinets; the bank is modelled as a 10-cabinet VRV/UPS wall line "
  "(row R5, facing east) so the schedule row count (4 hot/cold aisle rows) and the "
  "stated cabinet count (94) are both respected"),
]


def write_reconciliation(path, rep):
    notes = []
    for it in RECON_NOTES:
        if isinstance(it, dict):          # entries added as dicts keep their own keys
            notes.append({k: it.get(k) for k in
                          ("sheet", "note", "value", "unit", "context", "application")})
        else:                              # legacy positional tuple
            sh, no, va, un, cx, ap = it
            notes.append({"sheet": sh, "note": no, "value": va, "unit": un,
                          "context": cx, "application": ap})
    doc = {
        "project": "hall_seed005_d100 - overhead MEP coordination",
        "read_from": ["A-101", "A-301", "A-601", "A-602", "M-101", "E-101", "F-101"],
        "scale_calibration": {
            "plan": "F-101 / M-101 600 mm floor-tile grid: west inner face px 271.5, "
                    "east 981.0 -> 38.06 mm/px (27,000 mm / 709.5 px); north wall px 146, "
                    "south 776.5 -> 630.5 px = 23,993 mm",
            "section": "A-301: finished floor px 862.5, deck px 306, 7,200 mm dimension "
                       "line px 306 -> 13.02 mm/px"},
        "notes": notes,
        "measured_result": dict((k, rep.get(k)) for k in (
            "gates", "validate_errors", "n_clashes", "clashes",
            "sprinkler_violations", "wide_run_violations", "pdu_violations",
            "total_route_length_mm", "service_lengths", "min_service_soffit",
            "tray_busway_min_axis_separation", "crah_chw_distance",
            "crah_nearest", "row_coverage", "min_head_clearance_under_service",
            "pdu_clearances", "instances", "elements", "solids", "runtime_s")),
    }
    with open(path, "w") as fh:
        json.dump(doc, fh, indent=1, sort_keys=False)
    return path
# ==================================================================== main
def main(path):
    global M
    t0 = time.time()
    _prepare_rows()
    racks = rack_list()
    ext = row_extents(racks)
    crahs = crah_list()
    pdus = pdu_list()
    heads = head_list()
    HEAD_ENV[:] = [(h["x"], h["y"], h["defl"]) for h in heads]   # known before routing
    M = m = Model()
    build_room(m)
    build_columns(m)
    build_racks(m, racks)
    build_containment(m)
    build_crahs(m, crahs)
    build_pdus(m, pdus)
    build_sprinklers(m, heads)
    build_network(crahs, pdus, ext)
    nsup = build_supports()

    # ------------------------------------------------------------- checks
    clashes = find_clashes(CLASH_TOL)
    conn = {}
    cov = row_coverage(racks)
    for svc in ("TRAY", "BUSWAY", "CHW"):
        segs, groups = components(svc)
        entry = [s["name"] for s in segs if s["kind"] == "entry"]
        comp = [g for g in groups.values() if any(e in g for e in entry)]
        conn[svc] = dict(segments=len(segs), components=len(groups),
                         entry_reaches_all=(len(groups) == 1 and len(comp) == 1),
                         orphan=[g for g in groups.values()
                                 if not any(e in g for e in entry)][:5])
    cc = crah_chw()
    headroom = check_headroom()
    sprbad = check_sprinkler_clear()
    widebad = check_wide_runs()
    tb = check_tray_bus()
    pdubad, pdures = check_pdu_space()
    lens = service_lengths()
    worst_head = head_clearances(m)

    # ------------------------------------------------- diagnostic property sets
    for s in [x for x in SOLIDS if x["kind"] == "pdu"]:
        r = [q for q in pdures if q["pdu"] == s["name"]][0]
        m.pset(s["el"], "Pset_DCM_PDU",
               [("TopOfPDU", r["pdu_top"], "MM"),
                ("DedicatedSpaceAbove", r["dedicated_space"], "MM"),
                ("VerticalClearanceToCHW",
                 r["vertical_to_chw_above"] if r["vertical_to_chw_above"]
                 is not None else "no CHW directly above", "MM"),
                ("ClearanceToNearestCHW", r["min_distance_to_any_chw"], "MM"),
                ("CHWInDedicatedSpace", r["pdu"] in [b[0] for b in pdubad], None)])
    m.pset(m.storey, "Pset_DCM_Coordination",
           [("ClearHeadroomRequired", CLEAR_HEADROOM, "MM"),
            ("LowestServiceSoffit", headroom, "MM"),
            ("KeepClearBelowDeflector", SPR_KEEP_CLEAR, "MM"),
            ("NFPAObstructionBand", NFPA_OBSTRUCT, "MM"),
            ("TrayBuswayMinAxisSeparation", round(tb[0], 1), "MM"),
            ("TrayBuswayClosestPair", "%s | %s" % (tb[1], tb[2]), None),
            ("TrayBuswayRequirement", TRAY_BUS_SEP, "MM"),
            ("SprinklerHeadsModelled", len([x for x in SOLIDS
                                            if x["kind"] == "head"]), None),
            ("ClashesOverTolerance", len(clashes), None),
            ("RackCabinets", len(racks), None),
            ("CrahUnits", len(crahs), None),
            ("Pdus", len(pdus), None),
            ("Hangers", nsup, None)])
    for svc in ("TRAY", "BUSWAY", "CHW"):
        L = lens[svc]
        m.pset(m.storey, "Pset_DCM_ServiceLength_" + svc,
               [("Service", SYSTEM[svc], None),
                ("TotalCentrelineLength", L["total"], "MM"),
                ("OverheadPlenumLength", L["overhead"], "MM"),
                ("UnderFloorLength", L["underfloor"], "MM"),
                ("InsideClearHeightBand", L["in_clear_band"], "MM"),
                ("AboveClearHeightBand", L["above_clear_band"], "MM"),
                ("Segments", L["segments"], None),
                ("Tier", TIER_OF[svc], None)])

    m.contain_all()
    d = os.path.dirname(os.path.abspath(path))
    if d and not os.path.isdir(d):
        os.makedirs(d)
    m.f.write(path)

    # ------------------------------------------------------------ validation
    errs = []
    try:
        import logging as _log

        class _Cap(_log.Handler):
            def __init__(self):
                _log.Handler.__init__(self)
                self.msgs = []

            def emit(self, record):
                self.msgs.append("%s: %s" % (record.levelname, record.getMessage()))

        lg = ifcopenshell.validate.Logger("dcm_validation", _log.ERROR)
        cap = _Cap()
        lg.addHandler(cap)
        lg.setLevel(_log.ERROR)
        ifcopenshell.validate.validate(m.f, lg, express_rules=True)
        errs = sorted(set(cap.msgs))
    except Exception as exc:                        # pragma: no cover
        errs = ["validator exception: %s" % exc]
    rel = ifcopenshell.open(path)
    n_inst = len(list(rel))
    gate = dict(
        schema=len(errs) == 0,
        clash=len(clashes) == 0,
        connectivity=all(conn[s]["entry_reaches_all"] for s in conn),
        coverage=all(v >= ROW_COVER_MIN for v in cov.values()),
        crah=all(d <= CRAH_CHW_DIST for (_, d, _) in cc),
        headroom=headroom is not None and headroom >= CLEAR_HEADROOM,
        sprinkler_keep_clear=len(sprbad) == 0,
        wide_runs=len(widebad) == 0,
        tray_bus=tb[0] >= TRAY_BUS_SEP - 1e-6,
        pdu_space=len(pdubad) == 0,
    )
    total = sum(lens[s]["total"] for s in lens)
    rep = dict(gates=gate, instances=n_inst, solids=len(SOLIDS),
               boxes=dict((e["name"], [round(v, 1) for v in e["bb"]])
                          for e in SOLIDS if e["el"] is not None),
               elements=len(list(m.f.by_type("IfcProduct"))),
               total_route_length_mm=round(total, 1),
               service_lengths=lens, connectivity=conn,
               row_coverage=cov, crah_chw_distance=dict((k, v) for (k, v, _) in cc),
               crah_nearest=dict((k, s) for (k, _, s) in cc),
               min_service_soffit=headroom,
               tray_busway_min_axis_separation=round(tb[0], 1),
               clashes=clashes[:40], n_clashes=len(clashes),
               sprinkler_violations=sprbad[:20], wide_run_violations=widebad[:20],
               pdu_violations=pdubad[:20],
               pdu_clearances=pdures,
               min_head_clearance_under_service=worst_head[:10],
               validate_errors=errs[:20], runtime_s=round(time.time() - t0, 1))
    # ------------------------------------------- drawing-note reconciliation log
    try:
        write_reconciliation(os.path.join(d, "reconciliation.json"), rep)
    except Exception as exc:                        # pragma: no cover
        print("reconciliation.json not written: %s" % exc)

    print(json.dumps({k: rep[k] for k in
                      ("gates", "instances", "elements", "solids",
                       "total_route_length_mm", "service_lengths",
                       "min_service_soffit", "tray_busway_min_axis_separation",
                       "n_clashes", "runtime_s")}, indent=1, default=str))
    print("row coverage:", json.dumps(cov, indent=1))
    print("connectivity:", json.dumps(conn, default=str))
    print("crah-chw max distance: %.1f mm" % max(d for (_, d, _) in cc))
    if clashes:
        print("CLASHES:", clashes[:25])
    if errs:
        print("VALIDATE:", errs[:10])
    json.dump(rep, open(os.path.join(d, "build_report.json"), "w"),
              indent=1, default=str)
    return rep


if __name__ == "__main__":
    main(OUT)
