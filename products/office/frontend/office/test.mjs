import { test } from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { runInNewContext } from 'node:vm'

const files=JSON.parse(execFileSync('python3',['fixtures.py']))
const worker=readFileSync('../web/office/preview.js','utf8')
async function preview(sample,kind=sample) {
  let reply
  const self={postMessage:v=>{reply=v}}
  runInNewContext(worker,{self,TextDecoder,TextEncoder,ReadableStream,DecompressionStream})
  await self.onmessage({data:{kind,bytes:Uint8Array.from(Buffer.from(files[sample]||'','base64'))}})
  return reply && JSON.parse(reply)
}
test('Word headings and tables',async()=>{
  const {blocks}=(await preview('docx')).sections[0]
  assert.equal(blocks[0].kind,'heading')
  assert.equal(blocks[0].text,'Quarterly report')
  assert.equal(blocks[1].rows[0][0],'Revenue')
})
test('visible sheets, shared strings, sparse cells and saved values only',async()=>{
  const {sections}=await preview('xlsx')
  assert.equal(sections.length,1)
  assert.deepEqual(sections[0].blocks[0].rows[1],['3','Salary & tax','','2','[No cached value]'])
})
test('presentation relationship order',async()=>{
  assert.deepEqual((await preview('pptx')).sections.map(s=>s.blocks[0].text),['Topic two','Topic one'])
})
for (const sample of ['corrupt','xlsx','oversized','macro','doctype']) {
  test('reject '+sample+' as Word',async()=>assert.equal(await preview(sample,'docx'),''))
}

async function call(data) {
  let reply
  const self={postMessage:v=>{reply=v}}
  runInNewContext(worker,{self,TextDecoder,TextEncoder,ReadableStream,DecompressionStream,atob})
  await self.onmessage({data})
  return reply
}
const page=(title='',text='',cells={})=>({title,text,cells})
for(const [kind,pages] of Object.entries({
  docx:[page('','Office <test> & $&\n\n Second line ')],
  xlsx:[page('Report','',{B3:'001',D5:'120',A1:'=1+1',Z250:'_x1234_'}),page('2026 & 2027','',{C2:'Maseru'})],
  pptx:[page('Slide 1','Introduction\n\nBody'),page('','Next steps')],
})) {
  test(kind+' create, edit and reopen',async()=>{
    for(const value of ['One','Two']){
      if(kind==='xlsx')pages[0].cells.C1=value
      else pages[0].text+='\n'+value
      const bytes=await call({kind,action:'save',model:JSON.stringify(pages)})
      assert.ok(bytes.length>200)
      assert.deepEqual(JSON.parse(await call({kind,action:'edit',bytes})),pages)
    }
  })
  test(kind+' imports synthetic attachments',async()=>{
    const bytes=Uint8Array.from(Buffer.from(files[kind],'base64'))
    const model=await call({action:'edit',kind,bytes})
    assert.ok((await call({kind,action:'save',model})).length>200)
  })
}
test('reject unsafe sheets and clipped exports',async()=>{
  for(const pages of [[page('X'),page('x')],[page('X/Y')],[page('X','',{A251:'1'})]]) {
    assert.equal(await call({kind:'xlsx',action:'save',model:JSON.stringify(pages)}),'')
  }
  assert.equal(await call({kind:'docx',action:'save',model:JSON.stringify([page('','x'.repeat(4001))])}),'')
})

test('live GenOffice arithmetic, aggregate ranges, dependencies and cached Excel results',async()=>{
  const p=page('Sales','',{A1:'10',A2:'20',B1:'=SUM(A1:A2)',B2:'=(B1+5)*2',C1:'=AVERAGE(A1:A2)',C2:'=COUNT(A1:B2)',D1:'=MIN(A1,A2)+MAX(A1:A2)',D2:'=1+1'})
  p.fx={B1:true,B2:true,C1:true,C2:true,D1:true}
  const stats=async()=>JSON.parse(await call({action:'calculate',model:JSON.stringify(p)}))
  assert.deepEqual(await stats(),{B1:'30',B2:'70',C1:'15',C2:'4',D1:'30'})
  p.cells.A2='40'
  assert.equal((await stats()).B2,'110')
  const bytes=await call({action:'save',kind:'xlsx',model:JSON.stringify([p])})
  assert.ok(bytes.length>200)
  assert.deepEqual(JSON.parse(await call({action:'edit',kind:'xlsx',bytes})),[p])
  assert.equal(JSON.parse(await call({kind:'xlsx',bytes})).sections[0].blocks[0].rows[2][2],'110')
})

test('no unsafe, erroneous or circular Excel export',async()=>{
  for(const f of ['=A1','=1/0','=A251','=SUM(A1:Z250)','=Book!A1','=HYPERLINK("bad")','=1+','=WEBSERVICE(A2)']){
    const p={...page('Sales','',{A1:f}),fx:{A1:true}}
    assert.match(JSON.parse(await call({action:'calculate',model:JSON.stringify(p)})).A1,/^#/)
    assert.equal(await call({kind:'xlsx',action:'save',model:JSON.stringify([p])}),'')
  }
})
test('Word paragraph formatting and slide-specific designs survive reopening',async()=>{
  for(const [kind,pages] of [
    ['docx',[{...page('','Heading\nBody'),align:'center',formats:[{size:28,color:'145948',bold:true},{italic:true,highlight:true,underline:true}]}]],
    ['pptx',[{...page('Cover','Intro'),theme:1,layout:1},{...page('Review','Content'),theme:3,layout:2}]],
  ]) {
    const bytes=await call({kind,action:'save',model:JSON.stringify(pages)})
    assert.deepEqual(JSON.parse(await call({kind,action:'edit',bytes})),pages)
  }
})
