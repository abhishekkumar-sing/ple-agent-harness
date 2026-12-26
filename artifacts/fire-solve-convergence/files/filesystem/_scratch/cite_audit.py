import io, re, os

BASE='/filesystem/Projects/CFDME-2025-041_Ocotillo_WUI/'
FILES={
 'S': BASE+'Case/logs/log.solve_20251009_attempt3.txt',
 'N': BASE+'Case/logs/log.snappyHexMesh_20251009.txt',
 'T': BASE+'Case/verification/three_grid_study_outputs.txt',
 'A': BASE+'Case/system_archive/OAS_case_setup_from_DWA.txt',
 'D': '/filesystem/Projects/CFDME-2024-018_DryWash_Aero/Case/DWA_highaltitude_case_setup.txt',
}
L={k:io.open(v,encoding='utf-8',errors='replace').read().split('\n') for k,v in FILES.items()}
HINTS=[('log.solve','S'),('attempt3','S'),('three_grid_study','T'),('snappy','N'),('snappyHexMesh','N'),
       ('OAS_case_setup_from_DWA','A'),('DWA_highaltitude','D'),('DWA case file','D'),('controlDict','P')]

d=io.open('/filesystem/_scratch/dump.txt',encoding='utf-8').read()
out=io.open('/filesystem/_scratch/cite_audit.txt','w',encoding='utf-8')
n=0
for m in re.finditer(r'(lines?)\s+(\d[\d,\s\-–]*)', d):
    ctx=d[max(0,m.start()-420):m.start()]
    key='S'
    pos=-1
    for h,k in HINTS:
        p=ctx.rfind(h)
        if p>pos: pos, key = p, k
    nums=[]
    for part in re.split(r'[,;]\s*|\s+', m.group(2).strip()):
        mm=re.match(r'^(\d+)(?:[–-](\d+))?$', part)
        if mm:
            a=int(mm.group(1)); b=int(mm.group(2) or a)
            nums += list(range(a,b+1)) if b-a<6 else [a,b]
    claim=d[max(0,m.start()-110):m.start()].replace('\n',' ')[-110:]
    out.write('\n=== %s %s  <<< %s\n' % (key, m.group(2).strip(), claim))
    if key=='P':
        out.write('    (controlDict — not line-checked)\n'); continue
    for x in nums[:8]:
        arr=L[key]
        out.write('  %4s: %s\n' % (x, arr[x-1][:120] if 0<x<=len(arr) else 'OUT OF RANGE (%d lines)'%len(arr)))
    n+=1
out.write('\ntotal citations scanned: %d\n'%n)
out.close(); print('wrote cite_audit.txt, citations:',n)
