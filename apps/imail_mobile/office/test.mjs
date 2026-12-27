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
