"""Small, synthetic OPC packages. Never use live mailbox data in these tests."""
import io
from zipfile import ZipFile, ZIP_DEFLATED

def package(kind, case='normal'):
    buf = io.BytesIO()
    with ZipFile(buf, 'w', ZIP_DEFLATED) as z:
        main, fmt = {
            'docx': ('word/document.xml', 'wordprocessingml.document'),
            'xlsx': ('xl/workbook.xml', 'spreadsheetml.sheet'),
            'pptx': ('ppt/presentation.xml', 'presentationml.presentation')
        }[kind]
        z.writestr('[Content_Types].xml', f'<Types><Override PartName="/{main}" ContentType="application/vnd.openxmlformats-officedocument.{fmt}.main+xml"/></Types>')
        z.writestr('_rels/.rels', f'<Relationships><Relationship Type="urn:test/officeDocument" Target="{main}"/></Relationships>')
        if kind == 'docx':
            z.writestr(main, ('<!DOCTYPE doc>' if case=='doctype' else '') +
                '<w:document xmlns:w="urn:test"><w:body><w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Quarterly report</w:t></w:r></w:p>'
                '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Revenue</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body></w:document>')
        if kind == 'xlsx':
            z.writestr(main, '<workbook xmlns:r="urn:test"><sheets><sheet name="Figures" r:id="s"/><sheet name="Private" state="hidden" r:id="x"/></sheets></workbook>')
            z.writestr('xl/_rels/workbook.xml.rels','<Relationships><Relationship Id="s" Target="/xl/worksheets/one.xml"/><Relationship Id="strings" Target="sharedStrings.xml"/></Relationships>')
            z.writestr('xl/sharedStrings.xml','<sst><si><t>Salary &amp; tax</t></si></sst>')
            z.writestr('xl/worksheets/one.xml','<worksheet><sheetData><row r="3"><c r="A3" t="s"><v>0</v></c><c r="C3"><f>1+1</f><v>2</v></c><c r="D3"><f>1+2</f></c></row></sheetData></worksheet>')
        if kind == 'pptx':
            z.writestr(main, '<p:presentation xmlns:p="urn:p" xmlns:r="urn:r"><p:sldIdLst><p:sldId r:id="b"/><p:sldId r:id="a"/></p:sldIdLst></p:presentation>')
            z.writestr('ppt/_rels/presentation.xml.rels','<Relationships><Relationship Id="a" Target="slides/one.xml"/><Relationship Id="b" Target="slides/two.xml"/></Relationships>')
            for name in ['one','two']:
                z.writestr(f'ppt/slides/{name}.xml',f'<slide><p><r><t>Topic {name}</t></r></p></slide>')
        if case == 'oversized':
            z.writestr('word/media/big', b'a' * (8 * 1024 * 1024 + 1))
        if case == 'macro':
            z.writestr('word/vbaProject.bin',b'dummy')
    return buf.getvalue()

if __name__ == '__main__':
    import json,base64
    samples={k:package(k) for k in ('docx','xlsx','pptx')}
    samples.update({c:package('docx',c) for c in ('oversized','macro','doctype')})
    print(json.dumps({k:base64.b64encode(v).decode() for k,v in samples.items()}))
