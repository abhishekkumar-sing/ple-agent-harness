import io, re, glob

def norm(s):
    s = s.replace('\u2019', "'").replace('\u2018', "'")
    s = s.replace('\u201c', '"').replace('\u201d', '"')
    s = s.replace('\u2013', '-').replace('\u2014', '-')
    s = s.replace('\u2212', '-').replace('\u00a0', ' ')
    s = s.replace('/', ' ')            # slash-space variants
    s = re.sub(r'[|:*#\u00b1]', ' ', s)
    s = re.sub(r'[\u2011-\u2015-]', '', s)   # remove hyphens entirely
    s = re.sub(r'\s+', ' ', s)
    return s.lower().strip()

corpus = ''
for f in glob.glob('/filesystem/_scratch/txt/*.txt') + glob.glob('/filesystem/Projects/**/*.txt', recursive=True) + glob.glob('/filesystem/Firm/**/*.txt', recursive=True):
    corpus += '\n' + norm(io.open(f, encoding='utf-8', errors='ignore').read())
for f in ['/filesystem/Firm/Standards/Reference_Cases/fireFoam_transient_controlDict.txt',
          '/filesystem/Projects/CFDME-2025-041_Ocotillo_WUI/Case/verification/three_grid_study_outputs.txt',
          '/filesystem/Projects/CFDME-2025-041_Ocotillo_WUI/Case/logs/log.solve_20251009_attempt3.txt',
          '/filesystem/Projects/CFDME-2025-041_Ocotillo_WUI/Case/logs/log.snappyHexMesh_20251009.txt',
          '/filesystem/Projects/CFDME-2025-041_Ocotillo_WUI/Case/system/controlDict']:
    corpus += '\n' + norm(io.open(f, encoding='utf-8', errors='ignore').read())
for f in glob.glob('/filesystem/Projects/CFDME-2025-041_Ocotillo_WUI/Correspondence/*.eml') + ['/filesystem/20251009_Falk_runtime_projection_basis.eml']:
    corpus += '\n' + norm(io.open(f, encoding='utf-8', errors='ignore').read())

doc = io.open('/filesystem/_scratch/dump.txt', encoding='utf-8').read()
quotes = re.findall(r'"([^"]{12,400})"', doc)
bad = []
for q in sorted(set(quotes)):
    parts = [norm(x) for x in re.split(r'\u2026|\.\.\.', q)]
    parts = [x for x in parts if len(x) >= 10]
    if not parts:
        continue
    misses = [p for p in parts if p not in corpus]
    if misses:
        bad.append((q, misses))
print('quoted spans:', len(set(quotes)), ' UNMATCHED:', len(bad))
for q, misses in bad:
    print('---')
    print('QUOTE:', q[:220])
    for m in misses:
        print('   MISS:', m[:200])
