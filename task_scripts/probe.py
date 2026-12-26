"""Read-only facts about saved deliverables, run by the harness in the task container.

Usage: python3 probe.py SINCE_EPOCH WORKDIR [--changed] [--strays START_EPOCH] [--require JSON_LIST]

Reports every deliverable-format file under WORKDIR changed after SINCE_EPOCH,
recursing into .zip archives, plus deliverable scripts newer than the outputs
beside them and the state of /tmp/checklist.md. --changed also skips files whose
content is the same as at the last --changed run. --strays flags
deliverable-format files written since START_EPOCH under STRAY_ROOTS but outside
WORKDIR and $HOME, which the graders never read. The first line is
`probe_time=<epoch>`; then `file_sanity_flags: N`, a count the harness acts
on, and last `hard_flags: N`, the part of it that blocks a final answer (E5).
--require lists deliverable paths the task names (relative to WORKDIR or
absolute); each one missing, empty or (with --strays) not written since
START_EPOCH is a hard flag. These are file and syntax sanity facts, NOT the grader: they do not
check drawing accuracy, connectivity or code rules. E4.1: every .ifc file has
its ISO-10303-21 framing checked as text and, where ifcopenshell is installed,
is validated; IFC files are measured the way standard IFC tools read them, in
the declared project unit, and overlaps over 2 mm count as flags.
Uses only the standard library, plus ifcopenshell, ezdxf or PyMuPDF when the
image has them. It writes only its hash record, /tmp/.probe_hashes.json.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import shutil
import sys
import time
import tempfile
import warnings
import zipfile
import xml.etree.ElementTree as ET

FORMATS = (".ifc", ".dxf", ".xlsx", ".xlsm", ".csv", ".pdf", ".docx", ".zip")
CHECKLIST = "/tmp/checklist.md"
HASHES = "/tmp/.probe_hashes.json"
# the only places --strays looks: where task files and stray deliverables can land, never system folders
STRAY_ROOTS = ("/app", "/filesystem", "/output", "/outputs", "/workspace", "/mnt", "/srv", "/home")
OUTPUT_DIRS = ("output", "submission", "deliverables")
# products that are not solids to clash: spaces enclose everything else
NOT_SOLIDS = ("IfcSpatialElement", "IfcOpeningElement", "IfcAnnotation", "IfcVirtualElement", "IfcGrid", "IfcPort")
NO_BODY_OK = NOT_SOLIDS[1:]  # E5: never need a body; spatial elements are judged apart (see no_body_products)
DEFECTS = []  # (kind, count) found while reporting
# E5: kinds that make a deliverable unreadable or absent for a grader; they block a final answer. Most
# ifcopenshell.validate errors are not among them (IFC models that scored 1.0 carried 2 to 44, mostly GlobalId
# format), only E5.2's attribute count, required-slot and positive-length checks on common entities.
# E5.2: formulas with no cached value are a warning, not a defect: a grader read the live formulas of an uncached
# workbook, and the hard flag made Kimi replace formulas with values.
HARD = ("IFC files with broken STEP framing", "IFC files that do not parse", "IFC with no measurable geometry", "IFC products with no tessellatable body", "IFC shapes assigned to no product",
        "empty files", "required deliverables missing",
        "IFC STEP statements that do not parse", "IFC geometry with wrong STEP types", "IFC entities that break the schema")
RECALC = ("RECALC: soffice is installed here, so store computed values with LibreOffice headless, e.g. `soffice"
          " --headless --calc --convert-to xlsx --outdir /tmp/recalc FILE.xlsx && cp /tmp/recalc/FILE.xlsx FILE.xlsx`,"
          " then rebuild any archive that holds it; keep the formulas either way.")
UNCACHED = ("warning (does not block): formulas with no cached value; keep the formulas live, never replace them"
            " with plain values to clear this")
SKIP_DIRS = {"__pycache__", ".git", ".venv", "node_modules", "work", "tmp", "scratch", ".apps_data"}
# functions Excel reads only with an _xlfn. or _xlpm. prefix in the file
MODERN = re.compile(r"(?<![._A-Z])(XLOOKUP|XMATCH|LET|LAMBDA|FILTER|UNIQUE|SORT|SORTBY|SEQUENCE|TEXTJOIN|IFS|SWITCH|MAXIFS|MINIFS|CONCAT)\(", re.I)
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


def xlsx(data: bytes) -> list[str]:
  out = []
  z = zipfile.ZipFile(io.BytesIO(data))
  names = [s.get("name") for s in ET.fromstring(z.read("xl/workbook.xml")).iter(f"{{{NS['m']}}}sheet")]
  sheets = sorted((n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)),
                  key=lambda n: int(re.findall(r"\d+", n)[-1]))
  for name, path in zip(names, sheets):
    root = ET.fromstring(z.read(path))
    rows = len(root.findall(".//m:row", NS))
    formulas = uncached = errors = 0
    modern = set()
    for c in root.iter(f"{{{NS['m']}}}c"):
      f, v = c.find("m:f", NS), c.find("m:v", NS)
      if c.get("t") == "e":
        errors += 1
      if f is not None:
        formulas += 1
        if v is None or v.text in (None, ""):
          uncached += 1
        modern.update(m.upper() for m in MODERN.findall(f.text or ""))
    if uncached:
      if UNCACHED not in out:
        out.append(UNCACHED)
      if RECALC not in out and (shutil.which("soffice") or shutil.which("libreoffice")):
        out.append(RECALC)
    if errors:
      DEFECTS.append(("spreadsheet error cells", errors))
    if modern:
      DEFECTS.append(("modern functions without a prefix", len(modern)))
    line = f"sheet {name!r}: {rows} rows, {formulas} formulas"
    if formulas:
      line += f", {uncached} with no cached value"
    line += f", {errors} error cells"
    if modern:
      line += f", modern functions without a prefix: {', '.join(sorted(modern))}"
    out.append(line)
  return out


def csv_facts(data: bytes) -> list[str]:
  rows = list(csv.reader(io.StringIO(data.decode("utf-8", "replace"))))
  empty = sum(1 for r in rows[1:] for v in r if not v.strip())
  return [f"{len(rows)} rows (incl. header), {len(rows[0]) if rows else 0} columns, {empty} empty cells"]


def docx(data: bytes) -> list[str]:
  xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8", "replace")
  text = re.sub(r"<[^>]+>", "", re.sub(r"</w:p>", "\n", xml))
  return [f"{xml.count('</w:p>')} paragraphs, {xml.count('<w:tbl>')} tables, {len(text.strip())} text characters"]


def pdf(path: str) -> list[str]:
  try:
    try:
      import pymupdf as fitz  # the current name; "fitz" prints a deprecation notice
    except ImportError:
      import fitz
    d = fitz.open(path)
    return [f"{d.page_count} pages, {sum(len(p.get_text()) for p in d)} text characters"]
  except ImportError:
    with open(path, "rb") as fh:
      head = fh.read(5)
    return [f"{'valid' if head == b'%PDF-' else 'NOT a PDF'} header; no PDF library to count pages"]


STEP_FRAME = (("ISO-10303-21;", r"\AISO-10303-21;"), ("HEADER;", r"^\s*HEADER;"),
              ("FILE_DESCRIPTION", r"^\s*FILE_DESCRIPTION\s*\("), ("FILE_NAME", r"^\s*FILE_NAME\s*\("),
              ("FILE_SCHEMA", r"^\s*FILE_SCHEMA\s*\("), ("ENDSEC; after the header", r"^\s*ENDSEC;"),
              ("DATA;", r"^\s*DATA;"), ("ENDSEC; after the data", r"^\s*ENDSEC;"),
              ("END-ISO-10303-21;", r"^\s*END-ISO-10303-21;"))


def step_framing(raw: bytes) -> list[str]:
  """Problems with the ISO-10303-21 framing of a STEP file, in file order; [] when it is sound."""
  problems = ["starts with a UTF-8 byte order mark"] if raw.startswith(b"\xef\xbb\xbf") else []
  text, at = raw.lstrip(b"\xef\xbb\xbf").decode("utf-8", "replace"), 0
  for name, pattern in STEP_FRAME:
    found = re.compile(pattern, re.M).search(text, at)
    if not found:
      problems.append(f"no {name}" + (" (it must follow the previous section)" if re.search(pattern, text, re.M) else ""))
      continue
    at = found.end()
  return problems


STEP_STRING = re.compile(r"'(?:[^']|'')*'")
STEP_INSTANCE = re.compile(r"\A#\d+\s*=\s*[A-Z][A-Z0-9_]*\s*\(", re.I)
REAL_COORDS = re.compile(r"\A#\d+\s*=\s*IFC(?:CARTESIANPOINTLIST[23]D|CARTESIANPOINT|DIRECTION)\s*\((.*)\)\Z", re.I | re.S)
INT_TOKEN = re.compile(r"(?<![\w.#+-])[+-]?\d+(?![\w.])")  # E5.2: not the exponent of 1.5E-16
INSTANCE_START = re.compile(r"\n(?=[ \t]*#\d+\s*=)")
INLINE_EXTRUSION = re.compile(r"\A#\d+\s*=\s*IFCEXTRUDEDAREASOLID\s*\([^,]*,[^,]*,\s*\(", re.I)
ENTITY_ARGS = re.compile(r"\A#\d+\s*=\s*([A-Z][A-Z0-9_]*)\s*\((.*)\)\Z", re.I | re.S)
STEP_REAL = re.compile(r"[+-]?\d+(?:\.\d*)?(?:[eE][+-]?\d+)?")
# E5.2: one STEP attribute value (strings blanked): $ * #id number '' .ENUM. (list) or TYPED(value)
STEP_VALUE = re.compile(r"\$|\*|#\d+|[+-]?\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|''|\.[A-Z_][A-Z0-9_]*\.|\(.*\)|[A-Z][A-Z0-9_]*\s*\(.*\)",
                        re.I | re.S)
# E5.2: geometry and representation entities only, per schema: ENTITY: (attribute count, required slots,
# IfcPositiveLengthMeasure slots), from ifcopenshell 0.8.4 schema_by_name; derived slots ('*') are not required.
# Spatial and rooted entities (IfcSite, IfcBuilding, ...) are left out: IFC models that scored 1.0 had
# IfcSite with 13 attributes and IfcBuilding with 13, which the readers accept.
# IFC4 ADD2 TC1 files also say FILE_SCHEMA(('IFC4')) and add a TagList to the point lists
TC1 = {"IFCCARTESIANPOINTLIST2D": 2, "IFCCARTESIANPOINTLIST3D": 2}
SCHEMA_RULES = {
    "IFC2X3": {
        "IFCARBITRARYCLOSEDPROFILEDEF": (3, (0, 2), ()), "IFCAXIS2PLACEMENT2D": (2, (0,), ()),
        "IFCAXIS2PLACEMENT3D": (3, (0,), ()), "IFCBOOLEANCLIPPINGRESULT": (3, (0, 1, 2), ()),
        "IFCCARTESIANPOINT": (1, (0,), ()), "IFCCARTESIANTRANSFORMATIONOPERATOR3D": (5, (2,), ()),
        "IFCCIRCLEPROFILEDEF": (4, (0, 2, 3), (3,)), "IFCCLOSEDSHELL": (1, (0,), ()), "IFCDIRECTION": (1, (0,), ()),
        "IFCEXTRUDEDAREASOLID": (4, (0, 1, 2, 3), (3,)), "IFCFACE": (1, (0,), ()), "IFCFACEBOUND": (2, (0, 1), ()),
        "IFCFACEOUTERBOUND": (2, (0, 1), ()), "IFCFACETEDBREP": (1, (0,), ()),
        "IFCGEOMETRICREPRESENTATIONCONTEXT": (6, (2, 4), ()),
        "IFCGEOMETRICREPRESENTATIONSUBCONTEXT": (10, (6, 8), ()), "IFCLOCALPLACEMENT": (2, (1,), ()),
        "IFCMAPPEDITEM": (2, (0, 1), ()), "IFCPOLYLINE": (1, (0,), ()), "IFCPOLYLOOP": (1, (0,), ()),
        "IFCPRODUCTDEFINITIONSHAPE": (3, (2,), ()), "IFCRECTANGLEPROFILEDEF": (5, (0, 2, 3, 4), (3, 4)),
        "IFCREPRESENTATIONMAP": (2, (0, 1), ()), "IFCSHAPEREPRESENTATION": (4, (0, 3), ()),
        "IFCSIUNIT": (4, (1, 3), ()), "IFCSWEPTDISKSOLID": (5, (0, 1, 3, 4), (1, 2)),
        "IFCUNITASSIGNMENT": (1, (0,), ()),
    },
    "IFC4": {
        "IFCARBITRARYCLOSEDPROFILEDEF": (3, (0, 2), ()), "IFCAXIS2PLACEMENT2D": (2, (0,), ()),
        "IFCAXIS2PLACEMENT3D": (3, (0,), ()), "IFCBOOLEANCLIPPINGRESULT": (3, (0, 1, 2), ()),
        "IFCCARTESIANPOINT": (1, (0,), ()), "IFCCARTESIANPOINTLIST2D": (1, (0,), ()),
        "IFCCARTESIANPOINTLIST3D": (1, (0,), ()), "IFCCARTESIANTRANSFORMATIONOPERATOR3D": (5, (2,), ()),
        "IFCCIRCLEPROFILEDEF": (4, (0, 3), (3,)), "IFCCLOSEDSHELL": (1, (0,), ()), "IFCDIRECTION": (1, (0,), ()),
        "IFCEXTRUDEDAREASOLID": (4, (0, 2, 3), (3,)), "IFCFACE": (1, (0,), ()), "IFCFACEBOUND": (2, (0, 1), ()),
        "IFCFACEOUTERBOUND": (2, (0, 1), ()), "IFCFACETEDBREP": (1, (0,), ()),
        "IFCGEOMETRICREPRESENTATIONCONTEXT": (6, (2, 4), ()),
        "IFCGEOMETRICREPRESENTATIONSUBCONTEXT": (10, (6, 8), ()), "IFCINDEXEDPOLYCURVE": (3, (0,), ()),
        "IFCINDEXEDPOLYGONALFACE": (1, (0,), ()), "IFCLOCALPLACEMENT": (2, (1,), ()),
        "IFCMAPPEDITEM": (2, (0, 1), ()), "IFCPOLYGONALFACESET": (4, (0, 2), ()), "IFCPOLYLINE": (1, (0,), ()),
        "IFCPOLYLOOP": (1, (0,), ()), "IFCPRODUCTDEFINITIONSHAPE": (3, (2,), ()),
        "IFCRECTANGLEPROFILEDEF": (5, (0, 3, 4), (3, 4)), "IFCREPRESENTATIONMAP": (2, (0, 1), ()),
        "IFCSHAPEREPRESENTATION": (4, (0, 3), ()), "IFCSIUNIT": (4, (1, 3), ()),
        "IFCSWEPTDISKSOLID": (5, (0, 1), (1, 2)), "IFCTRIANGULATEDFACESET": (5, (0, 3), ()),
        "IFCUNITASSIGNMENT": (1, (0,), ()),
    },
}
# E5.3: every IfcProduct subtype in IFC2X3, IFC4 and IFC4X3_ADD2 (ifcopenshell 0.8.4 schema_by_name; attribute 6,
# ObjectPlacement, in all of them) and the placements it may name. Type objects (IfcWallType...) are not products.
PRODUCTS = frozenset("""
    IFCACTUATOR IFCAIRTERMINAL IFCAIRTERMINALBOX IFCAIRTOAIRHEATRECOVERY IFCALARM IFCALIGNMENT IFCALIGNMENTCANT
    IFCALIGNMENTHORIZONTAL IFCALIGNMENTSEGMENT IFCALIGNMENTVERTICAL IFCANNOTATION IFCAUDIOVISUALAPPLIANCE
    IFCBEAM IFCBEAMSTANDARDCASE IFCBEARING IFCBOILER IFCBOREHOLE IFCBRIDGE IFCBRIDGEPART IFCBUILDING
    IFCBUILDINGELEMENT IFCBUILDINGELEMENTCOMPONENT IFCBUILDINGELEMENTPART IFCBUILDINGELEMENTPROXY
    IFCBUILDINGSTOREY IFCBUILTELEMENT IFCBURNER IFCCABLECARRIERFITTING IFCCABLECARRIERSEGMENT IFCCABLEFITTING
    IFCCABLESEGMENT IFCCAISSONFOUNDATION IFCCHAMFEREDGEFEATURE IFCCHILLER IFCCHIMNEY IFCCIVILELEMENT IFCCOIL
    IFCCOLUMN IFCCOLUMNSTANDARDCASE IFCCOMMUNICATIONSAPPLIANCE IFCCOMPRESSOR IFCCONDENSER IFCCONTROLLER
    IFCCONVEYORSEGMENT IFCCOOLEDBEAM IFCCOOLINGTOWER IFCCOURSE IFCCOVERING IFCCURTAINWALL IFCDAMPER
    IFCDEEPFOUNDATION IFCDISCRETEACCESSORY IFCDISTRIBUTIONBOARD IFCDISTRIBUTIONCHAMBERELEMENT
    IFCDISTRIBUTIONCONTROLELEMENT IFCDISTRIBUTIONELEMENT IFCDISTRIBUTIONFLOWELEMENT IFCDISTRIBUTIONPORT IFCDOOR
    IFCDOORSTANDARDCASE IFCDUCTFITTING IFCDUCTSEGMENT IFCDUCTSILENCER IFCEARTHWORKSCUT IFCEARTHWORKSELEMENT
    IFCEARTHWORKSFILL IFCEDGEFEATURE IFCELECTRICALELEMENT IFCELECTRICAPPLIANCE IFCELECTRICDISTRIBUTIONBOARD
    IFCELECTRICDISTRIBUTIONPOINT IFCELECTRICFLOWSTORAGEDEVICE IFCELECTRICFLOWTREATMENTDEVICE
    IFCELECTRICGENERATOR IFCELECTRICMOTOR IFCELECTRICTIMECONTROL IFCELEMENT IFCELEMENTASSEMBLY
    IFCELEMENTCOMPONENT IFCENERGYCONVERSIONDEVICE IFCENGINE IFCEQUIPMENTELEMENT IFCEVAPORATIVECOOLER
    IFCEVAPORATOR IFCEXTERNALSPATIALELEMENT IFCEXTERNALSPATIALSTRUCTUREELEMENT IFCFACILITY IFCFACILITYPART
    IFCFACILITYPARTCOMMON IFCFAN IFCFASTENER IFCFEATUREELEMENT IFCFEATUREELEMENTADDITION
    IFCFEATUREELEMENTSUBTRACTION IFCFILTER IFCFIRESUPPRESSIONTERMINAL IFCFLOWCONTROLLER IFCFLOWFITTING
    IFCFLOWINSTRUMENT IFCFLOWMETER IFCFLOWMOVINGDEVICE IFCFLOWSEGMENT IFCFLOWSTORAGEDEVICE IFCFLOWTERMINAL
    IFCFLOWTREATMENTDEVICE IFCFOOTING IFCFURNISHINGELEMENT IFCFURNITURE IFCGEOGRAPHICELEMENT IFCGEOMODEL
    IFCGEOSLICE IFCGEOTECHNICALASSEMBLY IFCGEOTECHNICALELEMENT IFCGEOTECHNICALSTRATUM IFCGRID IFCHEATEXCHANGER
    IFCHUMIDIFIER IFCIMPACTPROTECTIONDEVICE IFCINTERCEPTOR IFCJUNCTIONBOX IFCKERB IFCLAMP IFCLIGHTFIXTURE
    IFCLINEARELEMENT IFCLINEARPOSITIONINGELEMENT IFCLIQUIDTERMINAL IFCMARINEFACILITY IFCMARINEPART
    IFCMECHANICALFASTENER IFCMEDICALDEVICE IFCMEMBER IFCMEMBERSTANDARDCASE IFCMOBILETELECOMMUNICATIONSAPPLIANCE
    IFCMOORINGDEVICE IFCMOTORCONNECTION IFCNAVIGATIONELEMENT IFCOPENINGELEMENT IFCOPENINGSTANDARDCASE IFCOUTLET
    IFCPAVEMENT IFCPILE IFCPIPEFITTING IFCPIPESEGMENT IFCPLATE IFCPLATESTANDARDCASE IFCPORT
    IFCPOSITIONINGELEMENT IFCPRODUCT IFCPROJECTIONELEMENT IFCPROTECTIVEDEVICE IFCPROTECTIVEDEVICETRIPPINGUNIT
    IFCPROXY IFCPUMP IFCRAIL IFCRAILING IFCRAILWAY IFCRAILWAYPART IFCRAMP IFCRAMPFLIGHT IFCREFERENT
    IFCREINFORCEDSOIL IFCREINFORCINGBAR IFCREINFORCINGELEMENT IFCREINFORCINGMESH IFCROAD IFCROADPART IFCROOF
    IFCROUNDEDEDGEFEATURE IFCSANITARYTERMINAL IFCSENSOR IFCSHADINGDEVICE IFCSIGN IFCSIGNAL IFCSITE IFCSLAB
    IFCSLABELEMENTEDCASE IFCSLABSTANDARDCASE IFCSOLARDEVICE IFCSPACE IFCSPACEHEATER IFCSPATIALELEMENT
    IFCSPATIALSTRUCTUREELEMENT IFCSPATIALZONE IFCSTACKTERMINAL IFCSTAIR IFCSTAIRFLIGHT IFCSTRUCTURALACTION
    IFCSTRUCTURALACTIVITY IFCSTRUCTURALCONNECTION IFCSTRUCTURALCURVEACTION IFCSTRUCTURALCURVECONNECTION
    IFCSTRUCTURALCURVEMEMBER IFCSTRUCTURALCURVEMEMBERVARYING IFCSTRUCTURALCURVEREACTION IFCSTRUCTURALITEM
    IFCSTRUCTURALLINEARACTION IFCSTRUCTURALLINEARACTIONVARYING IFCSTRUCTURALMEMBER IFCSTRUCTURALPLANARACTION
    IFCSTRUCTURALPLANARACTIONVARYING IFCSTRUCTURALPOINTACTION IFCSTRUCTURALPOINTCONNECTION
    IFCSTRUCTURALPOINTREACTION IFCSTRUCTURALREACTION IFCSTRUCTURALSURFACEACTION IFCSTRUCTURALSURFACECONNECTION
    IFCSTRUCTURALSURFACEMEMBER IFCSTRUCTURALSURFACEMEMBERVARYING IFCSTRUCTURALSURFACEREACTION IFCSURFACEFEATURE
    IFCSWITCHINGDEVICE IFCSYSTEMFURNITUREELEMENT IFCTANK IFCTENDON IFCTENDONANCHOR IFCTENDONCONDUIT
    IFCTRACKELEMENT IFCTRANSFORMER IFCTRANSPORTATIONDEVICE IFCTRANSPORTELEMENT IFCTUBEBUNDLE
    IFCUNITARYCONTROLELEMENT IFCUNITARYEQUIPMENT IFCVALVE IFCVEHICLE IFCVIBRATIONDAMPER IFCVIBRATIONISOLATOR
    IFCVIRTUALELEMENT IFCVOIDINGFEATURE IFCWALL IFCWALLELEMENTEDCASE IFCWALLSTANDARDCASE IFCWASTETERMINAL
    IFCWINDOW IFCWINDOWSTANDARDCASE
