"""E4: deterministic facts for the auditor, run by the harness in the task container before the audit.

Usage: python3 audit_digest.py WORKDIR START_EPOCH [IfcClass ...]

The IfcClass arguments are the IFC class names the task text mentions. Prints:
(a) IFC classes named by the task vs classes present in the saved .ifc files,
    with example element names per class;
(b) superseded revisions among the project inputs (marked superseded/archived in
    their path, or a lower revision of a document that also exists at a higher
    one), and deliverable lines that cite them;
(c) spreadsheet rows where a quantity is above 0 but the labour hours or labour cost are 0, or
    every rate and cost cell is 0;
(d) every saved deliverable with its sheets, row counts and tables;
(e) E4.1: populated spreadsheet rows that leave blank a column every other row
    fills (an incomplete design or schedule row).
Leads only, not verdicts: the auditor confirms each one before reporting it.
Standard library only; reads files and writes nothing.
"""

from __future__ import annotations

import io
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

ROOTS = ("/filesystem", "/app/files")
DELIVERABLE = (".ifc", ".dxf", ".xlsx", ".xlsm", ".csv", ".pdf", ".docx", ".zip", ".md", ".txt", ".json")
SKIP_DIRS = {"__pycache__", ".git", ".venv", "node_modules", ".apps_data"}
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
REV = re.compile(r"(?:\b|_)(Rev(?:ision)?|Amendment|Amd|Addendum)[\s_.-]*([A-Z]{1,2}|\d{1,4})(?![a-z])", re.I)
OLD_PLACE = re.compile(r"supersed|archive|obsolete|void|withdrawn|old[_ -]?rev", re.I)
QTY = re.compile(r"\b(qty|quantity|count|no\.?|number|units?)\b", re.I)
LABOUR = re.compile(r"\b(hours?|mh|man.?hours?|labou?r)\b", re.I)
MONEY = re.compile(r"\b(rate|cost|price|hours?|mh|man.?hours?|labou?r|amount|total|unit.?cost|ext(ended)?)\b", re.I)


def walk(roots):
  seen = set()
  for top in roots:
    for root, subdirs, files in os.walk(top):
      subdirs[:] = [d for d in subdirs if d not in SKIP_DIRS]
      for f in files:
        p = os.path.realpath(os.path.join(root, f))
        if p not in seen:
          seen.add(p)
          yield p


def rev_key(token: str) -> tuple[int, str]:
  return (int(token), "") if token.isdigit() else (-1, token.upper())


def superseded(inputs: list[str]) -> list[tuple[str, str, str]]:
  """(path, document stem, revision) for each input that is not the current revision."""
  groups: dict[str, list[tuple[str, str, bool]]] = {}
  for p in inputs:
    name = os.path.basename(p)
    m = REV.search(name)
    if not m:
      continue
    stem = re.sub(r"[\W_]+", " ", OLD_PLACE.sub("", os.path.splitext(name[:m.start()])[0])).strip().lower()
    groups.setdefault(stem, []).append((p, m.group(2), bool(OLD_PLACE.search(p))))
  out = []
  for stem, revs in groups.items():
    top = max(rev_key(r) for _, r, _ in revs)
    for p, r, marked in revs:
      if marked or rev_key(r) < top:
        out.append((p, stem, r))
  return out


def expand(path: str) -> list[tuple[str, bytes]]:
  """[(label, bytes)] for a saved file, or for each deliverable-format member of a saved .zip."""
  with open(path, "rb") as fh:
    data = fh.read()
  if not path.lower().endswith(".zip"):
    return [(path, data)]
  try:
    z = zipfile.ZipFile(io.BytesIO(data))
    return [(f"{path}!{i.filename}", z.read(i)) for i in z.infolist()
            if not i.is_dir() and i.filename.lower().endswith(DELIVERABLE) and not i.filename.lower().endswith(".zip")]
  except zipfile.BadZipFile:
    return [(path, data)]


def text_lines(label: str, data: bytes) -> list[str]:
  """Readable lines of a deliverable: docx paragraphs, spreadsheet rows, or plain text."""
  ext = os.path.splitext(label)[1].lower()
  try:
    if ext == ".docx":
      xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8", "replace")
      return [re.sub(r"<[^>]+>", "", p) for p in re.split(r"</w:p>", xml)]
    if ext in (".xlsx", ".xlsm"):
      return [" | ".join(str(v) for v in row.values()) for _, rows in sheets(data) for row in rows]
    if ext in (".csv", ".md", ".txt", ".json"):
      return data.decode("utf-8", "replace").splitlines()
  except Exception:
    return []
  return []


