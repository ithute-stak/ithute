import {calculate,supported} from './formulas'
import {Format,Design,alignments} from './design'
import {write} from './write'
// GenOffice's archive and OPC primitives run off the UI thread. Only inert values
// cross the worker boundary. No DOM, network, formula engine or HTML rendering.
import { SaxesParser } from 'saxes'
import { scanParts, inflateRawWithinCap } from './genoffice/index'
import { resolveTarget } from './genoffice/opc'
import { builtinDateFormat, classifyFormatCode, formatSerial } from './genoffice/xlsx-dates'
import { decodeXlsxEscapes } from './genoffice/xlsx-escapes'

const MB = 1024 * 1024
type Element = {name:string, attrs:Record<string,string>, children:Element[], value:string}
type Block = {format?:Format,align?:string,kind:string, text?:string, rows?:string[][]}
type Section = Design & {fx?:Record<string,boolean>,label:string, blocks:Block[]}

function check(ok: unknown): asserts ok {
  if (!ok) throw Error('Unsupported document')
}

function xml(data: Uint8Array): Element {
  const parser = new SaxesParser()
  const stack: Element[] = [{name:'', attrs:{}, children:[], value:''}]
  let count = 0
  parser.on('doctype', () => { throw Error('DTD') })
  parser.on('opentag', tag => {
    check(++count <= 85000 && stack.length < 64)
    const name = tag.name.split(':').pop()!
    const node: Element = {name, attrs:tag.attributes, children:[], value:''}
    stack.at(-1)!.children.push(node)
    stack.push(node)
  })
  const text = (s:string) => { stack.at(-1)!.value += s }
  parser.on('text',text)
  parser.on('cdata',text)
  parser.on('closetag', () => {stack.pop()})
  parser.write(new TextDecoder('utf-8',{fatal:true}).decode(data)).close()
  return stack[0].children[0]
}

const child = (e:Element|undefined,name:string) => e?.children.find(c=>c.name===name)
const val = (e?:Element) => e?.attrs['w:val'] ?? e?.attrs.val
function* descendants(e:Element,name:string):Generator<Element> {
  for (const c of e.children) {
    if (['del','moveFrom','Fallback','rPh'].includes(c.name)) continue
    if (c.name==='r' && child(child(c,'rPr'),'vanish')) continue
    if (c.name===name) yield c
    else yield* descendants(c,name)
  }
}
function paragraphStyle(p:Element) {
  const r=child(child(p,'r'),'rPr')
  const fmt:Format={}
  const color=val(child(r,'color'))
  const size=Number(val(child(r,'sz')))/2
  const align=val(child(child(p,'pPr'),'jc'))
  for(const [name,key] of [['b','bold'],['i','italic'],['u','underline']] as const) {
    const flag=child(r,name)
    if(flag && !['false','none','off','0'].includes(val(flag)??'')) fmt[key]=true
  }
  if(color&&/^[0-9a-f]{6}$/i.test(color)) fmt.color=color.toUpperCase()
  if(Number.isInteger(size)&&size>=8&&size<=48) fmt.size=size
  if(val(child(r,'highlight'))==='yellow') fmt.highlight=true
  return {format:fmt,align:align && alignments.includes(align)?align:undefined}
}
function content(e:Element):string {
  if (e.name==='t') return e.value
  if (e.name==='br') return '\n'
  if (e.name==='tab') return '\t'
  if (['del','moveFrom','Fallback','rPh'].includes(e.name) ||
      (e.name==='r' && child(child(e,'rPr'),'vanish'))) return ''
  return e.children.map(content).join('')
}