""".split())
PLACEMENTS = {"IFCLOCALPLACEMENT", "IFCGRIDPLACEMENT", "IFCLINEARPLACEMENT"}


def top_args(args: str) -> list[str]:
  """The top-level, comma-separated attributes of one STEP instance's argument list (strings already blanked)."""
  out, depth, start = [], 0, 0
  for i, ch in enumerate(args):
    depth += (ch == "(") - (ch == ")")
    if ch == "," and depth == 0:
      out.append(args[start:i])
      start = i + 1
  return out + [args[start:]]


def step_statements(text: str) -> tuple[list[str], list[str], list[str]]:
  """E5.1: (syntax, typing, schema) problems a STEP reader or geometry kernel stops at, found as text so they
  show without ifcopenshell. Schema checks (E5.2) run only for FILE_SCHEMA IFC2X3 or IFC4."""
  syntax, typing, schema = [], [], []
  named = re.search(r"FILE_SCHEMA\s*\(\s*\(\s*'([^']*)'", text, re.I)
  rules = SCHEMA_RULES.get(named.group(1).strip().upper() if named else "", {})
  body = STEP_STRING.sub("''", text)  # strings may hold ; ( ) or #
  header = re.search(r"^\s*HEADER;(.*?)^\s*ENDSEC;", body, re.M | re.S)
  for st in (s.strip() for s in (header.group(1) if header else "").split(";")):
    if st and (len(re.findall(r"\bFILE_\w+\s*\(", st)) != 1 or st.count("(") != st.count(")")):
      syntax.append(f"header statement not closed with ');': {st[:70]!r}")
  data = re.search(r"^\s*DATA;(.*?)^\s*ENDSEC;", body, re.M | re.S)
  statements = []
  for chunk in (s.strip() for s in (data.group(1) if data else "").split(";")):
    parts = [p.strip() for p in INSTANCE_START.split(chunk) if p.strip()]
    if len(parts) > 1:  # instances on their own lines with no ';' between them
      syntax.append(f"{len(parts) - 1} instance(s) not ended with ';' before {parts[1][:40]!r}")
    statements += parts
  kinds = {m.group(1): m.group(2).upper() for st in statements if (m := re.match(r"#(\d+)\s*=\s*([A-Z]\w*)", st, re.I))}
  defined = set(kinds) | {m.group(1) for st in statements if (m := re.match(r"#(\d+)\s*=", st))}
  for st in statements:
    if not STEP_INSTANCE.match(st) or st.count("(") != st.count(")"):
      syntax.append(f"not '#<number>=ENTITY(...)' with balanced brackets: {st[:70]!r}")
      continue
    e = ENTITY_ARGS.match(st)
    args = [a.strip() for a in top_args(e.group(2))] if e and e.group(2).strip() else []
    if bad := next((a for a in args if not STEP_VALUE.fullmatch(a)), None):
      syntax.append(f"attribute value {bad[:20]!r} is not a STEP value: {st[:70]!r}")
      continue
    if dangling := sorted(set(re.findall(r"#(\d+)", st.split("=", 1)[1])) - defined, key=int):
      syntax.append(f"reference #{dangling[0]} to no instance: {st[:70]!r}")
      continue
    if (m := REAL_COORDS.match(st)) and INT_TOKEN.search(m.group(1).split(")),")[0]):  # the tag list after ")),"  holds no coordinates
      typing.append(f"integer coordinates, write 180. not 180: {st[:70]!r}")
    elif INLINE_EXTRUSION.match(st):
      typing.append(f"inline extrusion direction, reference an IFCDIRECTION #id: {st[:70]!r}")
    # E5.3: any schema; readers fail the product's geometry ("Unexpected topology") and graders score no body
    if (e and e.group(1).upper() in PRODUCTS and len(args) > 5 and (ref := re.fullmatch(r"#(\d+)", args[5]))
        and kinds.get(ref.group(1)) not in PLACEMENTS):
      schema.append(f"attribute 6 (ObjectPlacement) is #{ref.group(1)}={kinds.get(ref.group(1))}, not an"
                    f" IFCLOCALPLACEMENT: {st[:70]!r}")
    if not (e and (rule := rules.get(e.group(1).upper()))):
      continue
    count, required, positive = rule
    if len(args) != count and not (rules is SCHEMA_RULES["IFC4"] and TC1.get(e.group(1).upper()) == len(args)):
      schema.append(f"{len(args)} attributes where {named.group(1)} {e.group(1).upper()} has {count}: {st[:70]!r}")
    elif empty := [i + 1 for i in required if args[i] == "$"]:
      schema.append(f"required attribute {', '.join(map(str, empty))} is $: {st[:70]!r}")
    elif small := [i + 1 for i in positive if STEP_REAL.fullmatch(args[i]) and float(args[i]) <= 0]:
      schema.append(f"attribute {', '.join(map(str, small))} must be a length above 0: {st[:70]!r}")
  return syntax, typing, schema


