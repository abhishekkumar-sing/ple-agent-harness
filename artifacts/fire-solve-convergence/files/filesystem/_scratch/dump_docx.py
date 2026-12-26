import docx, io
d = docx.Document('/filesystem/CFDME-2025-041_transient_solve_disposition_revA.docx')
out = []
body = d.element.body
from docx.table import Table
from docx.text.paragraph import Paragraph
ti = 0
for child in body.iterchildren():
    tag = child.tag.split('}')[-1]
    if tag == 'p':
        p = Paragraph(child, d)
        out.append(p.text)
    elif tag == 'tbl':
        t = Table(child, d)
        out.append('--- TABLE %d ---' % ti)
        for r in t.rows:
            out.append(' | '.join(c.text.replace('\n', ' ') for c in r.cells))
        out.append('--- END TABLE %d ---' % ti)
        ti += 1
io.open('/filesystem/_scratch/dump.txt', 'w', encoding='utf-8').write('\n'.join(out))
print('paras', len(d.paragraphs), 'tables', len(d.tables), 'chars', sum(len(x) for x in out))
for s in d.sections:
    print('page %.2f x %.2f in  margins L%.2f R%.2f T%.2f B%.2f' % (
        s.page_width.inches, s.page_height.inches, s.left_margin.inches,
        s.right_margin.inches, s.top_margin.inches, s.bottom_margin.inches))
    print('header paras:', [p.text for p in s.header.paragraphs])
    print('footer paras:', [p.text for p in s.footer.paragraphs])