async function preview(bytes:Uint8Array,kind:string,editing=false) {
  check(bytes.length<=8*MB && bytes[0]===80 && bytes[1]===75)
  const parts = new Map<string, ReturnType<typeof scanParts>[number]>()
  let size = 0, budget = 24*MB, remaining=240000, clipped=false
  const sections:Section[]=[]
  for (const part of scanParts(bytes,2048)) {
    const key=part.name
    check(!parts.has(key) && !/vbaproject\.bin$|\\|(^|\/)\.\.(\/|$)/i.test(key))
    check(part.usize<=8*MB && (size+=part.usize)<=24*MB)
    parts.set(key,part)
  }
  async function read(key:string) {
    const p=parts.get(key)
    check(p && p.usize<=4*MB && (budget-=p.usize)>=0 && /\.(xml|rels)$/i.test(key))
    const raw=bytes.subarray(p.dataStart,p.dataStart+p.csize)
    const data=p.method===0 ? raw : p.method===8 ? await inflateRawWithinCap(raw,p.usize) : null
    check(data && data.length===p.usize)
    return xml(data)
  }
  async function links(key:string) {
    const rel=key ? key.replace(/[^/]+$/, '_rels/$&.rels') : '_rels/.rels'
    const map=new Map<string,string>()
    for (const r of (await read(rel)).children) {
      if (r.name!=='Relationship'||r.attrs.TargetMode==='External') continue
      if (!key && !r.attrs.Type?.endsWith('/officeDocument')) continue
      const path=resolveTarget(key,r.attrs.Target)
      if (path) map.set(key ? r.attrs.Id : 'main',path)
    }
    return map
  }
  const main=(await links('')).get('main')
  check(main)
  const expected:Record<string,string>={docx:'wordprocessingml.document',xlsx:'spreadsheetml.sheet',pptx:'presentationml.presentation'}
  const type=(await read('[Content_Types].xml')).children.find(e=>e.attrs.PartName==='/'+main)?.attrs.ContentType
  check(expected[kind] && type==='application/vnd.openxmlformats-officedocument.'+expected[kind]+'.main+xml')
  const root=await read(main)
  function take(s:string,limit=4000) {
    const result=s.slice(0,Math.min(limit,remaining))
    if (result.length<s.length) clipped=true
    remaining-=result.length
    return result
  }
  if (kind==='docx') {
    const body=child(root,'body')
    check(body)
    const blocks:Block[]=[]
    function flow(e:Element) {
      for (const c of e.children) {
        if (!remaining||blocks.length>=1200) {clipped=true;break}
        if (c.name==='p') {
          const text=editing?content(c):content(c).trim()
          const props=child(c,'pPr')
          const style=val(child(props,'pStyle'))||''
          if (editing||text) blocks.push({...paragraphStyle(c),kind:/^(heading|title)/i.test(style)?'heading':'paragraph',
            text:take((!editing&&child(props,'numPr')?'• ':'')+text)})
        } else if (c.name==='tbl') {
          const rows:string[][]=[]
          for (const tr of c.children.filter(x=>x.name==='tr')) {
            if (rows.length>=200 || !remaining) {clipped=true;break}
            const cells=tr.children.filter(x=>x.name==='tc')
            if(cells.length>24) clipped=true
            if(cells.length) rows.push(cells.slice(0,24).map(tc=>take([...descendants(tc,'p')].map(content).join('\n'),512)))
          }
          if (rows.length) blocks.push({kind:'table',rows})
        } else if (['sdt','sdtContent','ins','customXml'].includes(c.name)) flow(c)
      }
    }
    flow(body)
    sections.push({label:'Document',blocks})
  } else {
    const rels=await links(main)
    function target(e:Element) {
      const path=rels.get(e.attrs['r:id'])
      check(path)
      return path
    }
    if(kind==='pptx') {
      const slides=child(root,'sldIdLst')
      check(slides)
      let number=0
      for(const item of slides.children.filter(e=>e.name==='sldId')) {
        number++
        if(number>80||!remaining) {clipped=true;break}
        const slide=await read(target(item))
        if(slide.attrs.show==='0'||slide.attrs.show==='false') continue
        const blocks:Block[]=[]
        for(const p of descendants(slide,'p')) {
          if(blocks.length>=100||!remaining){clipped=true;break}
          const s=editing?content(p):content(p).trim()
          if(editing||s) blocks.push({kind:blocks.length?'paragraph':'heading',text:take(s)})
        }
        const marker=/^iMail-([0-3])-([0-2])$/.exec(child(slide,'cSld')?.attrs.name??'')
        sections.push({label:'Slide '+number,blocks,...(marker?{theme:+marker[1],layout:+marker[2]}:{})})
      }
    } else {
      const strings:string[]=[]
      const pathOf=(suffix:string)=>[...rels.values()].find(path=>path.endsWith('/'+suffix))
      const shared=pathOf('sharedStrings.xml'), styles=pathOf('styles.xml')
      if(shared) for(const si of descendants(await read(shared),'si')) strings.push(content(si))
      const formats=new Map<number,string>()
      const style=styles?await read(styles):undefined
      for(const fmt of child(style,'numFmts')?.children??[]) formats.set(+fmt.attrs.numFmtId,fmt.attrs.formatCode)
      const dates=(child(style,'cellXfs')?.children??[]).map(x=>{
        const id=+x.attrs.numFmtId
        return builtinDateFormat(id)??classifyFormatCode(formats.get(id)??'')
      })
      const epoch=['true','1'].includes(child(root,'workbookPr')?.attrs.date1904??'')
      const sheets=child(root,'sheets')
      check(sheets)
      for(const sheet of sheets.children.filter(e=>e.name==='sheet')) {
        if(sheet.attrs.state && sheet.attrs.state!=='visible') continue
        if(sections.length>=20||!remaining){clipped=true;break}
        const ws=await read(target(sheet))
        const fx:Record<string,boolean>={}
        const rows:string[][]=[]
        let width=0
        for(const row of child(ws,'sheetData')?.children??[]) {
          if(row.name!=='row'||['1','true'].includes(row.attrs.hidden)) continue
          if(rows.length>=250||!remaining){clipped=true;break}
          const values=[row.attrs.r??String(rows.length+1)]
          for(const cell of row.children.filter(x=>x.name==='c')) {
            const ref=/^([A-Z]{1,3})\d+$/.exec(cell.attrs.r)
            const col=ref?[...ref[1]].reduce((i,c)=>26*i+c.charCodeAt(0)-64,0):values.length
            if(col>26){clipped=true;continue}
            const v=child(cell,'v')?.value
            const date=dates[+(cell.attrs.s??0)]
            let value=v??''
            switch(cell.attrs.t) {
              case 's': value=decodeXlsxEscapes(strings[Number(v)]??'');break
              case 'inlineStr': value=decodeXlsxEscapes(content(cell));break
              case 'b': value=v==='1'?'TRUE':'FALSE';break
              case 'n': case undefined:
                if(date && v) value=formatSerial(Number(v),date,epoch)??v
            }
            const f=child(cell,'f')
            if(!v && f) value='[No cached value]'
            if(editing&&f&&!f.attrs.t&&supported('='+f.value)) {
              value='='+f.value
              fx[String.fromCharCode(64+col)+values[0]]=true
            }
            while(values.length<col) values.push('')
            values[col]=take(value,512)
            width=Math.max(width,col)
          }
          if(values.length>1) rows.push(values)
        }
        if(rows.length) rows.unshift(['',...Array.from({length:width},(_,i)=>String.fromCharCode(65+i))])
        sections.push({...(Object.keys(fx).length?{fx}:{}),label:take(sheet.attrs.name||'Worksheet',80),blocks:rows.length?[{kind:'grid',rows}]:[]})
      }
    }
  }
  check(sections.length)
  return {sections,clipped}
}