def ifc(path: str) -> list[str]:
  out = []
  with open(path, "rb") as fh:
    raw = fh.read()
  text = raw.decode("utf-8", "replace")
  framing = step_framing(raw)
  if framing:
    out.append("STEP framing BROKEN, IFC readers reject the file: " + "; ".join(framing))
    DEFECTS.append(("IFC files with broken STEP framing", 1))
    # E4.2.1: printed now too, so a later crash in ifcopenshell.geom (exit 139) cannot hide it
    print(f"{path}: STEP framing BROKEN, IFC readers reject the file: " + "; ".join(framing), flush=True)
  for kind, found in zip(("IFC STEP statements that do not parse", "IFC geometry with wrong STEP types",
                          "IFC entities that break the schema"), step_statements(text)):
    if found:
      out.append(f"{kind.upper()}: {len(found)}, e.g. " + " | ".join(found[:3]))
      DEFECTS.append((kind, len(found)))
  units = re.findall(r"IFCSIUNIT\(\*,\.LENGTHUNIT\.,(\.\w+\.|\$),\.(\w+)\.\)", text)
  out.append("length unit: " + (", ".join(f"{p.strip('.') if p != '$' else ''}{u}" for p, u in units) or "none declared"))
  counts = {}
  for name in re.findall(r"^#\d+=\s*(IFC\w+)\(", text, re.M):
    counts[name] = counts.get(name, 0) + 1
  out.append("all entity classes: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
  try:
    import ifcopenshell, ifcopenshell.geom
  except ImportError:
    out.append("no ifcopenshell: extents and clashes not measured")
    # E5.1: the orphan-shape check as text, since some task containers have no ifcopenshell
    body = STEP_STRING.sub("''", text)
    shapes = set(re.findall(r"^[ \t]*#(\d+)\s*=\s*IFCPRODUCTDEFINITIONSHAPE\s*\(", body, re.M | re.I))
    # an IfcProduct's Representation is its 7th attribute (4 of IfcRoot, ObjectType, ObjectPlacement, Representation)
    used = {args[6].strip()[1:] for m in re.finditer(r"^[ \t]*#\d+\s*=\s*IFC\w+\s*\((.*?)\)\s*;?[ \t\r]*$", body, re.M | re.I)
            if len(args := top_args(m.group(1))) > 6 and args[6].strip().startswith("#")}
    orphans = sorted(shapes - used)
    if orphans:
      out.append(f"shapes assigned to no product (no instance has them as its 7th attribute, Representation): {len(orphans)};"
                 " a shape counts only when a product's Representation points to it, not its ObjectPlacement")
      DEFECTS.append(("IFC shapes assigned to no product", len(orphans)))
    return out
  problems = validation(path)
  if isinstance(problems, str):
    return out + [f"does NOT parse in ifcopenshell: {problems}"]
  if problems:
    out.append(f"ifcopenshell.validate: {len(problems)} schema errors, e.g. " + " | ".join(problems[:5]))
    DEFECTS.append(("IFC schema errors (ifcopenshell.validate)", len(problems)))
  f = ifcopenshell.open(path)
  kinds = {}
  for el in f.by_type("IfcProduct"):
    kinds[el.is_a()] = kinds.get(el.is_a(), 0) + 1
  out[1] = "product classes: " + ", ".join(f"{k}={v}" for k, v in sorted(kinds.items()))  # every product class
  out.append("unit reading: every length, placements included, in the file's declared project unit, as"
             " ifcopenshell.geom and standard IFC tools (and graders built on them) read the file; SI metres below")
  no_shape = {}
  for el in f.by_type("IfcProduct"):
    if not getattr(el, "Representation", None) and (
        not el.is_a("IfcSpatialStructureElement") or el.is_a("IfcBuilding")):
      no_shape[el.is_a()] = no_shape.get(el.is_a(), 0) + 1
  no_body = no_body_products(f)
  # one triangulation, in world coordinates, feeds both the extents and the clash tree
  settings = ifcopenshell.geom.settings()
  settings.set("use-world-coords", True)
  it = ifcopenshell.geom.iterator(settings, f, 1)
  tree, lo, hi, by_class, shapes = ifcopenshell.geom.tree(), [float("inf")] * 3, [float("-inf")] * 3, {}, 0
  triangles, meshed = 0, set()
  if it.initialize():  # add_iterator alone leaves the tree empty in 0.8.4
    while True:
      shape = it.get()
      tree.add_element(shape)
      shapes += 1
      meshed.add(shape.id)
      triangles += len(shape.geometry.faces) // 3
      v = shape.geometry.verts
      xs, ys, zs = v[0::3], v[1::3], v[2::3]
      if xs:
        box = (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))
        lo = [min(a, b) for a, b in zip(lo, box[0])]
        hi = [max(a, b) for a, b in zip(hi, box[1])]
        el = f.by_id(shape.id)
        c = by_class.setdefault(el.is_a(), [0, 0.0, float("inf"), ""])
        c[0] += 1
        c[1] = max(c[1], max(b - a for a, b in zip(*box)))
        if box[0][2] < c[2]:  # E4.2: the lowest underside, for clear-height and headroom rules
          c[2], c[3] = box[0][2], el.Name or el.GlobalId
      if not it.next():
        break
  if lo[0] != float("inf"):
    out.append("overall extent in metres (ifcopenshell.geom, SI): " + " x ".join(f"{b - a:.3f}" for a, b in zip(lo, hi)))
    out.append("largest dimension by class in metres: " + ", ".join(
        f"{k}={s:.3f} (n={n})" for k, (n, s, _, _) in sorted(by_class.items())))
    out.append("lowest underside by class, world z in metres (check clear-height and headroom rules against it): "
               + ", ".join(f"{k}={z:.3f} ({name!r})" for k, (_, _, z, name) in sorted(by_class.items())))
  else:
    out.append("NO element has measurable geometry")
    DEFECTS.append(("IFC with no measurable geometry", 1))
  if no_shape:
    out.append("products with no geometry: " + ", ".join(f"{k}={v}" for k, v in sorted(no_shape.items())))
  # E5: bodies a grader cannot tessellate, as standard IFC tools read them
  if shapes:  # only when the iterator meshed something: otherwise "no measurable geometry" above says it
    no_body += [el for el in f.by_type("IfcProduct") if el.id() not in meshed and has_body(el)
                and not any(el.is_a(t) for t in NO_BODY_OK)
                and (not el.is_a("IfcSpatialElement") or el.is_a("IfcBuilding"))]
  if no_body:
    names = ", ".join(f"{el.is_a()} {el.Name or el.GlobalId!r}" for el in no_body[:10])
    out.append(f"NO TESSELLATABLE BODY (Representation is NULL or does not mesh): {len(no_body)}: {names}."
               " Give each a Body representation (IfcShapeRepresentation 'Body' with a solid) assigned to the"
               " product's Representation attribute, then re-open the file with ifcopenshell.geom.")
    DEFECTS.append(("IFC products with no tessellatable body", len(no_body)))
  orphans = [s for s in f.by_type("IfcProductDefinitionShape") if not s.ShapeOfProduct]
  if orphans:
    out.append(f"shapes assigned to no product (IfcProductDefinitionShape with no ShapeOfProduct): {len(orphans)};"
               " a shape counts only when a product's Representation points to it")
    DEFECTS.append(("IFC shapes assigned to no product", len(orphans)))
  if triangles > MAX_CLASH_TRIANGLES:
    out.append(f"clash check skipped: {triangles} triangles is over {MAX_CLASH_TRIANGLES}")
  elif shapes:
    out += clashes(f, tree)
  return out


