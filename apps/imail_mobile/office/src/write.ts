import {calculate,numeric,Grid} from './formulas'
import {paragraph,Format,Design,slideDesign} from './design'
// Only trusted GenOffice templates are used for output. Never copy uploaded ZIP
// entries, relationships, macros, formulas, or embedded objects into a new file.
import {scanParts, inflateRawWithinCap} from './genoffice/index'
import {templates} from './templates'

const utf = new TextEncoder()
function valid(ok: unknown): asserts ok {
  if (!ok) throw Error('Invalid document')
}
function xml(text:string) {
  valid(typeof text==='string' && !/[\u0000-\u0008\u000b-\u000c\u000e-\u001f\ufffe\uffff\ud800-\udfff]/u.test(text))
  return text.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
}

function crc32(bytes:Uint8Array) {
  let value = -1
  for (const byte of bytes) {
    value ^= byte
    for (let n=0;n<8;n++) value=(value>>>1)^((value&1)?0xedb88320:0)
  }
  return ~value
}

// Stored ZIP entries keep the writer small, deterministic and bounded.
function zip(parts:Map<string,string>) {
  const blocks = Array.from(parts, ([name,s])=>({name:utf.encode(name), data:utf.encode(s)}))
  const length=blocks.reduce((n,b)=>n+76+2*b.name.length+b.data.length,22)
  valid(length<=8*1024*1024)
  const out=new Uint8Array(length), view=new DataView(out.buffer)
  let pos=0
  const word=(v:number)=>{view.setUint16(pos,v,true);pos+=2}
  const long=(v:number)=>{view.setUint32(pos,v,true);pos+=4}
  const put=(b:Uint8Array)=>{out.set(b,pos);pos+=b.length}
  const entries=blocks.map(({name,data})=>{
    const offset=pos
    long(0x04034b50)
    word(20);word(0x800);word(0);word(0);word(33)
    long(crc32(data));long(data.length);long(data.length)
    word(name.length);word(0);put(name);put(data)
    return {offset,name}
  })
  const start=pos
  for(const {offset,name} of entries) {
    long(0x02014b50);word(20);put(out.subarray(offset+4,offset+30))
    word(0);word(0);word(0);long(0);long(offset);put(name)
  }
  const size=pos-start
  long(0x06054b50);word(0);word(0);word(entries.length);word(entries.length)
  long(size);long(start);word(0)
  valid(pos===length)
  return out
}

type Page=Grid & Design & {title:string,text:string,formats?:Format[],align?:string}
function sheet(page:Page) {
  const {cells}=page
  const results=calculate(page)
  const rows=new Map<number,string[]>()
  let right=0,bottom=1
  for(const [ref,value] of Object.entries(cells).sort()) {
    if(value==='') continue
    const m=/^([A-Z])([1-9]\d{0,2})$/.exec(ref)
    valid(m && +m[2]<=250 && value.length<=512)
    const row=+m[2]
    right=Math.max(right,m[1].charCodeAt(0)-65)
    bottom=Math.max(bottom,row)
    const parts=rows.get(row)??[]
    // Preserve leading zeros, long identifiers and formula-like text as strings.
    const result=results[ref]
    if(result!==undefined) valid(!result.startsWith('#'))
    parts.push(result!==undefined ? '<c r="'+ref+'"><f>'+xml(value.slice(1))+'</f><v>'+result+'</v></c>' :
      numeric(value) ? '<c r="'+ref+'"><v>'+value+'</v></c>' :
      '<c r="'+ref+'" t="inlineStr"><is><t xml:space="preserve">'+
      xml(value).replace(/_x(?=[0-9a-fA-F]{4}_)/g,'_x005F_x')+'</t></is></c>')
    rows.set(row,parts)
  }
  const body=[...rows].sort(([a],[b])=>a-b).map(([n,c])=>'<row r="'+n+'">'+c.join('')+'</row>').join('')
  return '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><dimension ref="A1:'+
    String.fromCharCode(65+right)+bottom+'"/><sheetData>'+body+'</sheetData></worksheet>'
}

