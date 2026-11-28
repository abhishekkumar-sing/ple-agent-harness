"""Read-only facts about saved deliverables, run by the harness in the task container.

Usage: python3 probe.py SINCE_EPOCH ROOT...

Reports every deliverable-format file under DIR changed after SINCE_EPOCH,
recursing into .zip archives. Uses only the standard library, plus
ifcopenshell, ezdxf or PyMuPDF when the image has them. It never writes.
"""

from __future__ import annotations

import csv
import io
import os
import re
import sys
import tempfile
import warnings
import zipfile
import xml.etree.ElementTree as ET

FORMATS = (".ifc", ".dxf", ".xlsx", ".xlsm", ".csv", ".pdf", ".docx", ".zip")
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
    import fitz
    d = fitz.open(path)
    return [f"{d.page_count} pages, {sum(len(p.get_text()) for p in d)} text characters"]
  except ImportError:
    with open(path, "rb") as fh:
      head = fh.read(5)
    return [f"{'valid' if head == b'%PDF-' else 'NOT a PDF'} header; no PDF library to count pages"]


def ifc(path: str) -> list[str]:
  out = []
  with open(path, errors="replace") as fh:
    text = fh.read()
  units = re.findall(r"IFCSIUNIT\(\*,\.LENGTHUNIT\.,(\.\w+\.|\$),\.(\w+)\.\)", text)
  out.append("length unit: " + (", ".join(f"{p.strip('.') if p != '$' else ''}{u}" for p, u in units) or "none declared"))
  counts = {}
  for name in re.findall(r"^#\d+=\s*(IFC\w+)\(", text, re.M):
    counts[name] = counts.get(name, 0) + 1
  products = {k: v for k, v in counts.items() if k in (
      "IFCBUILDING", "IFCBUILDINGSTOREY", "IFCSPACE", "IFCWALL", "IFCSLAB", "IFCCOLUMN", "IFCBEAM",
      "IFCPIPESEGMENT", "IFCDUCTSEGMENT", "IFCCABLECARRIERSEGMENT", "IFCCABLESEGMENT", "IFCFURNITURE",
      "IFCFLOWTERMINAL", "IFCBUILDINGELEMENTPROXY", "IFCSITE")}
  out.append("entities: " + ", ".join(f"{k}={v}" for k, v in sorted(products.items())))
  try:
    import ifcopenshell, ifcopenshell.geom
  except ImportError:
    out.append("no ifcopenshell: extents not measured")
    return out
  f = ifcopenshell.open(path)
  settings = ifcopenshell.geom.settings()
  settings.set("use-world-coords", True)
  lo, hi, failed, by_class, no_shape = [float("inf")] * 3, [float("-inf")] * 3, 0, {}, {}
  for el in f.by_type("IfcProduct")[:600]:
    if not getattr(el, "Representation", None):
      if not el.is_a("IfcSpatialStructureElement") or el.is_a("IfcBuilding"):
        no_shape[el.is_a()] = no_shape.get(el.is_a(), 0) + 1
      continue
    try:
      shape = ifcopenshell.geom.create_shape(settings, el)  # keep alive while reading
      v = shape.geometry.verts
    except Exception:
      failed += 1
      continue
    xs, ys, zs = v[0::3], v[1::3], v[2::3]
    if not xs:
      continue
    box = (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))
    lo = [min(a, b) for a, b in zip(lo, box[0])]
    hi = [max(a, b) for a, b in zip(hi, box[1])]
    size = max(b - a for a, b in zip(*box))
    c = by_class.setdefault(el.is_a(), [0, 0.0])
    c[0] += 1
    c[1] = max(c[1], size)
  if lo[0] != float("inf"):
    out.append("overall extent in metres (ifcopenshell.geom, SI): " + " x ".join(f"{b - a:.3f}" for a, b in zip(lo, hi)))
    out.append("largest dimension by class in metres: " + ", ".join(
        f"{k}={s:.3f} (n={n})" for k, (n, s) in sorted(by_class.items())))
  if lo[0] == float("inf"):
    out.append("NO element has measurable geometry")
  if no_shape:
    out.append("products with no geometry: " + ", ".join(f"{k}={v}" for k, v in sorted(no_shape.items())))
  if failed:
    out.append(f"{failed} elements failed to triangulate")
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
  return lines + [f"{pad}  {b}" for b in body]


def main() -> None:
  warnings.simplefilter("ignore")
  since = float(sys.argv[1])
  # existing roots, each once, none inside another
  real = sorted({os.path.realpath(p) for p in sys.argv[2:] if os.path.isdir(p)})
  dirs = [r for r in real if not any(r != o and r.startswith(o.rstrip("/") + "/") for o in real)]
  found = []
  for top in dirs:
    for root, subdirs, files in os.walk(top):
      if "mcp.json" in files and root != top:  # a task tool server, not a deliverable
        subdirs[:] = []
        continue
      subdirs[:] = [d for d in subdirs if d not in SKIP_DIRS]
      for f in files:
        p = os.path.join(root, f)
        if f.lower().endswith(FORMATS) and os.path.getmtime(p) > since:
          found.append(p)
  if not found:
    print("no deliverable-format files (.ifc .dxf .xlsx .csv .pdf .docx .zip) changed since the task started")
  for p in sorted(set(found)):
    print("\n".join(facts(p, p, None)))


if __name__ == "__main__":
  main()