def has_body(el) -> bool:
  """Whether `el` carries a 'Body' shape representation."""
  rep = getattr(el, "Representation", None)
  return bool(rep) and any((r.RepresentationIdentifier or "") == "Body" for r in rep.Representations or ())


def no_body_products(f) -> list:
  """E5: products the graders cannot mesh because Representation is NULL.

  A physical product (not an opening, annotation, grid or port) or an IfcBuilding with no body, unless it
  holds or aggregates products that have one: an assembly of bodied parts, or a building that contains bodied
  elements as in an MEP model, is fine; a site model's building with no body and nothing bodied inside is not.
  Other spatial elements (site, storey, space) never need a body.
  """
  try:
    import ifcopenshell.util.element as util
  except ImportError:
    util = None
  out = []
  for el in f.by_type("IfcProduct"):
    if getattr(el, "Representation", None) or any(el.is_a(t) for t in NO_BODY_OK):
      continue
    if el.is_a("IfcSpatialElement") and not el.is_a("IfcBuilding"):
      continue
    inside = util.get_decomposition(el) if util else []
    if not any(getattr(e, "Representation", None) for e in inside):
      out.append(el)
  return out


def validation(path: str) -> list[str] | str:
  """ifcopenshell.validate errors for the file at `path` ([] when clean), or the parse error when it does not parse."""
  import ifcopenshell.validate
  if os.path.getsize(path) > MAX_VALIDATE_BYTES:
    return []  # shortcut: very large models skip schema validation, which is pure Python and slow
  logger = ifcopenshell.validate.json_logger()
  try:
    ifcopenshell.validate.validate(str(path), logger)
  except Exception as exc:  # a parse or header error raises instead of being logged
    DEFECTS.append(("IFC files that do not parse", 1))
    return str(exc)[:200]
  return [str(s.get("message", s))[:160] for s in logger.statements]