def sheets(data: bytes) -> list[tuple[str, list[dict[str, object]]]]:
  """[(sheet name, rows as {column letter: cached value})] read from the workbook XML."""
  z = zipfile.ZipFile(io.BytesIO(data))
  shared = []
  if "xl/sharedStrings.xml" in z.namelist():
    for si in ET.fromstring(z.read("xl/sharedStrings.xml")).iter(f"{NS}si"):
      shared.append("".join(t.text or "" for t in si.iter(f"{NS}t")))
  names = [s.get("name") for s in ET.fromstring(z.read("xl/workbook.xml")).iter(f"{NS}sheet")]
  paths = sorted((n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n)),
                 key=lambda n: int(re.findall(r"\d+", n)[-1]))
  out = []
  for name, sheet in zip(names, paths):
    rows = []
    for row in ET.fromstring(z.read(sheet)).iter(f"{NS}row"):
      cells = {}
      for c in row.iter(f"{NS}c"):
        col = re.sub(r"\d", "", c.get("r", ""))
        v, t = c.find(f"{NS}v"), c.get("t")
        if t == "inlineStr":
          cells[col] = "".join(x.text or "" for x in c.iter(f"{NS}t"))
        elif v is not None and v.text is not None:
          if t == "s":
            cells[col] = shared[int(v.text)] if int(v.text) < len(shared) else ""
          else:
            try:
              cells[col] = float(v.text)
            except ValueError:
              cells[col] = v.text
      rows.append(cells)
    out.append((name, rows))
  return out


def zero_priced(label: str, data: bytes) -> list[str]:
  """Rows with a quantity above 0 and zero labour hours or cost, or zero in every rate and cost cell."""
  out = []
  for name, rows in sheets(data):
    for h, header in enumerate(rows[:15]):
      labels = {c: v.replace("_", " ") for c, v in header.items() if isinstance(v, str)}
      qty = [c for c, v in labels.items() if QTY.search(v)]
      money = [c for c, v in labels.items() if MONEY.search(v) and c not in qty]
      if qty and money:
        break
    else:
      continue
    for n, row in enumerate(rows[h + 1:], start=h + 2):
      q = [row.get(c) for c in qty if isinstance(row.get(c), float) and row.get(c) > 0]
      zeros = [labels[c] for c in money if row.get(c) == 0.0]
      if zeros and len(zeros) < len(money):  # some cost is priced: only zero labour counts
        zeros = [z for z in zeros if LABOUR.search(z)]
      subbed = any(isinstance(row.get(c), float) and row.get(c) > 0 for c, v in labels.items()
                   if re.search(r"subcontract|\bsub\b", v, re.I))  # a subcontract price carries its own labour
      if q and zeros and not subbed:
        first = " ".join(v for v in row.values() if isinstance(v, str))[:60]
        out.append(f"{os.path.basename(label)}!{name} row ~{n} ({first}): quantity {q[0]:g},"
                   f" zero in {', '.join(zeros)}")
  return out


