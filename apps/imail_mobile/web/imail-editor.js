// Native browser editing keeps IME, touch selection and undo in the same document.
(() => {
async function preparePicture(file, editor, width) {
  if (!/^image\/(png|jpeg|webp)$/i.test(file.type) || file.size > 15 * 1024 * 1024)
    throw new Error("Choose a PNG, JPEG or WebP file up to 15 MB.");
  const pictures = Array.from(editor.querySelectorAll("img"));
  if (pictures.length >= 8) throw new Error("A message can contain up to eight pictures.");
  const source = new Image();
  source.src = URL.createObjectURL(file);
  try {
    await source.decode();
    const canvas = document.createElement("canvas");
    let scale = Math.min(1, 1200 / Math.max(source.naturalWidth, source.naturalHeight));
    for (let attempt = 0; attempt < 6; attempt++) {
      canvas.width = Math.max(1, Math.round(source.naturalWidth * scale));
      canvas.height = Math.max(1, Math.round(source.naturalHeight * scale));
      const ctx = canvas.getContext("2d");
      if (!ctx) break;
      ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
      const src = file.type === "image/jpeg" ? canvas.toDataURL("image/jpeg", 0.88) : canvas.toDataURL("image/png");
      if (src.length < 672000 && src.startsWith("data:image/")) {
        if (pictures.reduce((n, img) => n + img.src.length, src.length) > 1800000 || editor.innerHTML.length + src.length > 1980000)
          throw new Error("Remove a picture or use a smaller image before inserting another.");
        const picture = document.createElement("img");
        picture.src = src;
        picture.width = Math.min(width, canvas.width);
        picture.alt = "Picture";
        return picture.outerHTML;
      }
      scale *= 0.75;
    }
    throw new Error("Try a smaller picture.");
  } finally {
    URL.revokeObjectURL(source.src);
  }
}
  const tags = new Set('P DIV BR SPAN STRONG B EM I U S STRIKE UL OL LI BLOCKQUOTE A CODE PRE H1 H2 H3 HR SUB SUP'.split(' '));
  const styles = new Set(['fontFamily','fontSize','fontWeight','fontStyle','textDecoration','textDecorationLine','textAlign','color','backgroundColor']);
  const validLink = value => /^(https?:\/\/|mailto:)[^\s<>]+$/i.test(value);
  function clean(source) {
    const template = document.createElement('template');
    template.innerHTML = source;
    const output = document.createElement('div');
    function copy(from, to) {
      for (const node of from.childNodes) {
        if (node.nodeType === 3) { to.append(node.data); continue; }
        if (node.nodeType !== 1 || ['SCRIPT','STYLE','SVG','MATH','IFRAME','OBJECT'].includes(node.tagName)) continue;
        if (node.tagName === 'IMG') {
          const src = node.getAttribute('src') || '';
          if (/^data:image\/(?:png|jpeg);base64,[a-z0-9+/=]+$/i.test(src)) {
            const img = document.createElement('img');
            img.src = src;
            img.alt = 'Picture';
            img.width = Math.min(960, parseInt(node.getAttribute('width'),10) || 480);
            to.append(img);
          }
          continue;
        }
        if (!tags.has(node.tagName)) { copy(node, to); continue; }
        const part = document.createElement(node.localName);
        if (node.tagName === 'A' && validLink(node.getAttribute('href') || '')) part.href = node.getAttribute('href');
        for (const property of styles) {
          const value = node.style[property];
          if (value && /^[a-z0-9 #.,'"()-]+$/i.test(value) && (!value.includes('(') || /^rgb\([\d, ]+\)$/.test(value))) {
            part.style[property] = value;
          }
        }
        copy(node, part);
        to.append(part);
      }
    }
    copy(template.content, output);
    return output.innerHTML;
  }

  const css = `
:host{display:block;height:100%;font:14px Arial,sans-serif;--ink:#183b30;--muted:#547065;--base:#fff;--wash:#f3f7f4;--line:#d9e5dd;--active:#d9ede3;color:var(--ink);background:var(--base);container-type:inline-size}
:host([dark]){--ink:#eff8f2;--muted:#b0cbbd;--base:#12251f;--wash:#1a3028;--line:#315144;--active:#365c49;color-scheme:dark}
*{box-sizing:border-box}
.shell{display:flex;flex-direction:column;height:100%;border:1px solid var(--line);border-radius:16px;overflow:hidden}
.tabs,.bar,.group,footer,.link{display:flex;align-items:center;gap:4px}
.tabs{padding:0 14px;border-bottom:1px solid var(--line);min-height:44px;flex:none}
button,select,input{font:inherit;color:inherit;background:transparent;border:0;border-radius:7px;cursor:pointer;height:34px;flex:none}
button{min-width:34px;padding:0 8px;display:inline-flex;align-items:center;justify-content:center;gap:6px}
button:hover,button[aria-pressed=true]{background:var(--active)}
button:focus-visible,select:focus-visible,input:focus-visible{outline:2px solid #b78a27;outline-offset:-2px}
button svg{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.tabs button{font-weight:600;font-size:13px;height:44px;border-radius:0;color:var(--muted);border-bottom:3px solid transparent;padding:3px 12px 0}
.tabs button[aria-pressed=true]{background:none;border-bottom-color:#caa342;color:var(--ink)}
.tabs .preview{margin-left:auto}
.bar{padding:9px 12px;background:var(--wash);border-bottom:1px solid var(--line);overflow-x:auto;flex:none;scrollbar-width:thin;scrollbar-color:var(--muted) transparent}
.group{flex:none;gap:2px;padding:0 8px;border-right:1px solid var(--line)}
.group:first-child{padding-left:0}.group:last-child{border:0;padding-right:0}
select,.link input{font-size:13px;border:1px solid var(--line);background:var(--base);padding:0 6px}
select{max-width:115px}.link{padding:8px;background:var(--wash);flex-wrap:wrap}.link input{flex:1;min-width:100px;cursor:text}
.link button:first-of-type{background:#0b5639;color:white}
.page{flex:1;min-height:0;overflow:auto;padding:clamp(18px,4.5cqw,60px);line-height:1.65;font-size:16px;outline:0;overflow-wrap:anywhere;white-space:pre-wrap;cursor:text;caret-color:#b98e20}
.page:empty:before{content:attr(data-placeholder);color:var(--muted);pointer-events:none}
.page h1,.page h2,.page h3{line-height:1.25;margin:0 0 .6em}.page p{margin:0 0 .7em}
.page blockquote{padding:6px 16px;margin:12px 0;border-left:3px solid #caa342;background:var(--wash)}
.page img{max-width:100%;height:auto;vertical-align:middle}.page a{color:inherit;text-decoration:underline}.page hr{border:0;border-top:1px solid var(--line)}
footer{padding:0 18px;min-height:34px;flex:none;justify-content:space-between;font-size:12px;color:var(--muted);background:var(--wash);border-top:1px solid var(--line)}
[hidden]{display:none!important}
@container(max-width:600px){.tabs{padding:0 4px;gap:0}.tabs button{padding:3px 8px 0}.bar{padding:5px 6px}.group{padding:0 4px}button{min-width:38px;height:40px}.page{padding:18px}footer{padding:0 12px}.wide{display:none}}
`;
  class MailEditor extends HTMLElement {
    constructor() {
      super();
      const root = this.attachShadow({mode:'open'});
      root.innerHTML = '<style>'+css+'</style><section class="shell"><div class="tabs"></div><div class="bar" role="toolbar" aria-label="Formatting"></div><div class="link" hidden><input type="url" aria-label="Link address" placeholder="https:// or mailto:"><button>Insert</button><button>Cancel</button></div><div class="page" role="textbox" aria-label="Message body" aria-multiline="true" contenteditable="true" spellcheck="true" data-placeholder="Write your message…"></div><footer><span></span><span>iMail  ·  Rich text</span></footer></section>';
      const page=this.page=root.querySelector('.page'), tabs=root.querySelector('.tabs'), bar=this.bar=root.querySelector('.bar'), link=root.querySelector('.link');
      const input=link.querySelector('input');
      const icon=path=>'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+path+'"/></svg>';
      const button=(host,label,html,action)=>{
        const b=document.createElement('button');
        b.type='button'; b.title=label; b.setAttribute('aria-label',label); b.innerHTML=html;
        b.onmousedown=e=>e.preventDefault(); b.onclick=action; host.append(b); return b;
      };
      const group=()=>{const g=document.createElement('div');g.className='group';bar.append(g);return g;};
      const remember=()=>{
        const selection=root.getSelection?.() || window.getSelection();
        if(selection?.rangeCount && page.contains(selection.anchorNode) && page.contains(selection.focusNode)) this.range=selection.getRangeAt(0).cloneRange();
      };
      const restore=()=>{
        page.focus();
        if(this.range && page.contains(this.range.commonAncestorContainer)){
          const s=root.getSelection?.() || window.getSelection();
          s.removeAllRanges();s.addRange(this.range);
        }
      };
      const active=()=>{
        for (const b of bar.querySelectorAll('[data-command]')) b.setAttribute('aria-pressed',String(document.queryCommandState(b.dataset.command)));
      };
      const change=()=>{
        remember(); active();
        this.plain=page.innerText.replace(/\u00a0/g,' ');
        if(page.querySelector('img')){
          const copy=page.cloneNode(true);
          copy.querySelectorAll('img').forEach(img=>img.replaceWith('[Picture]'));
          copy.querySelectorAll('br').forEach(br=>br.replaceWith('\n'));
          copy.querySelectorAll('div,p,li,h1,h2,h3').forEach(block=>block.append('\n'));
          this.plain=copy.textContent.trimEnd();
        }
        this.rich=this.plain.trim() ? clean(page.innerHTML) : '';
        this.stats();
        this.dispatchEvent(new Event('mailchange'));
      };
      const exec=(cmd,arg)=>{
        if(this.hasAttribute('disabled')||this.previewing)return;
        restore();
        document.execCommand('styleWithCSS',false,'true');
        document.execCommand(cmd,false,arg);
        change();
      };
      const tool=(g,title,art,cmd,value)=>{
        const b=button(g,title,art,()=>exec(cmd,value));
        if(['bold','italic','underline','strikeThrough','insertUnorderedList','insertOrderedList','justifyLeft','justifyCenter','justifyRight'].includes(cmd)) b.dataset.command=cmd;
      };
      const select=(g,label,values,cmd)=>{
        const el=document.createElement('select');
        el.title=label;el.setAttribute('aria-label',label);
        for(const [name,value] of Object.entries(values)) el.add(new Option(name,value));
        el.onchange=()=>{exec(cmd,el.value);el.selectedIndex=0;};
        g.append(el);
      };
      const openLink=()=>{remember();link.hidden=false;input.value='';input.focus();};
      const accept=()=>{
        const value=input.value.trim();
        if(!validLink(value)){input.setCustomValidity('Use an http, https or mailto address.');input.reportValidity();return;}
        link.hidden=true;
        if(!this.range || this.range.collapsed){
          const a=document.createElement('a');a.href=value;a.textContent=value;
          exec('insertHTML',a.outerHTML);
        }else exec('createLink',value);
      };
      input.oninput=()=>input.setCustomValidity('');
      input.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();accept();}if(e.key==='Escape'){link.hidden=true;restore();}};
      link.querySelectorAll('button')[0].onclick=accept;
      link.querySelectorAll('button')[1].onclick=()=>{link.hidden=true;restore();};
      function home(){
        let g=group();
        tool(g,'Undo',icon('M9 5L3 11l6 6M3 11h12q6 0 6 7'),'undo');
        tool(g,'Redo',icon('M15 5l6 6-6 6m6-6H9q-6 0-6 7'),'redo');
        g=group();
        tool(g,'Bold','<b style="font-size:17px">B</b>','bold');
        tool(g,'Italic','<i style="font:italic bold 18px Georgia">I</i>','italic');
        tool(g,'Underline','<u style="font-size:16px">U</u>','underline');
        tool(g,'Strikethrough','<s>ab</s>','strikeThrough');
        g=group();
        select(g,'Paragraph style',{'Styles':'p','Normal':'p','Title':'h1','Heading':'h2','Subtitle':'h3','Quote':'blockquote'},'formatBlock');
        select(g,'Font family',{'Font':'Arial',Arial:'Arial',Georgia:'Georgia',Calibri:'Calibri',Verdana:'Verdana',Times:'Times New Roman',Courier:'Courier New'},'fontName');
        select(g,'Font size',{'Size':'3','Small':'2','Body':'3','Large':'4','Extra large':'5','Title':'6'},'fontSize');
        g=group();
        tool(g,'Align left',icon('M3 5h18M3 10h11M3 15h18M3 20h11'),'justifyLeft');
        tool(g,'Center',icon('M3 5h18M7 10h10M3 15h18M7 20h10'),'justifyCenter');
        tool(g,'Align right',icon('M3 5h18M10 10h11M3 15h18M10 20h11'),'justifyRight');
        tool(g,'Bullets',icon('M8 5h13M8 12h13M8 19h13M3 5h.5M3 12h.5M3 19h.5'),'insertUnorderedList');
        tool(g,'Numbering',icon('M9 6h12M9 17h12M3 4h1v5M2 15q3-3 4 0l-4 5h4'),'insertOrderedList');
        g=group();
        button(g,'Insert link',icon('M10 14l4-4M8 9l-4 4a5 5 0 0 0 7 7l4-4M16 15l4-4a5 5 0 0 0-7-7l-4 4'),openLink);
        tool(g,'Clear formatting','Tₓ','removeFormat');
      }
      function color(){
        for (const [title,cmd,colors] of [
          ['Text','foreColor',['#183b30','#087044','#956500','#17529a','#79259b','#b63131','#454545']],
          ['Highlight','hiliteColor',['#ffed9e','#bff0d0','#c6e3ff','#f4d2ff','#ffd5d5']]]) {
          const g=group();g.append(title);
          for(const color of colors)tool(g,title+' '+color,'<span style="display:block;border-radius:50%;width:20px;height:20px;background:'+color+'"></span>',cmd,color);
        }
        tool(group(),'Clear formatting','Clear','removeFormat');
      }
      const picker=document.createElement('input');
      picker.type='file';picker.hidden=true;picker.accept='image/jpeg,image/png,image/webp';
      root.append(picker);
      let pictureWidth=480;
      const place=async file=>{
        try{
          const markup=await preparePicture(file,page,pictureWidth);
          if(page.isConnected&&!this.inert)exec('insertHTML',markup);
        }catch(error){window.alert(error.message);}
      };
      picker.onchange=()=>{if(picker.files[0])place(picker.files[0]);picker.value='';};
      function insert(){
        const g=group();
        button(g,'Insert picture',icon('M3 4h18v16H3zM3 16l5-5 5 5 3-3 5 5M15 8h2v2h-2z')+'Picture',()=>{remember();picker.click();});
        const sizes=document.createElement('select');
        sizes.setAttribute('aria-label','Picture size');
        for(const [name,width] of [['Small',200],['Medium',480],['Large',720]])sizes.add(new Option(name,String(width)));
        sizes.value=String(pictureWidth);sizes.onchange=()=>{pictureWidth=Number(sizes.value);};g.append(sizes);
        button(g,'Insert link','Link',openLink);
        tool(g,'Quote','Quote','formatBlock','blockquote');
        tool(g,'Divider','Divider','insertHorizontalRule');
        tool(g,'Today','Date','insertText',new Date().toLocaleDateString('en-GB',{day:'numeric',month:'long',year:'numeric'}));
        tool(g,'Next steps','Next steps','insertHTML','<h3>Next steps</h3><ol><li>Action required</li><li>Due date</li></ol><p><br></p>');
        tool(g,'Meeting details','Meeting details','insertHTML','<h3>Meeting details</h3><p><b>Date:</b> </p><p><b>Time:</b> </p><p><b>Location:</b> </p>');
      }
      const show=key=>{
        this.previewing=key==='Preview';
        page.contentEditable=String(!this.previewing);
        for(const tab of tabs.children)tab.setAttribute('aria-pressed',String(tab.title===key));
        bar.replaceChildren();bar.hidden=this.previewing;link.hidden=true;
        if(!this.previewing) ({Home:home,Insert:insert,Color:color})[key]();
        root.querySelector('footer span:last-child').textContent=this.previewing?'Preview · Read only':'iMail  ·  Rich text';
        bar.scrollLeft=0;
      };
      for(const name of ['Home','Insert','Color','Preview'])button(tabs,name,name,()=>show(name));
      tabs.lastChild.className='preview';
      show('Home');
      page.oninput=change;
      page.onkeyup=page.onpointerup=page.onblur=()=>{remember();active();};
      page.onpaste=e=>{e.preventDefault();remember();const image=e.clipboardData.files[0];if(image?.type.startsWith('image/')){place(image);return;}exec('insertText',e.clipboardData.getData('text/plain'));};
      page.ondrop=e=>e.preventDefault();
      page.onclick=e=>{if(e.target.closest('a'))e.preventDefault();};
      root.addEventListener('keydown',e=>{
        e.stopPropagation();
        if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&!this.previewing){e.preventDefault();openLink();}
      });
    }
    stats(){
      const n=(this.plain.match(/\S+/g)||[]).length;
      this.shadowRoot.querySelector('footer span').textContent=n+(n===1?' word':' words')+'  ·  '+this.plain.length+' characters';
    }
    setBody(plain,rich){
      this.range=null;
      this.plain=plain;this.rich=clean(rich);
      if(this.rich)this.page.innerHTML=this.rich;else {
        this.page.replaceChildren();
        if(plain)plain.split(/\r?\n/).forEach((line,i)=>{
          if(i)this.page.append(document.createElement('br'));
          this.page.append(line);
        });
      }
      this.stats();
    }
  }
  customElements.define('imail-editor',MailEditor);
})();