def label(el) -> str:
  """The object type of a generic proxy, which says what it stands for."""
  return f"/{el.ObjectType}" if el.is_a("IfcBuildingElementProxy") and getattr(el, "ObjectType", None) else ""


# a clash search is one C++ call that no signal can stop, so size bounds it:
# the number of solids, and their triangles (curved fittings can be dense)
MAX_CLASH_SOLIDS = 3000
MAX_CLASH_TRIANGLES = 300_000
MAX_VALIDATE_BYTES = 30_000_000


def clashes(f, tree) -> list[str]:
  """Counts solids overlapping by more than 2 mm: flow segments and fittings
  against every other solid, or all solids when there are none."""
  solids = [p for p in f.by_type("IfcProduct")
            if getattr(p, "Representation", None) and not any(p.is_a(t) for t in NOT_SOLIDS)]
  if len(solids) > MAX_CLASH_SOLIDS:
    return [f"clash check skipped: {len(solids)} solids is over {MAX_CLASH_SOLIDS}"]
  flow = [p for p in solids if p.is_a("IfcFlowSegment") or p.is_a("IfcFlowFitting")]
  found = tree.clash_intersection_many(flow or solids, solids, tolerance=0.002, check_all=True)
  pairs = {}
  for c in found:
    a, b = f.by_id(c.a.id()), f.by_id(c.b.id())
    if a.id() != b.id():
      pairs.setdefault(tuple(sorted((a.id(), b.id()))), (a, b, c))
  scope = "flow segments and fittings against all solids" if flow else "all solids"
  out = [f"clashes over 2 mm in the declared units ({scope}, only against what this file models): {len(pairs)}"]
  if pairs:
    DEFECTS.append(("IFC clashes over 2 mm", len(pairs)))
  if flow:  # contacts are not clashes, but insulation or clearance rules can make them one
    near = tree.clash_clearance_many(flow, solids, clearance=0.025, check_all=True)
    contacts = {}
    for c in near:
      a, b = f.by_id(c.a.id()), f.by_id(c.b.id())
      key = tuple(sorted((a.id(), b.id())))
      if a.id() != b.id() and key not in pairs:
        k = " x ".join(sorted((a.is_a() + label(a), b.is_a() + label(b))))
        contacts.setdefault(k, set()).add(key)
    if contacts:
      out.append("within 25 mm of a flow segment or fitting (not clashes; insulation or clearance rules may count"
                 " them): " + ", ".join(f"{k}={len(v)}" for k, v in sorted(contacts.items(), key=lambda x: -len(x[1]))))
  if pairs:
    kinds = {}
    for a, b, _ in pairs.values():
      k = " x ".join(sorted((a.is_a(), b.is_a())))
      kinds[k] = kinds.get(k, 0) + 1
    out.append("  by class pair: " + ", ".join(f"{k}={n}" for k, n in sorted(kinds.items(), key=lambda x: -x[1])))
    for a, b, c in list(pairs.values())[:10]:
      out.append(f"  {a.is_a()} {a.Name!r} x {b.is_a()} {b.Name!r} at ({c.p1[0]:.3f}, {c.p1[1]:.3f}, {c.p1[2]:.3f}) m")
  return out


