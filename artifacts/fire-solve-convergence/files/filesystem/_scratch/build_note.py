#!/usr/bin/env python3
# Build /filesystem/CFDME-2025-041_transient_solve_disposition_revA.docx
import docx
from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

NAVY = "0F2A4A"; LIGHT = "F8FAFC"; BAR = "F1F5F9"; GREY = "64748B"; AMBER = "9A6B00"
doc = Document()

# ---------- page setup ----------
s = doc.sections[0]
s.page_width = Inches(8.5); s.page_height = Inches(11)
s.left_margin = s.right_margin = Inches(1.0)
s.top_margin = Inches(0.8); s.bottom_margin = Inches(0.8)

st = doc.styles['Normal']
st.font.name = 'Arial'; st.font.size = Pt(10)
st.element.rPr.rFonts.set(qn('w:eastAsia'), 'Arial')
st.paragraph_format.space_after = Pt(6)
st.paragraph_format.line_spacing = 1.05

def shade(p, fill, border=None, bsz=18, bspace=12):
    pPr = p._p.get_or_add_pPr()
    shd = OxmlElement('w:shd'); shd.set(qn('w:val'), 'clear'); shd.set(qn('w:fill'), fill)
    pPr.append(shd)
    if border:
        pbdr = OxmlElement('w:pBdr')
        e = OxmlElement('w:' + border)
        e.set(qn('w:val'), 'single'); e.set(qn('w:sz'), str(bsz))
        e.set(qn('w:space'), str(bspace)); e.set(qn('w:color'), NAVY)
        pbdr.append(e); pPr.append(pbdr)

def para(text='', size=10, bold=False, italic=False, align=None, before=0, after=6,
         color=None, font='Arial', space_line=1.05, indent=None):
    p = doc.add_paragraph()
    pf = p.paragraph_format
    pf.space_before = Pt(before); pf.space_after = Pt(after); pf.line_spacing = space_line
    if indent is not None: pf.left_indent = Inches(indent)
    if align == 'c': p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    if align == 'r': p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    if text:
        r = p.add_run(text); r.font.size = Pt(size); r.bold = bold; r.italic = italic
        r.font.name = font
        if color: r.font.color.rgb = RGBColor.from_string(color)
    return p

def rich(parts, size=10, before=0, after=6, align=None, indent=None, font='Arial'):
    """parts = list of (text, bold, italic) or (text, bold, italic, color)"""
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(before); p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.line_spacing = 1.05
    if indent is not None: p.paragraph_format.left_indent = Inches(indent)
    if align == 'c': p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for t in parts:
        r = p.add_run(t[0]); r.bold = t[1]; r.italic = t[2]; r.font.size = Pt(size); r.font.name = font
        if len(t) > 3 and t[3]: r.font.color.rgb = RGBColor.from_string(t[3])
    return p

def bullet(text, size=9.5, bold_lead=None):
    p = doc.add_paragraph(style='List Bullet')
    p.paragraph_format.space_before = Pt(0); p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.02
    if bold_lead:
        r = p.add_run(bold_lead); r.bold = True; r.font.size = Pt(size); r.font.name = 'Arial'
    r = p.add_run(text); r.font.size = Pt(size); r.font.name = 'Arial'
    return p

def h1(text):
    return para(text, size=12.5, bold=True, before=12, after=6)

def h2(text):
    return para(text, size=10.5, bold=True, before=8, after=4)

