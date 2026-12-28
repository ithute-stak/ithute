export type Format={bold?:boolean,italic?:boolean,underline?:boolean,size?:number,color?:string,highlight?:boolean}
export type Design={theme?:number,layout?:number}
export const themes=[
  ['FFFFFF','145948','243831'],['10263B','91E5CF','FFFFFF'],
  ['FFF1DE','9D3817','45271E'],['34244D','FAD18D','FFF5FF']
]
export const alignments=['left','center','right','both']
export function paragraph(style:Format,align:string,escaped:string) {
  const size=Number(style.size)
  const props=[
    style.bold?'<w:b/>':'',style.italic?'<w:i/>':'',
    /^[A-F0-9]{6}$/.test(style.color??'')?'<w:color w:val="'+style.color+'"/>':'',
    Number.isInteger(size)&&size>=8&&size<=48?'<w:sz w:val="'+size*2+'"/>':'',
    style.highlight?'<w:highlight w:val="yellow"/>':'',
    style.underline?'<w:u w:val="single"/>':''
  ].join('')
  return '<w:p>'+(alignments.includes(align)?'<w:pPr><w:jc w:val="'+align+'"/></w:pPr>':'')+
    '<w:r>'+(props?'<w:rPr>'+props+'</w:rPr>':'')+
    '<w:t xml:space="preserve">'+escaped+'</w:t></w:r></w:p>'
}

export function slideDesign(page:Design) {
  const theme=Number(page.theme??0),layout=Number(page.layout??0)
  if(!themes[theme]||![0,1,2].includes(layout)) throw Error('Unknown design')
  const [bg,accent,ink]=themes[theme]
  const start='<p:cSld name="iMail-'+theme+'-'+layout+'"><p:bg><p:bgPr><a:solidFill><a:srgbClr val="'+bg+
    '"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
  return {start,accent,ink,layout}
}