def dxf(path: str) -> list[str]:
  try:
    import ezdxf
    from ezdxf import bbox
  except ImportError:
    with open(path, errors="replace") as fh:
      m = re.search(r"\$INSUNITS\s*\n\s*70\s*\n\s*(\d+)", fh.read())
    return [f"$INSUNITS={m.group(1) if m else 'not set'}; no ezdxf: extents not measured"]
  doc = ezdxf.readfile(path)
  msp = doc.modelspace()
  units = {0: "unitless", 1: "inches", 2: "feet", 4: "millimetres", 5: "centimetres", 6: "metres"}
  code = doc.header.get("$INSUNITS", 0)
  kinds = {}
  for e in msp:
    kinds[e.dxftype()] = kinds.get(e.dxftype(), 0) + 1
  ext = bbox.extents(msp)
  size = f"{ext.size.x:.3f} x {ext.size.y:.3f}" if ext.has_data else "empty"
  return [f"$INSUNITS={code} ({units.get(code, 'other')}), layers={len(doc.layers)}, extent in drawing units {size}",
          "entities: " + ", ".join(f"{k}={v}" for k, v in sorted(kinds.items()))]


def facts(name: str, path: str | None, data: bytes | None, depth: int = 0) -> list[str]:
  """Returns indented lines describing one file (from `path`, or `data` inside a zip)."""
  pad = "  " * depth
  ext = os.path.splitext(name)[1].lower()
  if data is None:
    with open(path, "rb") as fh:
      data = fh.read()
  lines = [f"{pad}{name} ({len(data)} bytes)"]
  if not data:
    DEFECTS.append(("empty files", 1))
    return lines + [f"{pad}  EMPTY FILE"]
  try:
    if ext == ".zip":
      z = zipfile.ZipFile(io.BytesIO(data))
      for info in z.infolist():
        if not info.is_dir():
          lines += facts(info.filename, None, z.read(info), depth + 1)
      return lines
    if ext in (".xlsx", ".xlsm"):
      body = xlsx(data)
    elif ext == ".csv":
      body = csv_facts(data)
    elif ext == ".docx":
      body = docx(data)
    elif ext in (".pdf", ".ifc", ".dxf"):
      with tempfile.NamedTemporaryFile(suffix=ext) as tmp:  # libraries read paths
        tmp.write(data)
        tmp.flush()
        body = {".pdf": pdf, ".ifc": ifc, ".dxf": dxf}[ext](tmp.name)
    else:
      body = []
  except Exception as exc:  # report, never fail the probe
    body = [f"could not read: {type(exc).__name__}: {str(exc)[:200]}"]
    if ext == ".ifc":  # E5.1: a reader that raises here raises in the grader too
      DEFECTS.append(("IFC files that do not parse", 1))
  return lines + [f"{pad}  {b}" for b in body]