function draft(kind:string, model:{sections:Section[],clipped:boolean}) {
  check(!model.clipped)
  return model.sections.map(section=>{
    const cells:Record<string,string>={}
    const lines:string[]=[]
    const formats:Format[]=[]
    let align:string|undefined
    for(const block of section.blocks) {
      if(block.kind==='grid') {
        for(const [row,...values] of block.rows!.slice(1)) {
          check(/^[1-9]\d{0,2}$/.test(row) && +row<=250)
          values.forEach((v,i)=>{
            const key=String.fromCharCode(65+i)+row
            if(!v) return
            check(!(key in cells))
            cells[key]=v
          })
        }
      } else if(block.rows) {
        for(const row of block.rows) lines.push(row.join('\t'))
      } else {
        if(block.format) formats[lines.length]=block.format
        align??=block.align
        lines.push(block.text??'')
      }
    }
    const title=kind==='pptx'?lines.shift()??'':kind==='xlsx'?section.label:''
    return {title,text:lines.join('\n'),cells,
      ...(section.fx?{fx:section.fx}:{}),
      ...(section.theme!==undefined?{theme:section.theme,layout:section.layout}:{}),
      ...(formats.some(f=>Object.keys(f).length)?{formats:Array.from(formats,f=>f??{})}:{}),
      ...(align?{align}:{})}
  })
}

self.onmessage=async ({data})=>{
  try {
    if(data.action==='calculate') {
      check(data.model.length<=1500000)
      self.postMessage(JSON.stringify(calculate(JSON.parse(data.model))))
    } else if(data.action==='save') {
      const pages=JSON.parse(data.model)
      check(data.model.length<=1500000)
      const result=await write(data.kind,pages)
      // Reject output that would be clipped or unreadable on the next edit.
      const readBack=draft(data.kind,await preview(result,data.kind,true))
      for(const [i,p] of readBack.entries()) {
        const original=pages[i]
        for(const ref of Object.keys(original.fx??{})) if(original.fx[ref]) check(p.fx?.[ref])
        if(original.theme!==undefined) check(original.theme===p.theme)
        if(original.layout!==undefined) check(original.layout===p.layout)
        check(p.text===original.text && p.title===original.title)
        for(const [ref,value] of Object.entries(original.cells)) check((p.cells[ref]??'')===value)
      }
      check(readBack.length===pages.length)
      self.postMessage(result)
    } else {
      const model=await preview(data.bytes,data.kind,data.action==='edit')
      self.postMessage(JSON.stringify(data.action==='edit'?draft(data.kind,model):model))
    }
  } catch { self.postMessage('') }
}
