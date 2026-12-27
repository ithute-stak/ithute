// GenOffice handles arithmetic precedence and grouping. This adapter accepts
// only local cell references and numeric operations, never executable code.
import {parsePivotFormula, evaluatePivotFormula} from './genoffice/pivot-formula'

export type Grid = {cells:Record<string,string>, fx?:Record<string,boolean>}
export const numeric=(s:string)=>/^-?(0|[1-9]\d*)(\.\d+)?$/.test(s) && s.replace(/\D/g,'').length<=15
const ref=/^[A-Z](?:[1-9]\d?|1\d\d|2[0-4]\d|250)$/
function fail(message:string):never {throw Error(message)}

function compile(raw:string) {
  if(!raw.startsWith('=') || raw.length>512 || !/^[a-z0-9 .+*/(),:$-]+$/i.test(raw.slice(1))) fail('#FORMULA!')
  const ranges=new Map<string,{op:string,refs:string[]}>()
  const input=raw.slice(1).toUpperCase().replace(/\$?[A-Z]\$?\d+/g,m=>m.replaceAll('$',''))
  const source=input.replace(/\b(SUM|AVERAGE|COUNT|MIN|MAX)\(([^()]+)\)/g,(_,op:string,args:string)=>{
    const key='@'+ranges.size
    const refs=args.split(',').map(arg=>arg.trim())
    for(const arg of refs) {
      const pair=arg.split(':')
      if(pair.length>2||!pair.every(x=>ref.test(x))) fail('#REF!')
    }
    ranges.set(key,{op,refs})
    return key
  })
  const fields=source.match(/\b[A-Z]\d+\b/g)??[]
  if(!fields.every(x=>ref.test(x))) fail('#REF!')
  const ast=parsePivotFormula(source,[...fields,...ranges.keys()])
  return {ast,ranges}
}

export function supported(s:string) {
  try {compile(s);return true} catch {return false}
}

export function calculate({cells,fx={}}:Grid) {
  const results:Record<string,string>={}
  const stack=new Set<string>()
  let budget=150000
  function read(key:string):number|undefined {
    if(--budget<0||stack.size>=80) fail('#LIMIT!')
    if(!fx[key]) return numeric(cells[key]??'')?Number(cells[key]):undefined
    if(stack.has(key)) fail('#CYCLE!')
    if(key in results) {
      if(results[key].startsWith('#')) fail(results[key])
      return Number(results[key])
    }
    stack.add(key)
    try {
      const {ast,ranges}=compile(cells[key])
      const value=evaluatePivotFormula(ast,field=>{
        const fn=ranges.get(field)
        if(!fn) return read(field)??(cells[field]?fail('#VALUE!'):0)
        let total=0,count=0,min=Infinity,max=-Infinity
        for(const arg of fn.refs) {
          const [a,b=a]=arg.split(':')
          const x=a.charCodeAt(0),y=b.charCodeAt(0),u=+a.slice(1),v=+b.slice(1)
          for(let c=Math.min(x,y);c<=Math.max(x,y);c++) {
            for(let r=Math.min(u,v);r<=Math.max(u,v);r++) {
              const n=read(String.fromCharCode(c)+r)
              if(n===undefined) continue
              total+=n;count++;min=Math.min(min,n);max=Math.max(max,n)
            }
          }
        }
        switch(fn.op) {
          case 'COUNT':return count
          case 'MIN':return count?min:0
          case 'MAX':return count?max:0
          case 'AVERAGE':return count?total/count:fail('#DIV/0!')
          default:return total
        }
      })
      if(value===null) fail('#DIV/0!')
      if(!Number.isFinite(value)) fail('#NUM!')
      results[key]=String(Number(value.toPrecision(15)))
      return Number(results[key])
    } catch(e) {
      results[key]=e instanceof Error&&e.message.startsWith('#')?e.message:'#FORMULA!'
      fail(results[key])
    } finally {stack.delete(key)}
  }
  for(const key of Object.keys(cells)) {
    if(fx[key]) {
      try {read(key)} catch {results[key]??='#LIMIT!'}
    }
  }
  return results
}
