"""List the task's files within a character budget, run by the harness in the task container.

Usage: python3 inventory.py BUDGET_CHARS ROOT...

Scans each existing ROOT (nested or repeated roots once), skipping task tool
servers (a folder holding mcp.json; the harness offers those as tools). Prints
example, template, schema and contract files, file names with revision
markers, then every file with its size. When that list is over budget, the
folders with the most files are collapsed into one summary line each (count,
extensions, sample names) until it fits, so small folders such as drawings
stay listed.
"""

from __future__ import annotations

import os
import re
import sys

SKIP_DIRS = {"__pycache__", ".git", ".venv", "node_modules", ".apps_data"}
EXAMPLE = re.compile(r"example|template|sample|schema|contract|spec", re.I)
REVISION = re.compile(r"rev[ _.-]?[0-9a-z]\b|superseded|addend|_v[0-9]|draft|final|issued", re.I)


def roots_of(paths: list[str]) -> list[str]:
  """Existing real paths, dropping any inside another."""
  real = sorted({os.path.realpath(p) for p in paths if os.path.isdir(p)})
  return [r for r in real if not any(r != o and r.startswith(o.rstrip("/") + "/") for o in real)]


def files_under(roots: list[str]) -> dict[str, list[tuple[int, str]]]:
  folders: dict[str, list[tuple[int, str]]] = {}
  for top in roots:
    for root, subdirs, files in os.walk(top):
      if "mcp.json" in files and root != top:
        subdirs[:] = []
        continue
      subdirs[:] = sorted(d for d in subdirs if d not in SKIP_DIRS)
      for f in sorted(files):
        p = os.path.join(root, f)
        try:
          folders.setdefault(root, []).append((os.path.getsize(p), p))
        except OSError:
          continue
  return folders


def capped(lines: list[str], limit: int = 2500) -> str:
  """Joins lines up to `limit` characters, noting how many were left out."""
  out, size = [], 0
  for line in lines:
    if size + len(line) + 1 > limit:
      return "\n".join(out + [f"... and {len(lines) - len(out)} more"])
    out.append(line)
    size += len(line) + 1
  return "\n".join(out)


def main() -> None:
  budget, roots = int(sys.argv[1]), roots_of(sys.argv[2:] or ["."])
  folders = files_under(roots)
  paths = [p for v in folders.values() for _, p in v]
  print("## Example, template, schema and contract files")
  print(capped([p for p in paths if EXAMPLE.search(os.path.basename(p))]))
  print("## Revision markers in file names")
  print(capped([p for p in paths if REVISION.search(os.path.basename(p))]))

  def listed(d):
    return [f"{size}\t{p}" for size, p in folders[d]]

  def summary(d):
    exts: dict[str, int] = {}
    for _, p in folders[d]:
      e = os.path.splitext(p)[1].lower() or "(none)"
      exts[e] = exts.get(e, 0) + 1
    sample = ", ".join(os.path.basename(p) for _, p in folders[d][:3])
    kinds = ", ".join(f"{n} {e}" for e, n in sorted(exts.items(), key=lambda x: -x[1]))
    return [f"[{d}/: {len(folders[d])} files ({kinds}), e.g. {sample}]"]

  collapsed: set[str] = set()

  def render():
    return [line for d in sorted(folders) for line in (summary(d) if d in collapsed else listed(d))]

  lines = render()
  for d in sorted(folders, key=lambda d: -len(folders[d])):
    if len("\n".join(lines)) <= budget:
      break
    collapsed.add(d)
    lines = render()
  print(f"## Files (bytes, path) under {', '.join(roots)}: {len(paths)} files in {len(folders)} folders"
        + (f"; {len(collapsed)} large folders summarized" if collapsed else ""))
  print("\n".join(lines))


if __name__ == "__main__":
  main()