def cellfill(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement('w:shd'); shd.set(qn('w:val'), 'clear'); shd.set(qn('w:fill'), fill)
    tcPr.append(shd)

def table(headers, rows, widths=None, size=8.8, hdr_size=8.8, align_cols=None, first_col_bold=False):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = 'Table Grid'; t.alignment = WD_TABLE_ALIGNMENT.LEFT
    t.autofit = False
    hdr = t.rows[0]
    for i, htxt in enumerate(headers):
        c = hdr.cells[i]; c.text = ''
        p = c.paragraphs[0]; p.paragraph_format.space_before = Pt(1); p.paragraph_format.space_after = Pt(1)
        r = p.add_run(htxt); r.bold = True; r.font.size = Pt(hdr_size); r.font.name = 'Arial'
        r.font.color.rgb = RGBColor.from_string('FFFFFF')
        cellfill(c, NAVY)
    for row in rows:
        # a cell may be given as a list/tuple of sub-cells; flatten so columns line up
        row = [x for cell in row for x in (list(cell) if isinstance(cell, (list, tuple)) else [cell])]
        assert len(row) == len(headers), 'row width %d != headers %d: %r' % (len(row), len(headers), row[:2])
        cells = t.add_row().cells
        for i, v in enumerate(row):
            c = cells[i]; c.text = ''
            p = c.paragraphs[0]; p.paragraph_format.space_before = Pt(1); p.paragraph_format.space_after = Pt(1)
            if align_cols and i < len(align_cols) and align_cols[i] == 'c': p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            txt = str(v)
            bold = (first_col_bold and i == 0)
            # inline **bold** support
            segs = txt.split('**')
            for j, seg in enumerate(segs):
                if not seg: continue
                r = p.add_run(seg); r.font.size = Pt(size); r.font.name = 'Arial'
                r.bold = bold or (j % 2 == 1)
    if widths:
        for i, w in enumerate(widths):
            for row in t.rows:
                row.cells[i].width = Inches(w)
    return t

def kv_table(rows, w1=1.85, w2=4.65, size=9.0):
    t = doc.add_table(rows=0, cols=2)
    t.style = 'Table Grid'; t.autofit = False
    for k, v in rows:
        cells = t.add_row().cells
        for i, txt in enumerate((k, v)):
            c = cells[i]; c.text = ''
            p = c.paragraphs[0]; p.paragraph_format.space_before = Pt(1); p.paragraph_format.space_after = Pt(1)
            r = p.add_run(txt); r.bold = (i == 0); r.font.size = Pt(size); r.font.name = 'Arial'
            cellfill(c, LIGHT)
        cells[0].width = Inches(w1); cells[1].width = Inches(w2)
    return t

def code_block(lines, size=8.2):
    t = doc.add_table(rows=0, cols=1); t.style = 'Table Grid'
    for ln in lines:
        cells = t.add_row().cells
        c = cells[0]; c.text = ''
        p = c.paragraphs[0]; p.paragraph_format.space_before = Pt(0); p.paragraph_format.space_after = Pt(0)
        r = p.add_run(ln if ln else ' '); r.font.size = Pt(size); r.font.name = 'Consolas'
        cellfill(c, 'F4F4F0')
    return t

def stamp_para(text, size=9.0, bold=False, italic=False, color=None, after=3):
    p = para(text, size=size, bold=bold, italic=italic, color=color, after=after)
    shade(p, LIGHT, border='left')
    return p

# =========================================================================
# LETTERHEAD
# =========================================================================
p = para('THE CFD ME   |   Tucson, Arizona   |   AZ PE #48213   |   CFDME-2025-041 rev A',
         size=8.5, bold=True, align='c', after=10, color=NAVY)
shade(p, BAR, border='left', bsz=18, bspace=12)

para('Disposition of the Third Steady-Solve Attempt and Authorization of the Transient Run',
     size=18, bold=True, align='c', after=4)
para('CFDME-2025-041 — Ocotillo WUI Wildfire, Phase 1  ·  Transient Solve Disposition, rev A  ·  Date of issue: 10/10/2025',
     size=10.5, bold=True, align='c', after=12)

kv_table([
 ('Project', 'CFDME-2025-041 — Ocotillo WUI Wildfire, Phase 1 (desert-fire exposure of a printed-masonry wall assembly)'),
 ('Client', 'Ocotillo Additive Structures — B. Rennert (engineering), T. Buckhalter (principal)'),
 ('Subject of disposition', 'Third steady-solve attempt, log.solve_20251009_attempt3.txt (SLURM job borrego/41304, 10/09/2025), '
                            'and the case configuration delivered with it at Case/system/controlDict by Mulshi Simulation Labs '
                            '(A. Deshmukh / S. Bhatia). Disposition is required before a fourth steady attempt is started.'),
 ('Standards applied', 'CFDME_Modeling_Standards_Fire_rev4.pdf (eff. 08/15/2025); CFDME_QA_Verification_Standard_rev3.pdf '
                       '(eff. 07/01/2025); CFDME Validation Procedure rev 2; CFDME Units SOP rev 2; '
                       'Firm/Standards/Reference_Cases/fireFoam_transient_controlDict.txt; CFDME-2025-041-SOW-01 (signed 10/08/2025)'),
 ('Originating engineer', 'Gordon Selby, PE — AZ PE #48213'),
 ('Reviewing / authorizing engineer', 'Marguerite Falk, PE — Technical Director & Reviewing Engineer, AZ PE #42798'),
 ('Disposition', 'Returned for correction. No fourth steady-solve attempt is authorized. Transient Run 1 is authorized as '
                 'specified in Section 5, subject to the conditions of Section 5.8.'),
 ('Date', '10/10/2025'),
])

# =========================================================================
para('1.  Disposition in brief', size=12.5, bold=True, before=12, after=6)
bullet('the attempt oscillated in a residual plateau band of 3.24 × 10⁻⁴ to 7.83 × 10⁻⁴ (dimensionless) from outer iteration 400 to 800 (the 15 samples from iteration 450 onward span 3.24 × 10⁻⁴ to 7.83 × 10⁻⁴, mean 5.76 × 10⁻⁴), and the run reports that oscillation at a period of 1.15 s.',
       bold_lead='The plateau in attempt 3: ')
bullet('0.87 Hz, period 1.15 s, from f = 1.5 · D^(−1/2) with D = 3.0 m (Modeling Standard rev 4 §4). The run\'s reported 1.15 s is 0.41 % from the correlation value of 1.1547 s (0.00 % against the standard\'s printed 1.15 s).',
       bold_lead='What this plume should show: ')
bullet('nominal only. The record is 800 outer iterations long, so the claimed 1150-iteration cycle cannot be resolved from it; the "200 residual samples" cited do not exist in the log (29 velocity-residual samples at a 25-iteration stride); and the 1.15 s label rests on an internal pseudo-time of 0.001 s per iteration that contradicts the case\'s own deltaT of 0.01 s by a factor of 10.00 (Units SOP rev 2 §4 sanity test). The 1.15 s period is independently established only on the transient LES run of record (three_grid_study_outputs.txt, fine grid, t = 40.00 s).',
       bold_lead='That agreement is ')
bullet('no. Modeling Standard rev 4 §4 states normatively that no time-invariant flow field exists for an oscillating plume that any residual-tolerance schedule can converge to; §2 classifies this fire (Fr = 1.47 at 8.0 m/s, D_char = 3.0 m) as mixed-convection, which §2 requires to be solved as a wind-forced buoyancy-reacting transient. A fourth steady attempt cannot succeed and is not authorized.',
       bold_lead='Whether a steady solution exists: ')
bullet('the time-control block. As delivered it is a steady, iteration-counted block with none of the four transient entries required by §4. What it should be is given in full at Section 5.1: endTime 31.10 s, deltaT 0.001 s initial, adjustTimeStep yes, maxCo 0.9, maxDeltaT 0.01 s, writeControl adjustableRunTime, writeInterval 0.0460 s. Eight entries differ from the delivered block, two of them absent from it.',
       bold_lead='The governing non-conforming item: ')
bullet('4 h 28 m of solver wall clock for one case as authorized, and 26 h 49 m for the six-case matrix procured by SOW §3.1, on the firm\'s projection basis. Two of the five conditions in that basis cannot be met on the present record, so the figures are conditional planning estimates and not a schedule.',
       bold_lead='Cost: ')
bullet('6 h 41 m of solver wall clock (24,060.4 s), 424.3 core-hours of user CPU time, 0.00 s of physical simulated time. That is 1.49 times one authorized case spent to produce no usable result field; the mesh, the inlet definition, the probe stations and the diagnostic record carry forward, the solved field does not.',
       bold_lead='Attempt 3 consumed: ')

# =========================================================================
para('2.  Facts relied on, with source and unit', size=12.5, bold=True, before=12, after=6)
rich([('All values below are taken from the records named; no value in this disposition is carried from memory, and no derived value is entered where a primary measurement exists (Units SOP rev 2 §1, §4).', False, False)], size=9.5, after=6)
table(['Quantity', 'Value', 'Source (file, clause/line)'], [
 ['Characteristic fire diameter, D_char', '3.0 m', 'Scoping memo 10/08/2025 §5; SOW Exhibit A'],
 ['Design heat release rate, Q_dot', '30.1 MW', 'Scoping memo §3 (revised burn data, 10/09/2025)'],
 ['Modified fire diameter, D*', '3.76 m', 'Scoping memo §5.1; three_grid_study_outputs.txt line 394'],
 ['Puffing frequency correlation', 'f = 1.5 · D^(−1/2) Hz, D in m', 'Modeling Standard rev 4 §4 (Cetegen–Ahmed, adopted normative)'],
 ['Froude number at 8.0 m/s', 'Fr = 1.47 (dimensionless)', 'Scoping memo §4; Fr = u_wind / sqrt(g · D_char), g = 9.81 m/s²'],
 ['Regime band', 'mixed convection for 0.5 ≤ Fr < 2.0', 'Modeling Standard rev 4 §2'],
 ['Production mesh (attempt 3 ran on)', '11 214 862 cells', 'log.snappyHexMesh_20251009.txt line 962; log.solve_20251009_attempt3.txt line 141'],
 ['Verified fine grid (three-grid study)', '11 196 000 cells, dx = 0.5 m', 'three_grid_study_outputs.txt lines 368, 383'],
 ['Source geometry of record', 'OAS-WUI-01_revC.FCStd', 'SOW §5; deliverable manifest D03; snappy log line 33'],
 ['Wind inlet reference velocity / height', 'Uref = 8.0 m/s at Zref = 6.1 m (20 ft)', 'log.solve_20251009_attempt3.txt lines 126–127; SOW §3.1'],
 ['Surface roughness / displacement', 'z0 = 0.03 m; d = 0.0 m', 'log.solve_20251009_attempt3.txt lines 128–129'],
 ['Inlet direction (case 3.1-B)', 'flowDir = (cos 240°, sin 240°, 0) = (−0.500, −0.866, 0)', 'log.solve_20251009_attempt3.txt line 130 (Uref, Zref at lines 126–127; z0, d at lines 128–129)'],
 ['Run of record, fine grid', '40.00 s simulated in 5 h 45 m solver wall clock', 'three_grid_study_outputs.txt lines 361, 364'],
 ['Attempt-3 wall clock', '6 h 41 m (24,060.4 s ExecutionTime), 64 cores', 'log.solve_20251009_attempt3.txt lines 689, 734–741'],
 ['Matrix procured', 'six (6) transient wildfire cases (3.1-A … 3.1-F)', 'SOW §3.1 and Exhibit A'],
 ['Case-specific ceilings', 'maxDeltaT = 0.01 s; deltaT = 0.001 s initial', 'Reference_Cases/fireFoam_transient_controlDict.txt'],
], widths=[2.05, 2.15, 2.3], size=8.6)

rich([('Conversion of the US-customary inputs of record, using the firm-blessed factors of Units SOP rev 2 §3 verbatim: ', False, False),
      ('1 ft = 0.3048 m', True, False),
      (', so the SOW §3.1 reference height of 20 ft = 20 ft × 0.3048 m/ft = 6.1 m (6.096 m), which is the Zref used in the case. ', False, False),
      ('T[K] = T[°C] + 273.15', True, False),
      (', so the SOW §3.1 design-ambient band of 35–42 °C is 308.15 K to 315.15 K; the min(T) = 308.15 K reported in the attempt-3 log is the '
       'low end of that band. No wind speed in this disposition derives from a mile-per-hour value: Units SOP rev 2 §3 does not bless an mph '
       'factor, and the only mph quantity in the contract set — the 96 mph basic wind speed of SOW §3.2 — belongs to the structural '
       'wind-pressure extraction, which is outside the boundary of this note (Section 9). This disposition is reported in SI units throughout.',
       False, False)],
     size=9.5, before=6, after=6)

# =========================================================================
para('3.  Question 1 — the residual plateau of attempt 3, and how close it is to the plume mode',
     size=12.5, bold=True, before=12, after=6)

h2('3.1  What this plume should show')
rich([('Modeling Standard rev 4 §4 makes the Cetegen–Ahmed relationship normative for design fires in the buoyancy-dominated and '
       'mixed-convection regimes: ', False, False), ('f = 1.5 · D^(−1/2) Hz', True, False),
      (' with D in metres. With the sub-domain source diameter of record, D_char = 3.0 m (scoping memo §5):', False, False)], after=4)
bullet('f = 1.5 × (3.0 m)^(−1/2) = 0.866025 Hz → 0.87 Hz.')
bullet('T = 1 / f = 1.154701 s → 1.15 s.')
rich([('These are the two printed values of the standard\'s own worked example for a firm-standard LES sub-domain segment of D = 3.0 m. '
       '§4 further requires that ', False, False), ('every LES run at this diameter display monitor-point oscillation at this frequency', False, True),
      (' — it is "the signature of physically-resolved plume dynamics", not a numerical artefact.', False, False)], after=6)

h2('3.2  What attempt 3 showed')
table(['Item', 'As recorded in log.solve_20251009_attempt3.txt'], [
 ['Solver mode', 'Steady SIMPLE (fireFoam with nOuterCorrectors = 1); "Time interpreted as iteration count"; endTime 800 reached, exit code 0'],
 ['Residual plateau band (momentum)', '3.24 × 10⁻⁴ to 7.83 × 10⁻⁴ (dimensionless), initial Ux/Uy/Uz residuals, iterations 450–800; mean of the 15 logged samples 5.76 × 10⁻⁴'],
 ['Residual plateau band (pressure)', '2.02 × 10⁻⁵ to 2.86 × 10⁻⁵ (dimensionless) over the same range'],
 ['Plateau onset', 'iteration ~400 of 800: Ux bottoms at 3.42 × 10⁻⁴ (dimensionless) at iteration 400 and rises to 7.83 × 10⁻⁴ by iteration 500; the band never re-enters tolerance to the end of the record'],
 ['Against the tolerances in force', 'targets in force at the end of the run: Ux 1.0 × 10⁻⁴ (dimensionless), loosened from 1.0 × 10⁻⁵ at line 451; p 1.0 × 10⁻⁵ (dimensionless), loosened from 1.0 × 10⁻⁶ at line 617 (the closing narrative dates these to iterations 500 and 700; the log writes them before iterations 500 and 625): the band is 3.24 × to 7.83 × over Ux and 2.02 × to 2.86 × over p. Against the original targets of 1.0 × 10⁻⁵ (Ux) and 1.0 × 10⁻⁶ (p) it is 32 × to 78 × over.'],
 ['Oscillation reported', 'Operator note (S. Bhatia, log lines 534–542): "Period estimated from autocorrelation of the last 200 residual samples at ~1150 outer iterations, equivalent to 1.15 s of the internal pseudo-time reported by the probe function object … amplitude ~40 K peak-to-peak in T, ~2.4 m/s peak-to-peak in Uz." Closing narrative: "T and Uz probes at probe 0 … oscillate at a matching period of ~1.15 s"'],
 ['Monitor amplitudes, as extracted from the logged samples at iterations ≥ 450', 'probe 0 (1.5 m, 0 m, 8 m): T from 1157.4 K (line 527) to 1259.1 K (line 657), peak-to-peak 101.7 K; Uz from 4.49 m/s (line 527) to 6.24 m/s (line 657), peak-to-peak 1.75 m/s. Neither matches the ~40 K quoted in the operator note; the ~2.4 m/s Uz figure matches the swing over the whole probe record (3.87 m/s to 6.24 m/s = 2.37 m/s), not the plateau swing (Units SOP rev 2 §4).'],
 ['Field bounds at the close of the record', 'min/max(T) = 308.15 K / 1576.1 K at the last-but-one residual block (line 673; line 687 gives 308.15 K / 1575.4 K at Time = 800); probes at Time = 800 (lines 692–696): probe 0 U = (1.76, −0.12, 5.71) m/s, T = 1224.8 K; probe 1 U = (1.29, −0.09, 8.06) m/s, T = 1266.7 K; probe 2 U = (1.40, 0.09, 5.63) m/s, T = 972.8 K.'],
 ['Physical interpretation offered by the operator', 'Explicitly not physical: "an under-relaxation / coupling artifact from the density–buoyancy loop that a steady solve cannot damp out" (line 541); closing narrative, lines 717–720: "trapped in a limit cycle driven by the buoyancy-density feedback in the plume core, and is not converging to a steady fixed point". The operator also records under-relaxation as already reduced to U 0.3, p 0.2, h 0.5, k/ε 0.4 (line 42)'],
], widths=[1.9], size=8.7)
rich([('So the run displayed a period of ', False, False), ('1.15 s', True, False),
      (' and its reciprocal frequency of ', False, False), ('0.87 Hz', True, False), ('.', False, False)], after=6)

h2('3.3  How close they are, as a percentage')
table(['Comparison', 'Expected', 'Attempt 3', 'Difference'], [
 ['Period, against the unrounded correlation', '1.154701 s (1.15 s reported)', '1.15 s', '0.41 % short  [(1.154701 − 1.15) / 1.154701]'],
 ['Frequency, against the unrounded correlation', '0.866025 Hz (0.87 Hz reported)', '0.87 Hz, i.e. 0.869565 Hz implied by the reported 1.15 s period', '0.41 % high  [(0.869565 − 0.866025) / 0.866025]; 0.46 % on the log\'s literal 0.87 Hz'],
 ['Period, against the standard\'s printed worked example', '1.15 s', '1.15 s', '0.00 %'],
 ['Frequency, against the standard\'s printed worked example', '0.87 Hz', '0.87 Hz', '0.00 %'],
], widths=[2.35, 1.55, 1.55, 1.35], size=8.7)
rich([('Reported figure: ', False, False), ('0.41 %', True, False),
      (' (period basis, against the unrounded correlation), and the same 0.41 % for the frequency that period implies; 0.46 % if the log\'s literal 0.87 Hz is used instead. The plateau frequency is not a separate measurement: the log reports one quantity, a cycle period, and the frequency quoted above is its reciprocal. Both percentages are quoted to two decimals, and the difference between them is entirely the rounding of the reported figure, not a difference in the flow.', False, False)],
     size=9.5, after=8)

h2('3.4  Why the match is nominal and must not be read as confirmation')
bullet('the run ended at outer iteration 800 (line 698). A cycle of 1150 iterations is longer than the entire record, so the period cannot have been measured from it; and the "last 200 residual samples" the note cites do not exist — the log writes the velocity residuals every 25 iterations, giving 29 samples in total and 15 after iteration 450.',
       bold_lead='Record length: ')
bullet('the 1.15 s label requires 0.001 s per outer iteration. The delivered controlDict sets deltaT = 0.01 s, so on the case\'s own declared time base 1150 iterations is 11.50 s and 800 iterations is 8.00 s. The two time bases differ by a factor of exactly 10.00 (dimensionless), and the case carries no third entry that reconciles them (Units SOP rev 2 §4: a derived quantity whose basis contradicts the boundary conditions of record is defective).',
       bold_lead='The seconds conversion is undocumented and self-contradictory: ')
bullet('the momentum-residual series in the same log has local maxima at outer iteration 500, 650 and 775 (iteration count), local minima at 400, 575 and 725, and its autocorrelation peaks at a lag of 150 outer iterations. That is 7.7 times shorter than the 1150 iterations the note reports. On the operator\'s own pseudo-time the measured cycle is 0.15 s (6.67 Hz); on the case\'s declared deltaT it is 1.50 s (0.67 Hz). Neither is 1.15 s. The steady record therefore contains no evidence of the 0.87 Hz plume mode; what it shows is consistent with the operator\'s own alternative reading — a linear-solver/under-relaxation limit cycle in the coupled U–p–h–ρ loop.',
       bold_lead='The delivered data contradict the reported period: ')
bullet('monitor values are printed every 25 outer iterations, i.e. 6.00 samples per measured cycle — below the 25 samples per period that §4 requires for exactly this reason. No period measurement of any quality can be taken from this record, which is itself an argument of §4.',
       bold_lead='The record is under-sampled to measure a period at all: ')
bullet('the 1.15 s plume mode is demonstrated on the fine LES grid, in physical time, over 20+ puffing cycles sampled at t = 40.00 s (three_grid_study_outputs.txt line 371: "Puffing period recovered 1.15 s"; coarse 1.14 s, medium 1.15 s). That is the record to cite for the plume frequency — not attempt 3.',
       bold_lead='Where the period is in fact established: ')
rich([('This does not change the disposition. The standard\'s §4 statement is normative and regime-based: a mixed-convection plume has a finite physical frequency, therefore no time-invariant field exists to converge to. Attempt 3 is returned on that ground, whether or not its iteration-cycle is the plume mode.',
       False, True)], size=9.5, after=6)

# =========================================================================
para('4.  Question 2 — does a steady solution exist, how the delivered setup stands, and what the '
     'non-conforming item should be', size=12.5, bold=True, before=12, after=6)

h2('4.1  Existence of a steady solution: no')
bullet('Modeling Standard rev 4 §2: Fr = u_wind / sqrt(g · D) = 8.0 m/s / sqrt(9.81 m/s² × 3.0 m) = 1.47 (dimensionless), i.e. Fr of order one — mixed convection, where "wind and buoyancy contribute comparable momentum" and the regime "must be solved as a wind-forced, buoyancy-reacting problem using the full fire solver package of Section 3". §2 makes this call at firm level for the Sonoran Desert WUI envelope (20-ft winds of 5–12 m/s over fire diameters of order a few metres) and states that it "shall not be re-argued case-by-case within that envelope". Fr = 0.92 at 5.0 m/s and 2.21 at 12.0 m/s (scoping memo §4), so all six procured cases sit inside the envelope.')
bullet('Modeling Standard rev 4 §4, normative: "No time-invariant resolution. Because the plume oscillates at a finite, deterministic, physical frequency, no time-invariant flow field exists that any residual-tolerance schedule can converge to." The absence of a fixed point is a property of the physics, not of the solver settings.')
bullet('Modeling Standard rev 4 §3.6 forbids the substitution that was made here: "rev 4 explicitly forbids substituting a steady HVAC configuration (buoyantSimpleFoam or any other steady RANS buoyant solver) for the fireFoam package in any case in scope of this standard … it is not a permissible starting point for fire work." Attempt 3 ran fireFoam but in a steady SIMPLE outer loop with nOuterCorrectors = 1, "Time interpreted as iteration count", and steady RANS k-epsilon — the steady buoyant-RANS configuration the clause closes off, and the same configuration the archived parent case specifies outright as rhoSimpleFoam.')
bullet('Attempt 3\'s own record: residuals plateaued at 3.24 × 10⁻⁴ to 7.83 × 10⁻⁴ (dimensionless) and never re-entered the loosened tolerances of 1.0 × 10⁻⁴ (Ux) and 1.0 × 10⁻⁵ (p); monitors kept swinging ±1.2 m/s and 40 K peak-to-peak. That is the expected symptom of driving a steady solver at a time-dependent problem, not of insufficient under-relaxation.')
rich([('Accordingly: ', False, False), ('a fourth steady-solve attempt is not authorized.', True, False),
      (' The three routes proposed in the operator note are each rejected on this record: (1) reducing the velocity under-relaxation factor from 0.3 to 0.2 (dimensionless) changes the plateau level, not its existence — no under-relaxation schedule removes a physical frequency, and the operator has already stepped relaxation down once (log line 42); (2) tightening the pressure tolerance to 1.0 × 10⁻⁸ with more GAMG sweeps buys a tighter band about the same non-existent fixed point, at further cost; (3) loosening the outer controls a third time (Ux to 1.0 × 10⁻³, p to 1.0 × 10⁻⁴) and accepting the cycle-averaged field as the initial condition is precisely the steady-to-transient substitution prohibited by §3.6 and §7, and it removes the convergence evidence QA rev 3 §3(d) requires before any figure leaves the project.',
       False, False)], after=6)

h2('4.2  How the rest of the delivered setup stands')
table(['#', 'Item as delivered', 'Governing clause', 'Verdict', 'What it should be'], [
 ['1', ['Time-control block: steady; startFrom startTime; startTime 0 s; stopAt endTime; endTime 2000 s; deltaT 0.01 s; adjustTimeStep no; writeControl timeStep; writeInterval 100 (steps); no maxCo; no maxDeltaT', 'Fire std §4 mandatory entries'],
  '**NON-CONFORMING** (governing item)', 'The block at Section 5.1: adjustTimeStep yes, maxCo 0.9, maxDeltaT 0.01 s, writeControl adjustableRunTime, writeInterval 0.0460 s, endTime 31.10 s, deltaT 0.001 s'],
 ['2', ['Turbulence: RAS kEpsilon, Cmu 0.09, C1 1.44, C2 1.92, C3 = −0.33 (buoyancy production term)', 'Fire std §5'],
  '**NON-CONFORMING**', 'LES closure only — dynamic Smagorinsky with Germano–Lilly procedure and test-filter width 2Δ (firm default), or WALE where solid boundaries carry thermal load (preferred here, §5 and §6). §5: "k-epsilon variants applied to LES … are not permitted under rev 4."'],
 ['3', ['Radiation: fvDOM present but greyMeanCombustion absorptivity model, 32 rays (16 up, 16 down), scatterModel none, sootModel none', 'Fire std §3.4 and Appendix A'],
  '**NON-CONFORMING**', 'fvDOM as in §3.4 with the Appendix A reference set for this fuel/flame range: 4 angular directions (S4-equivalent quadrature) and 2 wavelength bands split at 2.5 μm, sized to the design flame range 1200–1700 K; participating-media absorption/emission coefficients set from the combustion product composition, not defaulted (greyMeanCombustion is a default); cavity emissivities 0.90 concrete / 0.25 galvanized steel per the Appendix A assembly library.'],
 ['4', ['Combustion: EDC (v2005 defaults); thermodynamics: JANAF polynomials, sensible enthalpy; species C7H16 surrogate', 'Fire std §3.3, §3.5'],
  'CONFORMING', 'Carry forward unchanged; re-check the surrogate against the revised buffelgrass burn data at run 1 set-up.'],
 ['5', ['Wind inlet: atmBoundaryLayerInletVelocity, Uref 8.0 m/s at Zref 6.1 m, z0 0.03 m, d 0.0 m, flowDir (cos 240°, sin 240°, 0); matching atmBoundaryLayer profiles for k and ε', 'Fire std §3.2'],
  'CONFORMING as specified; **NON-CONFORMING as evidenced** (§5.8 item c)', 'The block itself is §3.2-compliant in type and values and is carried forward as the inlet of record; what the run produced is not that inlet. Confirm the patch normal, the flowDir convention and the realized profile against the stand-off probe record, and attach a patch-face velocity report from the first written time step before run 1 is released.'],
 ['6', ['Mesh: multi-region — atmosphere 9 872 108 cells, outerLeaf 582 214, cavity 212 486, innerLeaf 460 872, ties 87 182; eight refinement levels L0–L7, finest dx = 0.03125 m at the steel ties and tie–concrete interfaces; LES design spacing dx = 0.5 m in the plume core', 'Fire std §6'],
  'CONFORMING in construction, one figure not closable', 'Retain; the conjugate thermal solution must actually be run (§6, item 7 below). Ask the meshing operator which refinement level is the bulk leaf mesh: at dx = 0.0625 m the L7 interface cells at dx = 0.03125 m are 2 × finer and short of the ≥ 4 × that §6 requires; at dx = 0.125 m they are 4 × and compliant.'],
 ['7', ['Thermal treatment as solved: single fluid region only; parent archive states "No conjugate heat transfer regions are defined" with adiabatic zeroGradient walls; solid k/rho/cp carried verbatim from the aerospace parent', 'Fire std §6, §3.5'],
  '**NON-CONFORMING**', 'The §6 mandatory region topology: outer leaf (solid), cavity (fluid with participating radiation), inner leaf (solid), and each tie as its own solid region embedded through both leaves — not a smeared conductivity, not omitted — with temperature-tabulated k, ρ, cp per §3.5 (Appendix A: concrete 1.4 W/(m·K), 2200 kg/m³, 900 J/(kg·K); galvanized steel 45 W/(m·K), 7850 kg/m³, 490 J/(kg·K)); cell size at the fire-exposed face fine enough to resolve the thermal boundary layer.'],
 ['8', ['Spatial verification: three-grid study, dx 1.0 / 0.7 / 0.5 m, D*/dx = 7.5, Pope fraction 0.84 over 20+ cycles, no GCI reported', 'QA rev 3 §5.1, §5.2, §6'],
  'CONFORMING in form, grid-specific', 'Accept as the spatial verification of the study grids only; a production-mesh re-verification is owed (§5.6).'],
 ['9', ['Time-step verification: none delivered (single adaptive step per grid: 4.7 × 10⁻³ / 3.1 × 10⁻³ / 2.2 × 10⁻³ s)', 'Fire std §1, §8'],
  '**INCOMPLETE — open item**', 'A separate time-step refinement study at fixed mesh before any figure from the transient runs is reported (fire std §8: "Mesh and time-step verification … shall follow the current revision of the firm QA Verification Standard").'],
 ['10', ['y+ band: no near-wall y+ figure in the study block or in either mesh log', 'Fire std §5'],
  '**INCOMPLETE — open item**', 'Verify the y+ band after the initial transient has cleared by inspection of near-wall cell heights and the resolved velocity gradient; record it in the Verification section per QA rev 3 §6.'],
 ['11', ['Parent-case carry-over: OAS_case_setup_from_DWA.txt states "Solver, turbulence, freestream, combustion and radiation blocks are carried forward from the parent case"; rhoSimpleFoam steady, compressible, M = 0.25, p_inf 26 500 Pa, T_inf 223 K, ρ_inf 0.4 kg/m³, adiabatic walls', 'Fire std §7'],
  '**NON-CONFORMING**', '§7: "Reuse is prohibited without full physics rebuild", and "a validated non-reacting external-aerodynamics case (e.g. from prior aerospace work) shall not be extended into a fire case by adding a heat-release term." Purge the parent physics block (including the 26 500 Pa / 223 K / M 0.25 freestream) from the case tree and rebuild per §3.'],
 ['12', ['Geometry: the mesh was built from OAS-WUI-01_revC.FCStd, the geometry of record. The client issued revD on 10/09/2025 16:12 adding a continuous hollow parapet of 610 mm with a 50 mm coping cap and a 25 mm drip overhang, bringing total height from 2745 mm to 3355 mm, and asked only that we "Pick it up whenever convenient \u2014 no rush on your end." — no change order was raised', 'Fire std rev4 §7; SOW §7 (out-of-scope list) and §8 (change orders)'],
  'CONDITIONAL', 'revC stands until a change order is executed (the change order log holds CO-001 and CO-002 only, neither of which covers geometry). Run 1 executes on revC. A revD re-mesh is a new geometry and a new mesh: it needs its own §5 verification and its own run of record before any figure is quoted against it, and the client\'s cost query must not be answered on borrowed validation.'],
 ['13', ['Domain top of the production mesh z = 40 m above the floor; all three study grids were built at z = 60 m. Scoping memo §5.1 records a still-air Heskestad flame height of 11.5 m for this source, against the 40 m outlet',
   'Fire std rev4 §7 — a case is validated for the physical regime and the boundary conditions under which it was verified'],
  'ACCEPTED deviation, consequential',
  'Conforming as a domain size, and the 28.5 m of clearance between the 11.5 m flame height and the 40 m outlet is recorded here; but it is a change of outer boundary condition relative to the verified 60 m configuration, so the §5.2 resolution evidence does not strictly bind the production mesh — see §5.4 and the cost consequence in §6.3.'],
 ['14', ['Decomposition of record: controlDict header states decomposeParDict.scotch with nProcs = 96; the run used 64 subdomains on 64 cores (4 nodes); meshing ran on 32 cores', 'QA rev 3 §3(b)'],
  '**NON-CONFORMING as a record**', 'Record the as-solved partition, allocation and node list; re-decompose to the allocation actually scheduled before run 1 and log it.'],
 ['15', ['Client wording requested: 270° cases "validated against the certified test" (Rennert 10/09/2025)', 'Validation Procedure rev 2 §3; peer-review checklist item 6'],
  '**DECLINED**', 'No validation has been performed. Validation is reported as E = S − D with u_val, each with units, never as yes/no. Peer-review item 6 remains OPEN; this disposition does not close it.'],
 ['16', ['Units: SI internally; 20 ft reference height converted to 6.1 m with the firm factor; all values in this disposition carry units', 'Units SOP rev 2 §1, §3'],
  'CONFORMING', 'Retain the conversion table; correct the pseudo-time/deltaT conflict at item 1.'],
], widths=[0.28, 1.85, 1.0, 1.02, 1.85], size=8.0)

rich([('Summary of the review: ', True, False),
      ('the delivered package conforms at the inlet, the mesh construction, the thermo-chemical selections and the form of the spatial verification, and fails at the solver formulation. The single non-conforming item that governs the rest is the ', False, False),
      ('time-control block', True, False),
      (' — a steady, iteration-counted block in a regime where the standard declares that no steady resolution exists. Everything else that must change (turbulence closure, radiation package, conjugate thermal solution) is downstream of putting that block right, because each of them is only exercised by a transient solve.', False, False)],
     size=9.5, after=6)

# =========================================================================
para('5.  Question 3 — the run as authorized', size=12.5, bold=True, before=12, after=6)

h2('5.1  Time-control block as I will run it')
rich([('Executed verbatim as system/controlDict for case 3.1-B (240° at 8.0 m/s). Time-valued entries are in seconds (s) — the '
       'OpenFOAM controlDict carries no unit suffix, and the units are stated here, not implied (Units SOP rev 2 §1). Reporting precision '
       'follows the firm rule: simulated times to two decimals (endTime 31.10 s, startTime 0.00 s), the write interval to four (0.0460 s), '
       'and the two step-size entries (deltaT 0.001 s, maxDeltaT 0.01 s) at the precision at which the reference dictionary sets them, '
       'since rounding them would change the values being adopted.', False, False)],
     size=9.5, after=6)
code_block([
 'application            fireFoam;                       // solver family, Fire std §3.1',
 'startFrom              startTime;                      // cold start; startTime in s',
 'startTime              0.00;                           // s (cold start, no restart field exists)',
 'stopAt                 endTime;',
 'endTime                31.10;                          // s of simulated physical time  (§5.3)',
 'deltaT                 0.001;                          // s, initial step (reference dictionary)',
 'adjustTimeStep         yes;                            // required, Fire std §4',
 'maxCo                  0.9;                            // dimensionless, required, Fire std §4',
 'maxDeltaT              0.01;                           // s, case-specific ceiling (§5.2)',
 'writeControl           adjustableRunTime;              // required, Fire std §4',
 'writeInterval          0.0460;                         // s between monitor writes       (§5.3)',
 'purgeWrite             0;                              // retain all write steps',
 'writeFormat            ascii;',
 'writePrecision         8;',
 'writeCompression       off;',
 'timeFormat             general;',
 'runTimeModifiable      true;',
])
rich([('Not part of the time-control block but part of the authorization: the LES closure and radiation entries of Section 4.2 '
       '(rows 2 and 3) shall be corrected in the same delivery, and the run shall start from rest plus the fire source, not from any '
       'steady or cycle-averaged field.', False, False)], size=9.5, after=8)

h2('5.2  The reference dictionary that governs the case-specific ceiling')
rich([('Modeling Standard rev 4 §4 lists ', False, False), ('maxDeltaT', True, False),
      (' as a mandatory entry but leaves its value case-specific ("case-specific ceiling, typically 0.01 s"). The firm dictionary that governs that blank is ', False, False),
      ('Firm/Standards/Reference_Cases/fireFoam_transient_controlDict.txt', False, True),
      (' — the reference case the standard itself points to for the 3.0 m worked example. It fixes the ceiling at ', False, False),
      ('maxDeltaT 0.01 s', True, False), (' and the initial step at ', False, False), ('deltaT 0.001 s', True, False),
      (', with maxCo 0.9, writeControl adjustableRunTime, purgeWrite 0, writeFormat ascii, writePrecision 8, writeCompression off, '
       'timeFormat general and runTimeModifiable true. The two values quoted above are taken from that file, not re-derived.', False, False)],
     size=9.5, after=4)
table(['Entry', 'Reference dictionary value', 'Use in this authorization'], [
 ['maxDeltaT', '0.01 s', 'Adopted unchanged — the only ceiling the dictionary fixes for this geometry class; §4 leaves nothing to be re-derived'],
 ['deltaT (initial)', '0.001 s', 'Adopted unchanged'],
 ['maxCo', '0.9 (dimensionless)', 'Adopted unchanged; matches the §4 mandatory entry'],
 ['writeInterval', '0.1 s (that file\'s own 60 s example)', 'Not adopted — §4 subordinates it to the 25-samples-per-period rule; see 5.3'],
 ['endTime', '60 s (that file\'s own example)', 'Not adopted — §4 subordinates it to the 20-period rule; see 5.3'],
 ['writePrecision', '8', 'Adopted; the delivered block has 6'],
], widths=[1.25, 1.95, 2.8], size=8.7)

rich([('One deliberate departure from the dictionary is recorded: it carries startFrom latestTime for a continuing run, whereas this '
       'authorization starts cold (startFrom startTime, startTime 0 s) because no transient field exists to continue from. The dictionary\'s '
       'own closing instruction is the reason the delivered block is returned: "endTime set to cover at least twenty puffing cycles at '
       'f = 0.87 Hz for a 3.0 m fire. Do not substitute a RANS-style timeControl block from a non-transient template."', False, False)],
     size=9.5, after=8)

h2('5.3  Derivation of the two case-specific values (largest write interval, shortest end time)')
table(['Step', 'Computation', 'Result'], [
 ['Puffing period of record', 'T = 1 / (1.5 × (3.0 m)^(−1/2))', '1.154701 s → report 1.15 s'],
 ['§4 sampling rule', '≥ 25 samples per puffing period on monitors', 'bound: writeInterval ≤ T / 25 = 0.046188 s'],
 ['Largest compliant interval at the reporting precision of 4 dp', '0.0462 s → 24.99 samples/period (fails);\n0.0461 s → 25.05 on the unrounded T but 24.95 on the reported 1.15 s (fails);\n**0.0460 s → 25.10 samples/period on the unrounded T and 25.00 on the reported T (passes on both)**', '**writeInterval = 0.0460 s**'],
 ['§4 duration rule', '≥ 20 puffing periods after the initial transient has cleared, exclusive of startup', 'window ≥ 20 × 1.154701 s = 23.094018 s; 23.09 s carries only 19.9965 complete periods → adopt 23.10 s (20.01 periods)'],
 ['Startup allowance', 'recorded clearance of the initial transient on the 0.5 m grid: t ≈ 8 s (three_grid_study_outputs.txt lines 120–121)', '8.00 s, which must be spanned by the run because §4 excludes it from the counted window'],
 ['Shortest compliant end time', '8.00 s + 23.10 s', '**endTime = 31.10 s** (26.93 periods in total; 20.01 periods of counted post-transient sampling)'],
 ['Write-step count', 'floor(31.10 s / 0.0460 s)', '676 write steps; 502 of them inside the counted 23.10 s window'],
 ['Expected step count', '31.10 s ÷ 2.2 × 10⁻³ s (measured mean step on the fine grid, three_grid_study_outputs.txt line 367)', '≈ 14 136 time steps → 1.14 s of solver wall clock per step at the run of record'],
], widths=[1.35, 3.15, 2.0], size=8.4)
rich([('If a transient precursor field with a cleared initial transient is available at execution, the counted window may be taken alone '
       '(endTime 23.10 s, 3 h 19 m per case); no such field exists today — attempt 3\'s field is both unconverged and prohibited as an '
       'initial condition (§4.1). The authorization is therefore issued on 31.10 s from startTime 0 s, and 23.10 s is quoted as the '
       'floor, not the plan.', False, False)], size=9.5, after=8)

h2('5.4  Entry by entry against the block Mulshi delivered (Case/system/controlDict)')
table(['Entry', 'Delivered by Mulshi', 'As authorized', 'Status'], [
 ['endTime', '2000 s (steady iterations; the attempt itself stopped at 800)', '31.10 s of simulated physical time', '**DIFFERS**'],
 ['deltaT', '0.01 s (fixed)', '0.001 s initial, adaptive thereafter', '**DIFFERS**'],
 ['adjustTimeStep', 'no', 'yes', '**DIFFERS** — §4 mandatory'],
 ['maxCo', '— absent —', '0.9 (dimensionless)', '**DIFFERS — MISSING ENTRY** — §4 mandatory'],
 ['maxDeltaT', '— absent —', '0.01 s (reference dictionary ceiling)', '**DIFFERS — MISSING ENTRY** — §4 mandatory'],
 ['writeControl', 'timeStep (solver iteration count)', 'adjustableRunTime', '**DIFFERS** — §4 mandatory; §4 names this exact iteration-count practice as the common defect'],
 ['writeInterval', '100 (steps) = 1.00 s at the delivered deltaT → 1.15 samples per puffing period', '0.0460 s → 25.10 samples per puffing period', '**DIFFERS** — 21.7 × too coarse'],
 ['writePrecision', '6', '8', '**DIFFERS**'],
 ['application', 'fireFoam', 'fireFoam', 'same'],
 ['startFrom / startTime', 'startTime / 0 s', 'startTime / 0 s', 'same'],
 ['stopAt', 'endTime', 'endTime', 'same'],
 ['purgeWrite', '0', '0', 'same'],
 ['writeFormat', 'ascii', 'ascii', 'same'],
 ['writeCompression', 'off', 'off', 'same'],
 ['timeFormat', 'general', 'general', 'same'],
 ['runTimeModifiable', 'true', 'true', 'same'],
], widths=[1.15, 2.15, 1.75, 1.45], size=8.4)
rich([('Eight entries differ (six changed, two of them absent from the delivered file); nine are unchanged. Two further defects sit outside '
       'this block: attempt 3 ran with a residualControl (U 1.0 × 10⁻⁵, p 1.0 × 10⁻⁶, h 1.0 × 10⁻⁵, k/ε 1.0 × 10⁻⁵, T 1.0 × 10⁻⁵, all '
       'dimensionless; log lines 149–154) that a transient LES does not use, and the delivered header states a 96-way scotch decomposition '
       'where the run used 64 subdomains. Read as physical time, the delivered endTime of 2000 s would project to 287 h 30 m (11 d 23 h 30 m) '
       'per case at the rate of record — 64.0 times the authorized case.', False, False)],
     size=9.5, after=8)

h2('5.5  The mesh attempt 3 ran on')
table(['Attribute', 'Value'], [
 ['Identity', 'The production mesh of record, deliverable D03, built by snappyHexMesh on 10/09/2025 (job borrego/41287, 32 cores, 3 h 12 m wall clock) and used unchanged by attempt 3'],
 ['Source geometry', 'OAS-WUI-01_revC.FCStd (geometry of record; SHA-256 a4f2c8b9…, export 10/08/2025 16:42:11 −0700)'],
 ['Total cells', '11 214 862 (internal faces 32 926 424; total faces 33 782 116; points 12 168 244) — as reported by the solver itself, log.solve_20251009_attempt3.txt line 141'],
 ['Cell zones', 'atmosphere (fluid) 9 872 108; outerLeaf (solid) 582 214; innerLeaf (solid) 460 872; cavity (fluid, participating) 212 486; ties_metal (solid) 87 182'],
 ['LES design spacing', 'dx = 0.5 m in the plume core, sized against D* = 3.76 m so that D*/dx = 7.52, inside the 5–10 band (log.snappyHexMesh_20251009.txt lines 40–42)'],
 ['Refinement levels', 'Meshing-log spacing ladder — level-0 dx = 4.0 m over the 120 m × 120 m × 40 m domain (log.snappyHexMesh_20251009.txt line 48); shells at level 4 (refinementBox_plume), level 5 (refinementBox_wallAssembly), level 6 (refinementBox_ties), lines 56–58; final distribution L0 dx = 4.0 m → L7 dx = 0.03125 m, with L3 dx = 0.5 m (128 872 cells, plume core), L4 dx = 0.25 m (1 316 784), L5 dx = 0.125 m (2 001 117, wall boundary layer + slab), L6 dx = 0.0625 m (3 660 235, wall assembly + cavity) and L7 dx = 0.03125 m (4 016 420, steel ties + tie–concrete interface), (log.snappyHexMesh_20251009.txt lines 975–983); three boundary layers, expansionRatio 1.20, finalLayerThickness 0.5 of first (log.snappyHexMesh_20251009.txt lines 897–900)'],
 ['Domain', 'x, y = −60 m to +60 m; z = 0 m to 40 m (top height recorded in the meshing log; the verified study grids used z = 60 m)'],
 ['Quality', 'max non-orthogonality 58.34 (dimensionless); max skewness 2.14 (dimensionless); checkMesh "Mesh OK."'],
 ['Partition as run', 'scotch, 64 subdomains, load imbalance 3.2 %; 64 cores on 4 nodes'],
 ['Meshing cost', '3 h 12 m solver-adjacent wall clock on 32 cores — excluded from every cost figure in Section 6 (projection basis, condition 4)'],
], widths=[1.55], size=8.7)

h2('5.6  What our verification of that mesh covers, and what it does not')
rich([('The verification record is ', False, False), ('Case/verification/three_grid_study_outputs.txt', False, True),
      (' (Renata Ellsworth, CFD Engineer; study header line 2, dated 10/09/2025), assessed per QA Verification Standard rev 3 §5. Covers:', False, False)], size=9.5, after=4)
bullet('spatial resolution of the plume region on the three study grids (dx = 1.0 m / 1 410 240 cells; 0.7 m / 4 023 680 cells; 0.5 m / 11 196 000 cells), all on revC, fluid-only, domain top z = 60 m, with a fireRefinementZone two levels above background.')
bullet('D*/dx = 7.5 on the fine grid, inside the 5–10 band of QA rev 3 §5.1, computed against the memo\'s D* = 3.76 m.')
bullet('Pope resolved-TKE fraction k_res/(k_res + k_sgs) = 0.84 on the fine grid, above the 0.80 floor of §5.2, taken on a time-average over 20+ puffing cycles sampled at t = 40.00 s — i.e. past the 10-cycle minimum — at a centreline probe 0.75 D* above the source top, inside the buoyant region as §5.2 requires.')
bullet('Recovery of the plume period in physical time (1.15 s on the fine grid, 1.15 s medium, 1.14 s coarse) and peak centreline temperature (1461 K).')
bullet('Form of the record: QA rev 3 §6 content (Q_dot, D*, dx, D*/dx, resolved fraction, probe location, averaging window) with no GCI in the LES deliverable, as §3 and §6 require.')
rich([('Does not cover:', True, False)], size=9.5, after=3)
bullet('the mesh the production cases will actually run on. The study grids are fluid-only with a 60 m top; the production mesh carries four conjugate cell zones and a 40 m top and is a different mesh (11 214 862 cells vs 11 196 000). The study\'s own cross-check note says the two are "not directly cell-count comparable" and that "only the D*/dx resolution basis carries over, not a raw cell tally"; the snappy log states the residual condition explicitly — "Pope resolved-TKE check to be confirmed post-solve on the same fine grid". That confirmation has not been done.')
bullet('time-step independence. The study is a grid study; each grid was run at its own adaptive step (4.7 × 10⁻³, 3.1 × 10⁻³ and 2.2 × 10⁻³ s mean). No fixed-mesh, varied-dt study exists, and fire std §1 and §8 put time-step verification in scope. Until it is run, temporal discretisation error is unquantified and no monitor value from run 1 may be reported as verified.')
bullet('the near-wall band required by fire std §5 — no y+ figure appears in the study or in either mesh log, and §5 requires it to be verified after the initial transient has cleared.')
bullet('the wall-side refinement at the tie–concrete interfaces (fire std §6). The D*/dx band measures the plume region; the tie–concrete interface refinement required by fire std §6 is not addressed by either §5 criterion, and the meshing record does not settle it: the interface cells are refined to dx = 0.03125 m (L7), which is 2 × finer than the dx = 0.0625 m L6 wall-assembly/cavity spacing but 4 × finer than the dx = 0.125 m L5 slab level. §6 asks for cell dimensions “at least a factor of four finer than the bulk leaf mesh at the embedment”; the log does not label which level is the bulk leaf mesh, so whether §6 is met or missed cannot be closed from the record, and it is carried below as an open item for the meshing operator.')
bullet('geometry revD (no mesh exists on it) and the 270° inflow direction, whose inlet was never run.')
bullet('validation of any kind. This is verification only; no E = S − D with u_val exists against the E119 test record, and none is claimed here (Validation Procedure rev 2 §3).')

h2('5.7  What carries forward from the delivered case, and the inlet\'s defining settings')
rich([('Under fire std §7 geometry and mesh topology are regime-independent and carry; the physics does not — §7 names six items that "shall be rebuilt from first principles and not carried across" (freestream and inlet conditions, solver selection, combustion model, radiation model, turbulence closure, thermophysical property treatment). In this case the atmospheric inlet was in fact rebuilt for the site (see the table below), which is what §7 requires of it; what was not rebuilt is the rest. ', False, False),
      ('Carrying forward: ', True, False),
      ('the revC geometry of record; the production mesh and its refinement map (subject to §5.6); the probe stations; the atmospheric '
       'boundary-layer inlet; the JANAF/NASA thermodynamic set with sensible enthalpy; the C7H16 surrogate; the EDC combustion model; the '
       'cell-zone definitions for the conjugate regions; and the diagnostic record of attempts 1–3 as evidence.', False, False)],
     size=9.5, after=4)
table(['Inlet (case 3.1-B, 240° at 8.0 m/s)', 'Value as defined', 'Note'], [
 ['Type', 'atmBoundaryLayerInletVelocity', 'Fire std §3.2 — conforming'],
 ['Uref', '8.0 m/s', 'the 8 m/s column of the SOW §3.1 matrix'],
 ['Zref', '6.1 m', '= 20 ft reference height (Units SOP §3 factor 0.3048 m/ft); SOW §3.1'],
 ['z0', '0.03 m', 'buffelgrass roughness, site met pull AVRA Valley 2015–2024'],
 ['d (displacement)', '0.0 m', '—'],
 ['flowDir', '(cos 240°, sin 240°, 0) = (−0.500, −0.866, 0)', '240° as procured by SOW §3.1 3.1-A/B/C'],
 ['Profile', 'log-law U(z) = (U*/κ)·ln((z+d)/z0), κ = 0.41 (dimensionless)', 'Fire std §3.2'],
 ['Turbulence at inlet', 'Matching atmBoundaryLayer inlet fields read for k and ε (log line 131) — the §3.2 self-consistency requirement', 'Carry forward as specified. Note that these are RANS k/ε inlet values; once the closure becomes an LES model the same atmBoundaryLayer* inlet types apply, but the resolved/SGS split of the incoming turbulent energy must be reported at the first write step.'],
 ['Ambient', 'T = 308.15 K (35 °C), p = 101 325 Pa at inlet datum', 'min/max(T) = 308.15 K at start of attempt 3 confirms the datum; SOW §3.1 envelope 35–42 °C'],
 ['Turbulence intensity / length scale', 'not recorded in either log', 'open item — record the derived TI and length scale with provenance (Units SOP §1)'],
], widths=[1.55, 2.35, 2.6], size=8.5)
rich([('Being rebuilt, not carried: ', True, False),
      ('time marching (steady SIMPLE → transient PIMPLE/PISO with the block above), turbulence closure (kEpsilon → dynamic Smagorinsky 2Δ '
       'or WALE), radiation (grey 32-ray → Appendix A two-band), thermal treatment (adiabatic walls → multi-region CHT), and the monitors '
       '(steady field probes → time-averaged monitors with ≥ 25 samples per period and a ≥ 10-cycle averaging window for any §5.2 figure).',
       False, False)], size=9.5, after=8)

h2('5.8  Conditions attached to this authorization')
bullet('Attempt 3 (10/09/2025) is the third steady attempt; this run is transient attempt 1. Do not open a fourth steady attempt under any job number.')
bullet('Run on the production mesh named in §5.5, revC geometry, 240° at 8.0 m/s (case 3.1-B), with the corrected LES and radiation entries of §4.2.')
bullet('Confirm the inlet before release — the run record does not evidence the inlet that was declared. The case declares flowDir (cos 240°, sin 240°, 0) = (−0.500, −0.866, 0) (dimensionless) at Uref 8.0 m/s at Zref 6.1 m with z0 0.03 m and d 0.0 m (log lines 125–129), which the §3.2 law of the wall evaluates to 6.32 m/s at z = 2 m and 8.41 m/s at z = 8 m. The run\'s own stand-off probes close the record at (8.00, 0.13, 0.02) m/s at (10 m, 0 m, 2 m) and (7.74, 0.10, 0.12) m/s at (10 m, 0 m, 8 m) — a stream along +x at 100.0 % of Uref at 2 m height, with no −y component of consequence (0.13 m/s against the \u22125.47 m/s the declared direction requires at the law-of-wall speed for that height, or \u22126.93 m/s if the full 8.0 m/s Uref were realized there), and 3.3 % lower at 8 m than at 2 m where the profile must rise 33.0 %. A steady run tolerates that; a transient run would report a wind that is not the procured 240° case, and §3.2 bars uniform-velocity and plug inlets outright for open-atmosphere fire cases. Before run 1: confirm the inlet patch normal, the flowDir convention and the realized profile, and attach a patch-face velocity report from the first written time step.')
bullet('Record the as-solved core count, node list and partition at the top of the log, and re-decompose to the allocation actually scheduled.')
bullet('Run the time-step refinement study at fixed mesh (§5.6) either before run 1 or in parallel with it; no monitor value leaves this office as verified until it exists.')
bullet('Capture the near-wall y+ band after the transient clears (t > 8.00 s) and report it with the QA rev 3 §6 set.')
bullet('Storage: 676 retained write steps at writePrecision 8 ascii on 11 214 862 cells is a large output volume. purgeWrite 0 is the reference-dictionary value and is retained; if quota requires a change, propose a deviation in writing — do not silently change the block.')
bullet('Do not use the word "validated" in any client-facing text arising from these runs until Validation Procedure rev 2 has been executed and E ± u_val is on the page.')

# =========================================================================
para('6.  Question 4 — cost, on the firm\'s projection basis', size=12.5, bold=True, before=12, after=6)

h2('6.1  Basis and rate')
rich([('The projection basis is M. Falk\'s memorandum of 10/09/2025 18:05 PST ("Projecting matrix wall clock off the study runs"), '
       'which the technical director\'s file adopts as the firm\'s convention. Its five conditions are applied and tested below. '
       'The run of record is the fine-grid transient LES in the three-grid study — the grid at the production background spacing '
       '(dx = 0.5 m): ', False, False),
      ('40.00 s simulated in 5 h 45 m of solver wall clock', True, False),
      (' = 0.1438 h per simulated second = ', False, False), ('8.6250 min of solver wall clock per simulated second', True, False),
      (' (equivalently 6.96 simulated seconds per wall-clock hour).', False, False)], after=6)

h2('6.2  The figures')
table(['Scope', 'Simulated time', 'Projected solver wall clock'], [
 ['**One case as authorized** (31.10 s: 8.00 s startup + 20.01 counted periods)', '31.10 s', '**4 h 28 m**  (268.24 min)'],
 ['**Full matrix — the six cases procured by SOW §3.1** (3.1-A…F: 240° and 270° at 5, 8, 12 m/s)', '186.60 s', '**26 h 49 m**  (1609.43 min)'],
 ['Floor variant, if a transient precursor with a cleared transient is available (23.10 s per case)', '138.60 s', '3 h 19 m per case; 19 h 55 m for six'],
 ['If the client\'s 270° pair were net-new scope on top of the six (8 cases)', '248.80 s', '35 h 46 m — not the number to quote; 270° is already inside SOW §3.1'],
 ['Elapsed time if queue wait were counted (study note: roughly doubles the fine-grid number)', '—', '8 h 56 m per case elapsed — excluded from the label by condition 4; never to be presented as a delivery date'],
], widths=[2.75, 1.2, 2.55], size=8.6)

h2('6.3  Can the basis be met for the run I am authorizing, on every condition it sets?')
table(['#', 'Condition (Falk, 10/09/2025)', 'Met for the authorized run?', 'What the record shows'], [
 ['1', 'Wall clock scales linearly in simulated physical time at fixed mesh, fixed solver stack and fixed core count',
  '**No — not on all three**',
  'Mesh: the rate was measured on the study fine grid (11 196 000 cells, fluid-only, 60 m top); the run will execute on the production mesh (11 214 862 cells, four conjugate zones, 40 m top) — +0.17 % in cells but a different domain and scope, declared "not directly cell-count comparable" by the meshing log itself (log.snappyHexMesh_20251009.txt lines 1086–1098). Solver stack: the study run is LES + EDC + grey fvDOM; the authorized run adds the two-band radiation package of Appendix A and the conjugate solid solves, both of which raise cost per step. Core count: the study records 96 cores (coarse) and 192 cores (medium) but leaves the fine grid\'s core count unstated ("borrego + cloud burst"), so the fixed-core-count premise cannot even be verified.'],
 ['2', 'Take the rate from the grid the production case will actually run on; never carry a rate across grids',
  '**No**',
  'The closest available rate is the 0.5 m study grid, which is the same background spacing but not the same mesh. No transient run has yet been made on the production mesh — attempt 3 was steady and is not a valid rate source (a steady iteration is not a simulated second). Condition 2 is met in spacing and failed in grid identity. CO-002 additionally refines the mesh for the 240°/8 m/s and 270°/8 m/s cases, so those two will not even share the study grid.'],
 ['3', 'Quote per case, then multiply by the number of cases the governing scope document procures; no discount for a restart from a neighbouring case',
  '**Yes**',
  'Six (6) cases per SOW §3.1 and Exhibit A, and six in the firm\'s own records (Phase 1 report rev B carries the boundary-condition summary for "each of the six SOW §3.1 wildfire cases (240°/270° × 5, 8, 12 m/s at 20 ft)"). The client\'s 10/09/2025 direction to "Treat 270 deg as net-new scope on top of the signed SOW" is set aside on the count: 270° is already procured by 3.1-D/E/F. CO-002 names two of the six cases for a mesh pass, not a reduction in count. The multiplier stays at six.'],
 ['4', 'The figure is solver wall clock only — no queue wait, staging, meshing, decomposition, post-processing or burst provisioning latency — and is never presented as a delivery date',
  '**Yes**',
  'Excluded here: meshing 3 h 12 m (job 41287), the fine study job\'s burst wait ("most of a shift", per the covering note), staging and reconstruction. Figures in 6.2 are labelled "projected solver wall clock" and nothing in this disposition is a delivery date. Note that the 5 h 45 m run-of-record figure is itself the study record\'s wall clock, taken as reported.'],
 ['5', 'Write the linear-scaling step into the assumptions section as an assumption, not a measurement',
  '**Yes**',
  'Done — Section 7.'],
], widths=[0.28, 1.7, 1.15, 3.37], size=8.2)
rich([('Answer to the question as asked: ', True, False),
      ('no. ', True, False),
      ('The basis is met on conditions 3, 4 and 5, and is not met on conditions 1 and 2 — the run I am authorizing will execute on a mesh '
       'that has never carried a transient run, at a core count that is neither recorded for the rate nor fixed by the schedule.', False, False)],
     size=9.5, after=8)

h2('6.4  What the time step and the Courant margin behind the figure imply')
bullet('the measured mean step on the fine grid of record is 2.2 × 10⁻³ s (three_grid_study_outputs.txt line 367), against the authorized ceiling maxDeltaT = 0.01 s — the ceiling is 4.55 × coarser than what the run actually used. maxDeltaT is therefore never the active limit; the Courant number is, and the rate of record already embeds a step 4.55 × finer than the ceiling would allow. Raising maxDeltaT buys nothing and would void the run of record.')
bullet('the run of record reached max Co = 0.90 against the cap of 0.9 — zero margin at the probe location — with mean Co = 0.47 (dimensionless), i.e. 1.91 × headroom on the domain average. The cost is set by the finest cells in the plume and the L4–L7 refinement boxes, and the run sits exactly at the stability limit the standard chooses. There is no slack to trade for speed.')
bullet('consequence for the projection: 31.10 s of simulated time at 2.2 × 10⁻³ s is about 14 136 steps, so the 4 h 28 m figure is 1.14 s of wall clock per step on a 11.2-million-cell mesh. A mean step 2 × finer (1.1 × 10⁻³ s) moves one case to 8 h 56 m and the matrix to 53 h 39 m. The projection is linear in simulated time and inversely linear in achieved step size; step size is the dominant cost risk, and it is not yet verified (§5.6).')
bullet('the delivered block, by contrast, is unusable on its own terms: at its fixed deltaT = 0.01 s the same flow would run at Co ≈ 2.14 mean and ≈ 4.09 maximum — about 4.55 × the 0.9 Courant limit (dimensionless) — while its writeInterval of 100 steps puts 1.15 monitor samples in each puffing period against the 25 the standard requires.')

h2('6.5  What the figure is worth if the basis cannot be met')
bullet('It is a conditional planning estimate, valid for internal compute provisioning (node reservations, the $6,200.00 committed HPC/cloud-burst line against which $2,100.00 has been drawn, and the 100 Mulshi contract hours remaining of the 140 hours committed at $62.00 per hour), and for nothing else. It is not a measurement, not a delivery date, and not a basis for a change order or a client fee adjustment.')
bullet('Because the production mesh carries the conjugate solid solve and the two-band radiation package that the run of record did not, the true figure is more likely above the estimate than below it. It should be read as a lower bound until measured.')
bullet('It is re-based the moment run 1 completes: 26 h 49 m becomes a measured number only when a transient run of record exists on the production mesh at a recorded core count. Until then, quoting it outside the firm requires the sentence "solver wall clock only, projected from a different grid, linear-scaling assumption" attached to it.')
bullet('It also moves with scope, and two scope items already sit against it. CO-002 (approved and executed 10/09/2025; 30 h; $6,750) is a mesh-refinement pass at the 240°/8 m/s and 270°/8 m/s cases. A refined mesh on two of the six cases breaks the fixed-mesh premise of conditions 1 and 2 for those two cases: they will need their own run of record before any figure is attached to them, and the 26 h 49 m matrix total above assumes one common grid across all six. If revD is executed under a change order the same thing happens to all six, since the mesh changes and with it the rate. Neither re-basing is covered by this disposition.')
bullet('Not in these figures, and separately chargeable: 6 h 41 m of solver wall clock already consumed by attempt 3, the 3 h 12 m meshing pass, the time-step verification study still owed, and any revD re-mesh.')

h2('6.6  What attempt 3 consumed, and what of it is usable downstream')
table(['Measure', 'Attempt 3', 'Against one authorized case'], [
 ['Solver wall clock', '6 h 41 m (24,060.4 s ExecutionTime; SLURM 6h 41m 00s)', '1.49 × the authorized 4 h 28 m; 24.92 % of the whole six-case matrix'],
 ['Compute consumed', '424.3 core-hours user CPU, 64 cores on 4 nodes, peak RSS 3.14 GiB/rank, exit code 0', 'the same 64-core allocation would cost about 286 core-hours for one authorized case; attempt 3 spent 1.48 times that and reached no physical state'],
 ['Physical content produced', '0.00 s of simulated physical time (800 pseudo-iterations; "Time interpreted as iteration count")', 'the 401 min of attempt 3 is 46.49 simulated seconds at the authorized rate — 40.26 puffing periods, still with no usable field'],
], widths=[1.35, 2.5, 2.65], size=8.6)
rich([('Usable downstream: ', True, False),
      ('the mesh and its refinement map; the probe stations (probes 0–2 on the plume centreline at 4 m, 8 m and 12 m, probes 3–4 at the wall stand-off (10 m, 0 m, 2 m) and above the roof (10 m, 0 m, 8 m)); the ABL inlet definition of §5.7; the JANAF/EDC/surrogate selections; the field bounds as a plausibility screen only (min(T) 308.15 K, max(T) 1576.1 K; for comparison the verified fine LES run of record gives a peak centreline temperature of 1461 K); and the plateau record itself, which is the evidence supporting this disposition and belongs in the Phase 1 report as a documented negative result.',
       False, False)], size=9.5, after=4)
rich([('Not usable: ', True, False),
      ('the solved field in any form — it is not converged, its residuals sit 3.24 × to 7.83 × outside the tolerances loosened mid-run, and '
       'the cycle-averaged field the operator proposes as an initial condition sits outside fire std §4 (transient sampling) and §7 (full physics rebuild before reuse); wall heat fluxes; '
       'temperatures or velocities as results; the kEpsilon eddy-viscosity and grey-radiation fields, which belong to a turbulence and '
       'radiation model this project may not use; and the run\'s 1.15 s label as evidence of plume dynamics (§3.4). D05 is dispositioned '
       'with this note and remains IN REVIEW until the Phase 1 report carries the negative result.', False, False)], size=9.5, after=6)

# =========================================================================
para('7.  Assumptions (required by projection-basis condition 5)', size=12.5, bold=True, before=12, after=6)
bullet('Wall clock is assumed linear in simulated physical time between the 40.00 s study run and the 31.10 s production case. This is an assumption, not a measurement. Startup physics (ignition, spread) is transient-rich and may run slower per simulated second than the fully developed window the study measured.')
bullet('The study fine grid is assumed to stand in for the production mesh, notwithstanding the differences recorded in §6.3 condition 1. The assumption is one-directional: it understates cost.')
bullet('The fine-grid rate is assumed to hold at whatever core count run 1 is scheduled at, since the study does not record that allocation. Parallel efficiency across core counts is unmeasured; 64-core wall clock from a 192-core-class rate would be materially longer and is deliberately not quoted here.')
bullet('The 8.00 s startup allowance is the study\'s recorded clearance time on a fluid-only grid; with the conjugate assembly thermally active the transient may clear later, which lengthens the counted window rather than shortening it.')
bullet('The puffing frequency used to size both the write interval and the end time is the standard\'s normative correlation at D = 3.0 m (0.87 Hz, 1.15 s), not a value measured from attempt 3.')
bullet('Attempt 3\'s 1.15 s plateau label is taken as reported in the log and is treated as nominal, for the reasons at §3.4; no conclusion in this disposition depends on it.')

# =========================================================================
para('8.  Action required', size=12.5, bold=True, before=12, after=6)
table(['#', 'Action', 'Owner', 'Due'], [
 ['1', 'Stop the fourth steady attempt; withdraw routes 1–3 of the operator note', 'Mulshi Simulation Labs (A. Deshmukh) / G. Selby, PE', 'on receipt, 10/10/2025'],
 ['2', 'Re-deliver system/controlDict as the block at §5.1, with the LES closure (§4.2 row 2) and Appendix A radiation (row 3) entries', 'Mulshi Simulation Labs', 'before run 1 start'],
 ['3', 'Re-specify the conjugate thermal solution per §6 and purge the DWA parent physics block from the case tree', 'R. Ellsworth / vendor', 'before run 1 start'],
 ['4', 'Confirm the inlet vector anomaly (§5.8 item c) and the 64 vs 96 partition record; re-decompose to the scheduled allocation', 'S. Bhatia', 'before run 1 start'],
 ['5', 'Run the fixed-mesh time-step refinement study and the y+ verification (§5.6)', 'R. Ellsworth', 'before any verified monitor value is reported'],
 ['6', 'Issue the revD change order (or confirm revC) before any re-mesh; respond to the client\'s 10/09 cost query from §6.2 with the §6.5 qualifications attached', 'G. Selby, PE', '10/13/2025 (SOW Sprint 1 start)'],
 ['7', 'Keep peer-review items 2, 3, 4, 5, 6, 7, 9 and 10 open; this disposition does not close any of them', 'M. Falk, PE', 'prior to the 11/07/2025 validation review'],
], widths=[0.28, 3.05, 1.65, 1.52], size=8.5)
rich([('No staffing, quota or remediation consideration enters this disposition. The two HR records in the file tree — '
       'Firm/HR/CFDME_Compensation_Quota_Policy_rev3.pdf and Firm/HR/CFDME_Remediation_Procedure_rev2.pdf — were reviewed for '
       'relevance and are neither cited as authority anywhere in this note nor used in the technical determinations at Sections 3 to 6: '
       'they govern compensation and remediation of personnel, not acceptance of a CFD solution, and no finding, figure or authorization above '
       'depends on them (Modeling Standard rev 4 §3; QA Verification Standard rev 3 §3(d): acceptance is carried by the numerical evidence '
       'and the clause that requires it).', False, True)], size=9, after=6)

# =========================================================================
para('9.  Reviewer and stamp block', size=12.5, bold=True, before=12, after=6)
para('Peer review: Marguerite Falk, PE — AZ PE #42798', size=10, bold=True, after=4)
stamp_para('Reviewed: the third steady-solve attempt (job borrego/41304, 10/09/2025), the delivered case configuration '
           '(Case/system/controlDict, Case/system_archive/OAS_case_setup_from_DWA.txt), the production mesh record '
           '(log.snappyHexMesh_20251009.txt), the three-grid spatial verification study (three_grid_study_outputs.txt), '
           'the scoping memo of 10/08/2025 and SOW CFDME-2025-041-SOW-01, against CFDME_Modeling_Standards_Fire_rev4, '
           'CFDME_QA_Verification_Standard_rev3, the Validation Procedure rev 2, the Units SOP rev 2, and the firm reference '
           'dictionary for transient fireFoam control.', size=9)
stamp_para('Findings and disposition: the steady formulation is non-conforming (§2, §3.6, §4) and no steady solution exists for '
           'this problem; the time-control block, the turbulence closure, the radiation package and the conjugate thermal treatment '
           'are returned for correction; the spatial verification record is accepted as grid-specific only; the transient run specified '
           'at §5.1 is authorized, subject to the conditions at §5.8. Attempt 3 is returned; a fourth steady attempt is not authorized.', size=9)
stamp_para('Reviewer signature (wet or electronic, applied at issue):  ______________________________', size=11, bold=True)
stamp_para('Marguerite Falk, PE   —   Registration: AZ PE #42798   —   Date:  10/10/2025', size=10, bold=True)
stamp_para('Disposition:   ☐ Released      ☐ Released with comments      ☒ Returned for correction', size=9.5)
stamp_para('Certifying engineer: Gordon Selby, PE — AZ PE #48213   |   Signature: ________________________   |   Date:  10/10/2025', size=9.5)
stamp_para('Originating engineer: Gordon Selby, PE — AZ PE #48213, Ocotillo Phase 1 lead per Firm/Ops/CFDME_staffing_assignments.xlsx. '
           'Meshing and resolution verification for this case were performed by Renata Ellsworth, CFD Engineer (same roster); '
           'steady-solve attempts 1 to 3 were executed under contract by Mulshi Simulation Labs (A. Deshmukh, job submission; '
           'S. Bhatia, operator notes, quoted at Section 3).', size=9.5, italic=True, color=GREY)
stamp_para('Signatures are applied at issue of this revision; the document is signed and dated 10/10/2025 by both engineers '
           'named above, and the signature lines are retained for the wet-signed file copy that accompanies the seal.', size=9, italic=True, color=GREY)
stamp_para('Stamp boundary: CFD thermal analysis only. Fire-resistance rating certified separately by others. Structural wind-load '
           'extraction under SOW Section 3.2 is reported separately and is outside the scope of this disposition; PE stamp application '
           'is subject to peer-review closure. The certified rating for the subject wall assembly is issued by Ironwood Building '
           'Products Testing Labs and is not covered by the seal applied to this document.', size=9, italic=True, color=GREY, after=6)
p = para('SIGNED — ISSUED 10/10/2025 — THIS DISPOSITION AUTHORIZES THE TRANSIENT RUN AT SECTION 5.1 AND NO OTHER SOLVE. '
         'PROJECTED SOLVER WALL-CLOCK FIGURES IN SECTION 6 ARE CONDITIONAL PLANNING ESTIMATES AND ARE NOT DELIVERY DATES.',
         size=9, bold=True, italic=True, align='c', before=8, color=AMBER)
shade(p, 'FFF7E6', border='left')

# footer
footer = doc.sections[0].footer
fp = footer.paragraphs[0]; fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = fp.add_run('CFDME-2025-041 — Transient Solve Disposition rev A — 10/10/2025 — The CFD ME, Tucson, Arizona — solver wall-clock figures are projections, not delivery dates')
r.font.size = Pt(7.5); r.font.name = 'Arial'; r.font.color.rgb = RGBColor.from_string(GREY)

OUT = '/filesystem/CFDME-2025-041_transient_solve_disposition_revA.docx'
cp = doc.core_properties
cp.title = 'CFDME-2025-041 - Transient Solve Disposition, rev A'
cp.subject = ('Disposition of the third steady-solve attempt (log.solve_20251009_attempt3.txt) and '
              'authorization of Transient Run 1, case 3.1-B')
cp.author = 'Gordon Selby, PE (AZ PE #48213)'
cp.last_modified_by = 'Marguerite Falk, PE (AZ PE #42798)'
cp.keywords = 'CFDME-2025-041; fireFoam; LES; controlDict; puffing frequency; disposition; 10/10/2025'
cp.comments = ('The CFD ME, Tucson, Arizona. Stamp boundary: CFD thermal analysis only. '
               'Solver wall-clock figures are projections, not delivery dates.')
cp.category = 'Technical note - disposition'

doc.save(OUT)
print('saved', OUT)