def main() -> None:
  warnings.simplefilter("ignore")
  args = sys.argv[1:]
  changed = "--changed" in args
  start = float(args[args.index("--strays") + 1]) if "--strays" in args else None
  required = json.loads(args[args.index("--require") + 1]) if "--require" in args else []
  since, top = float(args[0]), os.path.realpath(args[1])
  found = []
  for root, subdirs, files in os.walk(top):
    if "mcp.json" in files and root != top:  # a task tool server, not a deliverable
      subdirs[:] = []
      continue
    subdirs[:] = [d for d in subdirs if d not in SKIP_DIRS]
    for f in files:
      p = os.path.join(root, f)
      if f.lower().endswith(FORMATS) and os.path.getmtime(p) > since:
        found.append(p)
  if changed:
    found = unchanged_skipped(sorted(set(found)))
  sys.stdout.reconfigure(line_buffering=True)  # E4.2.1: what was measured survives a segfault
  print(f"probe_time={int(time.time())}")
  if not found:
    print("no deliverable-format files (.ifc .dxf .xlsx .csv .pdf .docx .zip) changed since the last probe")
  for p in sorted(set(found)):
    print("\n".join(facts(p, p, None)))
  for line in stale_scripts([top], since):
    print(line)
  if start is not None:
    for line in strays(STRAY_ROOTS, top, start):
      print(line)
  for line in missing(required, top, start):
    print(line)
  print(checklist())
  kinds = {}  # one count per kind, however many sheets or files it came from
  for k, n in DEFECTS:
    kinds[k] = kinds.get(k, 0) + n
  todo = kinds.get("unticked checklist items", 0) + kinds.get("missing checklist", 0)
  hard = {k: n for k, n in kinds.items() if k in HARD}
  # E5.5.1: telemetry only, the harness strips it from the report; the totals below still count the checklist
  print(f"defect_split: file_defects={sum(kinds.values()) - todo} checklist_unticked={todo} hard={sum(hard.values())}")
  print(f"file_sanity_flags: {sum(kinds.values())}" + (" (" + "; ".join(f"{k}: {n}" for k, n in kinds.items()) + ")" if kinds else ""))
  print(f"hard_flags: {sum(hard.values())}" + (" (" + "; ".join(f"{k}: {n}" for k, n in hard.items()) + ")" if hard else ""))