def blank_keys(label: str, data: bytes) -> list[str]:
  """Rows filling at least half the columns that leave blank one filled in all but at most max(1, 10%) of the others."""
  out = []
  for name, rows in sheets(data):
    if len(rows) < 4 or not rows[0]:
      continue
    header = rows[0]
    filled = lambda r: sum(r.get(c) not in (None, "") for c in header)
    body = [r for r in rows[1:] if r and next(iter(r.values()), "") not in ("", None) and 2 * filled(r) >= len(header)]
    if len(body) < 3:
      continue
    for col, title in header.items():
      blank = [r for r in body if r.get(col) in (None, "")]
      if 0 < len(blank) <= max(1, len(body) // 10):
        for r in blank:
          out.append(f"{os.path.basename(label)}!{name} {next(iter(r.values()))}: {title!s} is blank"
                     f" ({len(body) - len(blank)} of {len(body)} rows fill it)")
  return out


def ifc_classes(data: bytes) -> dict[str, list[str]]:
  """{IFC class: element names} for products with a name, read from the STEP text."""
  out: dict[str, list[str]] = {}
  text = data.decode("utf-8", "replace")
  for cls, name in re.findall(r"^#\d+=\s*(IFC\w+)\('[^']*',(?:#\d+|\$),'([^']*)'", text, re.M):
    out.setdefault(cls, []).append(name)
  return out


def structure(label: str, data: bytes) -> str:
  ext = os.path.splitext(label)[1].lower()
  try:
    if ext in (".xlsx", ".xlsm"):
      return "; ".join(f"sheet {n!r} {len(r)} rows" for n, r in sheets(data))
    if ext == ".docx":
      xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8", "replace")
      return f"{xml.count('</w:p>')} paragraphs, {xml.count('<w:tbl>')} tables"
  except Exception as exc:
    return f"could not read: {type(exc).__name__}"
  return f"{len(data)} bytes"


def main() -> None:
  workdir, start, named = os.path.realpath(sys.argv[1]), float(sys.argv[2]), sys.argv[3:]
  saved, inputs = [], []
  for p in walk((workdir,) + ROOTS):
    try:
      new = os.path.getmtime(p) >= start
    except OSError:
      continue
    if new and p.startswith(workdir + os.sep) and p.lower().endswith(DELIVERABLE):
      saved.append(p)
    elif not new:
      inputs.append(p)
  saved = [item for p in sorted(saved) for item in expand(p)]
  rel = lambda label: label[len(workdir) + 1:] if label.startswith(workdir + os.sep) else label

  print("## (a) IFC classes")
  ifcs = [(l, d) for l, d in saved if l.lower().endswith(".ifc")]
  present: dict[str, list[str]] = {}
  for _, d in ifcs:
    for cls, names in ifc_classes(d).items():
      present.setdefault(cls, []).extend(names)
  if named:
    missing = sorted({n for n in named if n.upper() not in present})
    print("named in the task text: " + ", ".join(sorted(set(named))))
    if ifcs:
      print("named but absent from the saved IFC files: " + (", ".join(missing) or "none"))
  if present:
    print("classes with named elements in the saved IFC files (class: count, example names):")
    for cls, names in sorted(present.items()):
      print(f"  {cls}: {len(names)}, e.g. {', '.join(sorted(set(names))[:4])}")
  elif not ifcs:
    print("no saved IFC files")

  print("## (b) superseded revisions among the inputs")
  old = superseded(inputs)
  for p, _, r in old[:30]:
    print(f"  {p} (revision {r})")
  if not old:
    print("  none found by file name")
  hits = []
  for p, d in saved:
    for i, line in enumerate(text_lines(p, d), 1):
      for _, stem, r in old:
        words = [w for w in stem.split() if len(w) >= 3][:3]
        if words and any(w in line.lower() for w in words) and re.search(
            rf"(Rev(ision)?|Amendment|Amd|Addendum)[\s_.-]*{re.escape(r)}(?![A-Za-z0-9])", line, re.I):
          hits.append(f"  {rel(p)} line {i}: {line.strip()[:160]}")
          break
  print(f"deliverable lines that mention a superseded revision (check each cites the current one; the fix is to"
        f" update the row to the governing revision, not to delete it, unless the requirement was revoked): {len(hits)}")
  print("\n".join(hits[:20]))

  print("## (c) quantity above 0 with zero labour hours or cost, or zero in every cost cell")
  zeros = [z for p, d in saved if p.lower().endswith((".xlsx", ".xlsm")) for z in zero_priced(p, d)]
  print(f"rows: {len(zeros)}")
  print("\n".join("  " + z for z in zeros[:20]))

  print("## (e) populated rows with a blank key column that the other rows fill")
  blanks: dict[str, int] = {}
  for b in (b for p, d in saved if p.lower().endswith((".xlsx", ".xlsm")) for b in blank_keys(p, d)):
    blanks[b] = blanks.get(b, 0) + 1
  print(f"rows: {sum(blanks.values())}")
  print("\n".join(f"  {b}" + (f" x{n} rows" if n > 1 else "") for b, n in list(blanks.items())[:15]))

  print("## (d) saved deliverables (check totals against the rows they cover, and numbers across files)")
  for p, d in saved[:60]:
    print(f"  {rel(p)}: {structure(p, d)}")
  if not saved:
    print("  none saved under the working directory")


if __name__ == "__main__":
  main()