function shape(title:boolean,text:string,design:ReturnType<typeof slideDesign>) {
  const {layout,accent,ink}=design
  const [x,y,w,h]=layout===2
    ? title?[550000,1850000,4250000,3500000]:[5200000,750000,6400000,5300000]
    : layout===1
    ? [650000,title?1800000:3350000,10800000,title?1450000:2900000]
    : [650000,title?400000:1700000,10800000,title?1250000:4600000]
  const id=title?2:3, size=title?3400:2200
  const lines=text.split('\n')
  valid(lines.length<=99 && lines.every(x=>x.length<=4000))
  const paragraphs=lines.map(line=>'<a:p>'+(layout===1?'<a:pPr algn="ctr"/>':'')+'<a:r><a:rPr lang="en-US" sz="'+size+'" b="'+(title?1:0)+
    '"><a:solidFill><a:srgbClr val="'+(title?accent:ink)+'"/></a:solidFill></a:rPr><a:t>'+
    xml(line)+'</a:t></a:r></a:p>').join('')
  return '<p:sp><p:nvSpPr><p:cNvPr id="'+id+'" name="'+(title?'Title':'Body')+
    '"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="'+x+'" y="'+y+'"/><a:ext cx="'+w+'" cy="'+h+'"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>'+
    '<p:txBody><a:bodyPr><a:normAutofit/></a:bodyPr><a:lstStyle/>'+paragraphs+'</p:txBody></p:sp>'
}

export async function write(kind:keyof typeof templates,pages:Page[]) {
  valid(Object.hasOwn(templates,kind) && Array.isArray(pages) && pages.length>0 &&
    pages.length<=({docx:1,xlsx:20,pptx:80})[kind])
  const bytes=Uint8Array.from(atob(templates[kind]),c=>c.charCodeAt(0))
  const parts=new Map<string,string>()
  for(const p of scanParts(bytes,64)) {
    if(p.name.endsWith('/')) continue
    const raw=bytes.subarray(p.dataStart,p.dataStart+p.csize)
    const data=p.method===0?raw:await inflateRawWithinCap(raw,p.usize)
    valid(data)
    parts.set(p.name,new TextDecoder().decode(data))
  }
  const replace=(key:string,a:string,b:string)=>{
    const s=parts.get(key)!
    valid(s.includes(a))
    parts.set(key,s.replace(a,()=>b))
  }
  if(kind==='docx') {
    const lines=pages[0].text.split('\n')
    valid(lines.length<=1200 && lines.every(l=>l.length<=4000))
    replace('word/document.xml','<w:p/>',lines.map((l,i)=>
      paragraph(pages[0].formats?.[i]??{},pages[0].align??'',xml(l))).join(''))
  } else {
    const excel=kind==='xlsx'
    const root=excel?'xl':'ppt', folder=excel?'worksheets':'slides', prefix=excel?'sheet':'slide'
    const main=excel?'workbook':'presentation'
    const links=root+'/_rels/'+main+'.xml.rels'
    const ids:string[]=[],names=new Set<string>()
    const blank=parts.get('ppt/slides/slide1.xml')!
    pages.forEach((page,i)=>{
      const n=i+1,id=i?'iMail'+n:excel?'rId1':'rId2'
      const name=prefix+n+'.xml',path=root+'/'+folder+'/'+name
      if(excel) {
        const label=page.title
        valid(label.trim() && label.length<=31 && !/[\\/:?*\[\]\r\n\t]|^'|'$/.test(label) && !names.has(label.toUpperCase()))
        names.add(label.toUpperCase())
        ids.push('<sheet name="'+xml(label)+'" sheetId="'+n+'" r:id="'+id+'"/>')
        parts.set(path,sheet(page))
      } else {
        valid(!/[\r\n]/.test(page.title))
        ids.push('<p:sldId id="'+(256+i)+'" r:id="'+id+'"/>')
        const design=slideDesign(page)
        const base=page.theme!==undefined || page.layout!==undefined?blank.replace('<p:cSld>',design.start):blank
        parts.set(path,base.replace('</p:spTree>',()=>shape(true,page.title,design)+shape(false,page.text,design)+'</p:spTree>'))
        parts.set('ppt/slides/_rels/'+name+'.rels',parts.get('ppt/slides/_rels/slide1.xml.rels')!)
      }
      if(i) {
        replace(links,'</Relationships>','<Relationship Id="'+id+'" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'+
          (excel?'worksheet':'slide')+'" Target="'+folder+'/'+name+'"/></Relationships>')
        replace('[Content_Types].xml','</Types>','<Override PartName="/'+path+'" ContentType="application/vnd.openxmlformats-officedocument.'+
          (excel?'spreadsheetml.worksheet':'presentationml.slide')+'+xml"/></Types>')
      }
    })
    replace(root+'/'+main+'.xml',excel?'<sheet name="Sheet1" sheetId="1" r:id="rId1"/>':'<p:sldId id="256" r:id="rId2"/>',ids.join(''))
  }
  return zip(parts)
}
