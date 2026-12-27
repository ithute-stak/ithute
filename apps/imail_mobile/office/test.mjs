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