def missing(required: list[str], top: str, start: float | None = None) -> list[str]:
  """E5: required deliverables (paths the task names) that are absent or empty.

  E5.5.1: with `start`, a file not modified since the run started (an untouched starter file) counts as missing.
  """
  out = []
  for r in required:
    p = r if os.path.isabs(r) else os.path.join(top, r)
    if not os.path.isfile(p) or os.path.getsize(p) == 0 or (start is not None and os.path.getmtime(p) <= start):
      stale = os.path.isfile(p) and os.path.getsize(p) > 0  # E5.5.1: exists, but untouched since the start
      out.append(f"REQUIRED DELIVERABLE MISSING: {p}{' (only the unchanged starter file is there)' if stale else ''} (the task names this path; the graders score nothing without"
                 " it). Save it now, even as a first complete version, and improve it afterwards.")
  if out:
    DEFECTS.append(("required deliverables missing", len(out)))
  return out


def unchanged_skipped(paths: list[str]) -> list[str]:
  """Drops files whose content matches the last --changed run, and records the new hashes."""
  try:
    with open(HASHES) as fh:
      seen = json.load(fh)
  except (OSError, ValueError):
    seen = {}
  out = []
  for p in paths:
    with open(p, "rb") as fh:
      digest = hashlib.sha256(fh.read()).hexdigest()
    if seen.get(p) != digest:
      out.append(p)
      seen[p] = digest
  try:
    with open(HASHES, "w") as fh:
      json.dump(seen, fh)
  except OSError:
    pass
  return out


def strays(roots, workdir: str, start: float) -> list[str]:
  """Flags deliverable-format files written since `start` under `roots`, outside `workdir` and $HOME."""
  skip = {os.path.realpath(workdir), os.path.realpath(os.path.expanduser("~"))}
  found = []
  for root, subdirs, files in (w for r in roots if os.path.realpath(r) not in skip for w in os.walk(r)):
    if "mcp.json" in files:  # a task tool server writes its own files
      subdirs[:] = []
      continue
    subdirs[:] = [d for d in subdirs if d not in SKIP_DIRS
                  and os.path.realpath(os.path.join(root, d)) not in skip]
    for f in files:
      p = os.path.join(root, f)
      try:
        if f.lower().endswith(FORMATS) and os.path.getmtime(p) >= start:
          found.append(p)
      except OSError:
        continue
  if not found:
    return []
  DEFECTS.append(("deliverable files outside the workdir", len(found)))
  return [f"{p}: written outside the workdir {workdir}, where the graders never look; save it under the"
          " workdir at the path the task asks for" for p in sorted(found)[:20]]


def stale_scripts(dirs: list[str], since: float) -> list[str]:
  """Flags changed .py files in output folders that are newer than their outputs."""
  out = []
  for top in dirs:
    for root, subdirs, files in os.walk(top):
      subdirs[:] = [d for d in subdirs if d not in SKIP_DIRS]
      if os.path.basename(root) not in OUTPUT_DIRS:
        continue
      for f in files:
        p = os.path.join(root, f)
        if not f.endswith(".py") or os.path.getmtime(p) <= since:
          continue
        outputs = [os.path.join(root, g) for g in files if g.lower().endswith(FORMATS)]
        newest = max((os.path.getmtime(o) for o in outputs), default=None)
        if newest is None:
          out.append(f"{p}: no generated output beside this script; run it to check what it writes")
          DEFECTS.append(("scripts with no generated output", 1))
        elif newest < os.path.getmtime(p):
          out.append(f"{p}: changed after its outputs were written; run it again before measuring them")
          DEFECTS.append(("scripts newer than their outputs", 1))
  return out


def checklist() -> str:
  """Reports how many items of the checklist are ticked."""
  try:
    with open(CHECKLIST, errors="replace") as fh:
      text = fh.read()
  except OSError:
    DEFECTS.append(("missing checklist", 1))
    return f"checklist {CHECKLIST}: missing"
  todo = len(re.findall(r"^\s*[-*]\s*\[ \]", text, re.M))
  done = len(re.findall(r"^\s*[-*]\s*\[[xX]\]", text, re.M))
  if todo:
    DEFECTS.append(("unticked checklist items", todo))
  return f"checklist {CHECKLIST}: {done} ticked, {todo} unticked"


if __name__ == "__main__":
  main()
