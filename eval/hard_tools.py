"""The report.docx of a Word task: made, read and put right."""
import re
from PIL import Image
def make_doc(doc,d):
    im=d/'sample.png'
    Image.new('RGB',(72,36),'teal').save(im)
    doc.Content.Text='Index\r'+''.join(f'Section {i}\rMaterial {i}.\r'+('Material 4.\r' if i==4 else '') for i in range(1,7))
    def loc(s):
        i=doc.Content.Text.index(s)
        return doc.Range(i,i+len(s))
    for i in range(1,7):
        a=loc(f'Section {i}')
        a.Style=-2
        a.Font.Size=11+i
        a.ParagraphFormat.PageBreakBefore=i>1
    loc('Material 6.').Font.Italic=True
    doc.InlineShapes.AddPicture(str(im),False,True,doc.Range(loc('Material 5.').End,loc('Material 5.').End))
    doc.Footnotes.Add(doc.Range(loc('Material 6.').End,loc('Material 6.').End),Text='Source A')
    doc.Footnotes(1).Range.Text='Source A'
    t=doc.Tables.Add(doc.Range(doc.Content.End-1,doc.Content.End-1),1,1)
    t.Cell(1,1).Range.Text='Keep'
    doc.TablesOfContents.Add(doc.Range(0,0),True,1,1)
def sections(doc):
    return [p for p in doc.Paragraphs if re.match(r'^Section \d+\r$',p.Range.Text)]
def word_action(doc,op,v):
    if op=='heading':
        for p in sections(doc):
            p.Range.Font.Size=int(v)
            p.Range.Font.Bold=True
    elif op=='move':
        i,j=map(int,v.split())
        ps={int(p.Range.Text.split()[1]):p for p in sections(doc)}
        if not 1<=i<=4 or not 1<=j<=4 or i==j:raise ValueError('only plain-text sections may move')
        src=doc.Range(ps[i].Range.Start,ps[i].Range.Next(4).End)
        point=ps[j].Range.Next(4).End
        if point==src.Start:return
        a,b=src.Start,src.End
        doc.Range(point,point).FormattedText=src.FormattedText
        offset=(b-a) if point<a else 0
        doc.Range(a+offset,b+offset).Delete()
    elif op=='dedup':
        prev=None
        for p in list(doc.Paragraphs):
            line=p.Range.Text
            if prev==line and line.strip():p.Range.Delete()
            prev=line
    elif op=='toc':doc.TablesOfContents(1).Update()
    else:raise ValueError('unknown command')
