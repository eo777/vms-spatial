"use strict";
(async()=>{
 const $=id=>document.getElementById(id);
 const stage=$('stage'),canvas=$('photo'),ctx=canvas.getContext('2d'),tip=$('tip');
 const layer=$('layer'),folio=$('folio'),readout=$('readout'),loading=$('loading');
 const root='../data/manuscript/edge_stack/';
 const views=[...document.querySelectorAll('[data-view]')];
 const names={head:'Head',tail:'Tail',fore:'Fore-edge'};
 const fileLabels={ply:'Leaf strips',fold:'Folds',quire:'Quires',bifolium:'Bifolia',surface:'Surfaces',
                   void:'Voids',plies:'Assignments',voids:'Void records',sheets:'Sheet traces',coverage:'Coverage'};
 const params=new URLSearchParams(location.hash.slice(1));
 let view=Object.hasOwn(names,params.get('view'))?params.get('view'):'head';
 if(EdgeMasks.kinds.includes(params.get('layer'))||params.get('layer')==='photo')layer.value=params.get('layer');
 let index,data,generation=0,mode='ply',selected=params.get('folio')||'',pin=null,hover=null;
 let w,h,turned,scale=1,base=1,left=0,top=0,zoom=1,raf=0;
 const off=document.createElement('canvas'),paint=off.getContext('2d');
 let pixels,drawn,markers=[];
 const pointers=new Map();
 function save(){
  const p=new URLSearchParams({view});
  if(mode!=='ply')p.set('layer',mode);
  if(selected)p.set('folio',selected);
  history.replaceState(null,'','#'+p);
 }
 function downloads(){
  $('downloadTitle').textContent=names[view]+' downloads';
  $('files').replaceChildren(...Object.entries(fileLabels).map(([key,label])=>{
   const link=document.createElement('a'),file=data.info.files[key];
   link.textContent=label;link.href=root+file.path;link.download=file.path;
   return link;
  }));
  $('original').href=data.info.photo;
 }
 function setReadout(title,detail=''){
  const strong=document.createElement('strong');strong.textContent=title;
  readout.replaceChildren(strong,detail);
 }
 function describeSelection(){
  const hit=pin||hover;
  if(selected){
   const strips=Object.values(data.strips).filter(s=>s.folio===selected);
   const shown=strips.filter(s=>data.present.has(s.index+1));
   if(!shown.length){
    const hidden=strips.find(s=>s.hidden_inside);
    setReadout(selected,hidden?'Hidden inside '+hidden.hidden_inside+'.':'No assigned pixels in this view.');
   }else{
    const s=shown[0];
    setReadout(selected,'Quire '+s.quire+' · Bifolium '+s.bifolium+
     (strips.length>1?' · '+shown.length+(shown.length===1?' visible panel':' visible panels'):'')+(shown.every(x=>x.visible)?'':' · estimated boundaries'));
   }
  }else if(hit)setReadout(hit.title,hit.detail);
  else if(mode==='surface'){
   setReadout('Surfaces',data.info.files.surface.pixels?'Blue · recessed    /    Amber · projecting':'No marked surfaces on this view.');
  }else if(mode==='photo')setReadout(names[view],'Original photograph');
  else setReadout(names[view],mode==='void'?data.voidCount+' voids · Select a gap to see its neighbours.':
   'Select a band to hold its highlight.');
  if(data.failed)readout.append(' · Photograph unavailable. Showing masks only.');
  else if(!data.photo)readout.append(' · Loading photograph…');
 }
 function tint(id){
  if(!id)return 0;
  if(mode==='void')return [0x36d7ff,0xffad40,0x49efae,0xc99afa][id%4];
  if(mode==='surface')return id===1?0x36b5ff:0xffae20;
  if(mode==='quire')return parseInt((data.plies.palette[id]||'#000000').slice(1),16);
  return [0x21c5cd,0xff9e46,0x528bff,0xeeba5c,0x3dcb8c,0xca75f0][id%6];
 }
 function overlay(){
  // Repaint only on a changed hit or mask. A pan or zoom reuses the same native bitmap.
  const hit=pin||hover, key=mode+'|'+selected+'|'+(hit?.id||0);
  if(key===drawn)return;
  drawn=key;markers=[];
  if(mode==='photo')return;
  const lookup=[], ids=selected?data.owner:data.labels;
  const active=selected?data.presentFolios.has(selected):!!hit;
  const max=mode==='void'?data.voidCount:255;
  for(let i=0;i<=max;i++){
   let color=tint(i),alpha=mode==='ply'?99:mode==='quire'||mode==='bifolium'?129:191;
   if(!i||(mode==='ply'||mode==='fold')&&!data.strips[i]||mode==='quire'&&i===100)alpha=0;
   if(active){
    const match=selected?data.strips[i]?.folio===selected:i===hit.id;
    color=match?0x43f5ff:0x060d15;alpha=match?244:117;
    if(match&&mode==='ply')markers.push(data.tips[i]);
   }
   lookup.push([color>>16,(color>>8)&255,color&255,alpha]);
  }
  const bytes=pixels.data;
  for(let i=0,j=0;i<ids.length;i++,j+=4){
   const c=lookup[ids[i]];
   bytes[j]=c[0];bytes[j+1]=c[1];bytes[j+2]=c[2];bytes[j+3]=c[3];
  }
  paint.putImageData(pixels,0,0);
 }
 function render(){
  raf=0;
  if(!data?.labels||!pixels)return;
  overlay();
  const ratio=window.devicePixelRatio||1;
  ctx.setTransform(1,0,0,1,0,0);ctx.clearRect(0,0,canvas.width,canvas.height);
  ctx.setTransform(scale*ratio,0,0,scale*ratio,left*ratio,top*ratio);
  if(turned){ctx.translate(0,w);ctx.rotate(-Math.PI/2);}
  ctx.imageSmoothingEnabled=scale<2;
  if(data.photo)ctx.drawImage(data.photo,0,0,w,h);
  if(mode!=='photo')ctx.drawImage(off,0,0);
  // Mark the ends of selected bands that can be thinner than a screen pixel.
  // These pointers are outside the mask and never used for hit testing.
  if(scale<1)for(const ends of markers){
   if(!ends)continue;
   for(const [i,at] of ends.entries()){
    ctx.save();ctx.translate(at%w+.5,Math.floor(at/w)+.5);
    if(view==='fore')ctx.rotate(Math.PI/2);
    ctx.scale((i?-1:1)/scale,1/scale);
    ctx.beginPath();ctx.moveTo(-2,0);ctx.lineTo(-10,4);ctx.lineTo(-10,-4);ctx.closePath();
    ctx.fillStyle='#43f5ff';ctx.strokeStyle='#12293b';ctx.lineWidth=1;
    ctx.fill();ctx.stroke();ctx.restore();
   }
  }
 }
 function queue(){if(!raf)raf=requestAnimationFrame(render);}
 function position(){
  const dw=(turned?h:w)*scale,dh=(turned?w:h)*scale;
  function clamp(a,size,box){return size<box?(box-size)/2:Math.max(box-size,Math.min(0,a));}
  left=clamp(left,dw,canvas.clientWidth);top=clamp(top,dh,canvas.clientHeight);
  $('minus').disabled=zoom<=1;$('plus').disabled=zoom>=36;
  queue();
 }
 function fit(){
  if(!data)return;
  const cw=canvas.clientWidth,ch=canvas.clientHeight,r=window.devicePixelRatio||1;
  canvas.width=Math.round(cw*r);canvas.height=Math.round(ch*r);
  turned=view==='fore'&&cw>ch;
  $('orientation').textContent=turned?'Head ←   ·   Front cover ↓':
    view==='fore'?'Head ↑   ·   Front cover ←':'Spine ←   ·   Front cover '+(view==='head'?'↓':'↑');
  base=Math.min(cw/(turned?h:w),ch/(turned?w:h));
  zoom=1;scale=base;left=top=0;clearHover();position();
 }
 function changeZoom(factor,x=canvas.clientWidth/2,y=canvas.clientHeight/2){
  if(!data)return;
  const prev=scale;
  zoom=Math.max(1,Math.min(36,zoom*factor));scale=base*zoom;
  left=x-(x-left)*scale/prev;top=y-(y-top)*scale/prev;
  clearHover();position();
 }
 function clearHover(){
  tip.hidden=true;
  if(hover){hover=null;if(data)describeSelection();queue();}
 }
 function inspect(x,y){
  if(!data?.labels||mode==='photo')return null;
  const [px,py]=EdgeMasks.nativePoint((x-left)/scale,(y-top)/scale,w,turned);
  if(px<0||py<0||px>=w||py>=h)return null;
  return EdgeMasks.describe(data,mode,py*w+px);
 }
 function preview(x,y){
  if(selected||pin)return;
  const next=inspect(x,y);
  if(!next){clearHover();return;}
  if(next.id!==hover?.id||next.detail!==hover?.detail){
   hover=next;tip.textContent=next.title;tip.hidden=false;describeSelection();queue();
  }
  tip.style.left=Math.max(2,Math.min(x+14,canvas.clientWidth-tip.offsetWidth-4))+'px';
  tip.style.top=(y<45?y+18:y-tip.offsetHeight-10)+'px';
 }
 function chooseLeaf(name){
  selected=name;folio.value=name;pin=null;clearHover();
  describeSelection();save();queue();
 }
 function selectAt(x,y){
  const hit=inspect(x,y);
  if(!hit||hit.id===pin?.id||(selected&&hit.folio===selected)){chooseLeaf('');return;}
  clearHover();selected='';folio.value='';
  pin=hit;
  if(hit.folio&&mode==='ply'&&data.folioCounts[hit.folio]===1){chooseLeaf(hit.folio);return;}
  describeSelection();save();queue();
 }
 function local(e){
  const box=canvas.getBoundingClientRect();
  return {x:e.clientX-box.left,y:e.clientY-box.top};
 }
 function gesture(){
  const [a,b]=pointers.values();
  if(!b)return a;
  return {x:(a.x+b.x)/2,y:(a.y+b.y)/2,span:Math.hypot(a.x-b.x,a.y-b.y)};
 }
 let dragged=false,start;
 canvas.onpointerdown=e=>{
  if(!data||e.button!==0)return;
  canvas.setPointerCapture(e.pointerId);pointers.set(e.pointerId,local(e));
  start=gesture();dragged=pointers.size>1;clearHover();
 };
 canvas.onpointermove=e=>{
  const p=local(e);
  if(!pointers.has(e.pointerId)){if(e.pointerType==='mouse')preview(p.x,p.y);return;}
  const old=gesture();pointers.set(e.pointerId,p);
  const now=gesture();
  if(!dragged&&Math.hypot(start.x-now.x,start.y-now.y)<4)return;
  dragged=true;canvas.classList.add('drag');
  left+=now.x-old.x;top+=now.y-old.y;
  if(old.span&&now.span)changeZoom(now.span/old.span,now.x,now.y);
  else position();
 };
 canvas.onpointerup=canvas.onpointercancel=e=>{
  if(!pointers.delete(e.pointerId))return;
  if(pointers.size)return;
  canvas.classList.remove('drag');
  const p=local(e);
  if(!dragged&&e.type==='pointerup')selectAt(p.x,p.y);
 };
 canvas.onpointerleave=clearHover;
 canvas.addEventListener('wheel',e=>{
  e.preventDefault();const p=local(e);
  changeZoom(Math.exp(-Math.min(200,Math.max(-200,e.deltaY*(e.deltaMode?16:1)))*.0025),p.x,p.y);
 },{passive:false});
 canvas.onkeydown=e=>{
  if(!data)return;
  const arrows={ArrowUp:[0,50],ArrowDown:[0,-50],ArrowLeft:[50,0],ArrowRight:[-50,0]};
  if(Object.hasOwn(arrows,e.key)){
   const [x,y]=arrows[e.key];left+=x;top+=y;clearHover();position();
  }else if(e.key==='+'||e.key==='=')changeZoom(1.6);
  else if(e.key==='-')changeZoom(1/1.6);
  else if(e.key==='0')fit();
  else return;
  e.preventDefault();
 };
 document.addEventListener('keydown',e=>{if(data&&e.key==='Escape')chooseLeaf('');});
 $('minus').onclick=()=>changeZoom(1/1.6);
 $('plus').onclick=()=>changeZoom(1.6);
 $('fit').onclick=fit;
 new ResizeObserver(fit).observe(stage);

 async function readMask(info,key){
  const file=info.files[key],r=await fetch(root+file.path);
  if(!r.ok)throw Error('Missing '+file.path);
  const bytes=await r.arrayBuffer();
  if(window.crypto?.subtle){
   const hash=await crypto.subtle.digest('SHA-256',bytes);
   const hex=Array.from(new Uint8Array(hash),n=>n.toString(16).padStart(2,'0')).join('');
   if(hex!==file.sha256)throw Error('Mask checksum changed. Refresh to load the current release.');
  }
  return EdgeMasks.decode(bytes,info.size,file.bits);
 }
 async function loadView(key){
  const info=index.views[key];
  const [plies,voids,body,fold]=await Promise.all([
   SG.load(root+info.files.plies.path),SG.load(root+info.files.voids.path),
   readMask(info,'ply'),readMask(info,'fold')]);
  const strips=Object.fromEntries(plies.strips.map(s=>[s.index+index.strip_index_offset,s]));
  const gaps=Object.fromEntries(voids.voids.map(v=>[v.id,v]));
  const owner=EdgeMasks.owner(body,fold),present=new Set(),folioCounts={};
  const tips=[];
  for(let i=0;i<owner.length;i++){
   const id=owner[i];
   if(!id)continue;
   if(!tips[id])tips[id]=[i,i];
   if(key==='fore')tips[id][1]=i;
   else{
    const width=info.size[0],x=i%width;
    if(x<tips[id][0]%width)tips[id][0]=i;
    if(x>tips[id][1]%width)tips[id][1]=i;
   }
  }
  for(const [id,s] of Object.entries(strips)){
   if(tips[id])present.add(+id);
   folioCounts[s.folio]=(folioCounts[s.folio]||0)+1;
  }
  const presentFolios=new Set(Array.from(present,id=>strips[id].folio));
  return {info,plies,gaps,strips,owner,fold,tips,present,presentFolios,folioCounts,voidCount:voids.voids.length};
 }
 function photograph(current){
  const img=new Image();
  img.referrerPolicy='no-referrer';
  img.onload=()=>{
   if(current!==data)return;
   if(img.naturalWidth!==w||img.naturalHeight!==h){img.onerror();return;}
   data.photo=img;canvas.dataset.photo=view;describeSelection();queue();
  };
  img.onerror=()=>{if(data===current){current.failed=true;describeSelection();}};
  img.src=current.info.photo;
 }
 async function update(reload){
  const token=++generation;
  loading.hidden=false;loading.textContent='Loading masks…';
  hover=pin=null;tip.hidden=true;drawn=null;
  folio.disabled=true;
  for(const b of views){
   b.classList.toggle('on',b.dataset.view===view);
   b.setAttribute('aria-pressed',String(b.dataset.view===view));
  }
  try{
   if(reload||!data){
    data=null;pixels=null;delete canvas.dataset.photo;
    readout.replaceChildren();$('files').replaceChildren();$('original').removeAttribute('href');
    const current=await loadView(view);
    if(token!==generation)return;
    data=current;
    [w,h]=data.info.size;
    off.width=w;off.height=h;pixels=paint.createImageData(w,h);
    stage.classList.toggle('portrait',view==='fore');
    const leaves=Object.keys(data.folioCounts).sort((a,b)=>Number(a.slice(1))-Number(b.slice(1)));
    folio.replaceChildren(new Option('All leaves',''),...leaves.map(f=>new Option(f,f)));
    if(!leaves.includes(selected))selected='';
    downloads();photograph(current);fit();
   }
   const next=layer.value;
   const plane=next==='ply'||next==='photo'?data.owner:next==='fold'?data.fold:await readMask(data.info,next);
   if(token!==generation)return;
   mode=next;data.labels=plane;
   if(mode!=='ply')selected='';
   folio.value=selected;folio.disabled=false;
   loading.hidden=true;describeSelection();save();queue();
  }catch(err){
   if(token!==generation)return;
   loading.textContent='Unable to open this view. '+err.message;
  }
 }
 views.forEach(b=>b.onclick=()=>{view=b.dataset.view;update(true);});
 layer.onchange=()=>update(false);
 folio.onchange=()=>{
  if(folio.value&&mode!=='ply'){selected=folio.value;layer.value='ply';update(false);}
  else chooseLeaf(folio.value);
 };
 try{
  index=await SG.load(root+'index.json');
  await update(true);
 }catch(err){loading.textContent='Unable to load the exterior masks. '+err.message;}
})();
