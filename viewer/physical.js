/* Source-native manuscript layers and the saved Coons surface. */
"use strict";
const PhysicalAtlas = (() => {
 const base = '../data/manuscript/physical/';
 const ns = 'http://www.w3.org/2000/svg';
 const el = (tag, text) => Object.assign(document.createElement(tag), {textContent:text || ''});
 function svg(tag, attrs) {
  const node = document.createElementNS(ns, tag);
  for (const [key,value] of Object.entries(attrs)) node.setAttribute(key,value);
  return node;
 }
 function project(matrix, [x,y]) {
  const q = matrix.map(row => row[0]*x + row[1]*y + row[2]);
  return [q[0]/q[2], q[1]/q[2]];
 }
 function poly(parent, points, cls, title) {
  if (!points?.length) return;
  const node = points.length===1 ? svg('circle',{cx:points[0][0],cy:points[0][1],r:11})
    : svg('polyline',{points:points.map(p=>p.join(',')).join(' ')});
  node.setAttribute('class',cls);
  const tip = svg('title',{}); tip.textContent=title; node.append(tip); parent.append(node);
 }
 function relief(canvas, model, rotation, tilt) {
  const {nx,ny,grid_mm:g,warp_mm:z} = model, w=canvas.width,h=canvas.height;
  const ctx=canvas.getContext('2d'), a=rotation*Math.PI/180, b=tilt*Math.PI/180;
  const scale=Math.min(w,h)*.87/Math.hypot((nx-1)*g,(ny-1)*g);
  ctx.fillStyle='#f1ede3';ctx.fillRect(0,0,w,h);
  function position(i,j) {
   const x=(i-(nx-1)/2)*g, y=(j-(ny-1)/2)*g, height=z[j][i];
   const front=x*Math.sin(a)+y*Math.cos(a);
   return [w/2+scale*(x*Math.cos(a)-y*Math.sin(a)),
           h/2+scale*(front*Math.cos(b)-height*Math.sin(b)),front*Math.sin(b)+height*Math.cos(b)];
  }
  const cells=[];
  for(let j=0;j<ny-1;j++)for(let i=0;i<nx-1;i++){
   const pts=[position(i,j),position(i+1,j),position(i+1,j+1),position(i,j+1)];
   cells.push({pts,depth:pts.reduce((s,p)=>s+p[2],0),height:(z[j][i]+z[j+1][i+1])/2});
  }
  cells.sort((c,d)=>c.depth-d.depth);
  for(const c of cells){
   const v=Math.min(1,Math.abs(c.height)/6), end=c.height>=0?[166,67,38]:[38,98,145];
   ctx.fillStyle='rgb('+end.map((n,k)=>Math.round([242,230,204][k]*(1-v)+v*n)).join(',')+')';
   ctx.beginPath();c.pts.forEach((p,k)=>k?ctx.lineTo(p[0],p[1]):ctx.moveTo(p[0],p[1]));ctx.closePath();
   ctx.fill();ctx.strokeStyle='rgba(70,56,40,.16)';ctx.lineWidth=.6;ctx.stroke();
  }
  ctx.fillStyle='#272c27';ctx.font='15px sans-serif';ctx.textAlign='center';
  for(const [i,j,label] of [[0,0,'Head · fold'],[nx-1,ny-1,'Foot · fore-edge']]){
   const p=position(i,j);ctx.fillText(label,p[0],p[1]+(j?18:-9));
  }
 }
 function create(onChange) {
  const panel=document.getElementById('physicalPanel'), controls=document.getElementById('physicalControls');
  const edges=document.getElementById('physEdges'), damage=document.getElementById('physDamage'), model=document.getElementById('physRelief');
  const body=document.getElementById('physicalBody'), source=document.getElementById('physicalSource');
  const photo=document.getElementById('physicalPhoto'), words=document.getElementById('physicalWords');
  const all=document.getElementById('physicalAll');
  const region=document.getElementById('physicalRegion'), regionLabel=document.getElementById('physicalRegionLabel');
  const layers={edges,damage,relief:model};
  let preferredPanel=null;
  let index=null, page=null, figure=null, ticket=0, currentAlias=null, currentSource=null, available=false;
  let viewBox=null, lastView='', drag=null;
  async function render() {
   const t=++ticket;
   controls.hidden=!available || !figure;
   panel.hidden=controls.hidden || !(edges.checked||damage.checked||model.checked);
   document.querySelector('.physical-options').hidden=panel.hidden||model.checked;
   if(panel.hidden)return;
   body.textContent='Loading physical data…';
   try {
    index=await SG.load(base+'index.json');
    if(t!==ticket)return;
    const ids=all.checked?Object.keys(index.captures):index.folios[page]||[];
    const aliases=Object.entries(index.folios);
    source.replaceChildren(...ids.map(id=>{
     const names=aliases.filter(([,list])=>list.includes(id)).map(([name])=>name);
     return new Option((names.slice(0,4).join(' / ') || 'Unassigned capture')+' · '+id,id);
    }));
    if(ids.includes(currentSource))source.value=currentSource;
    currentSource=source.value;
    const cap=currentSource?await SG.load(base+index.captures[currentSource]):null;
    if(t!==ticket)return;
    const panels=cap?.panels||[];
    regionLabel.hidden=!panels.length;
    region.replaceChildren(new Option('Whole photograph',''),...panels.map(p=>new Option(p.folio,p.folio)));
    region.value=panels.some(p=>p.folio===preferredPanel)?preferredPanel:panels.some(p=>p.folio===page)?page:'';
    const alias=region.value || (cap?.aliases.includes(page)?page:cap?.components.find(c=>c.folio)?.folio);
    const leaf=/^(f\d+)[rv]/.exec(alias || (!cap?page:''))?.[1];
    const surface=model.checked&&index.surfaces[leaf]?await SG.load(base+index.surfaces[leaf]):null;
    if(t!==ticket)return;
    body.replaceChildren();
    if(edges.checked||damage.checked) {
     if(cap) drawPhoto(cap,alias);
     else body.append(el('p','No native outline for this page. Choose All captures to inspect another photograph.'));
    }
    if(model.checked){
     if(surface)drawModel(surface, index.surfaces[leaf]);
     else body.append(el('p','No closed-book surface for this leaf.'));
    }
   } catch(err) {
    if(t===ticket) body.textContent='Could not open physical data. '+err.message;
   }
  }
  function drawPhoto(cap,alias) {
   const wrap=el('section'), image=svg('svg',{role:'img','aria-label':'Native geometry on '+cap.label});
   const key=cap.source_id+'/'+alias;
   const [width,height]=cap.size, full=[0,0,width,height];
   if(key!==lastView) {
    viewBox=full;lastView=key;
    const region=cap.panels?.find(p=>p.folio===alias);
    if(region){
     const xs=region.polygon_native.map(p=>p[0]),ys=region.polygon_native.map(p=>p[1]);
     viewBox=[Math.min(...xs),Math.min(...ys),Math.max(...xs)-Math.min(...xs),Math.max(...ys)-Math.min(...ys)];
    }
   }
   const setView=v=>{viewBox=v;image.setAttribute('viewBox',v.join(' '));};
   setView(viewBox);
   const title=el('h3',cap.label+' · Yale photograph');
   wrap.append(title,image);body.append(wrap);
   if(photo.checked){
    const jpg=svg('image',{href:cap.photo.replace('/full/full/','/full/1200,/'),width,height,preserveAspectRatio:'none'});
    jpg.addEventListener('error',()=>{wrap.append(el('p','Yale photograph unavailable. Geometry is shown in the original image frame.'));});
    image.append(jpg);
   }
   const reg=cap.registrations?.[page];
   words.disabled=!reg;
   if(words.checked && reg && figure){
    for(const rect of figure.querySelectorAll('rect[data-token-indices]')){
     const xy=rect.dataset.physicalBox?.split(',').map(Number);
     if(!xy)continue;
     const [x,y,w,h]=xy;
     poly(image,[[x,y],[x+w,y],[x+w,y+h],[x,y+h],[x,y]].map(p=>project(reg.matrix,p)),'ph-word','Recorded word position');
    }
   }
   if(edges.checked){
    for(const c of cap.components) {
     for(const [edge,s] of Object.entries(c.edges)) {
      poly(image,s.points_native,'ph-edge',c.id+' · '+edge+' · '+(s.boundary_role||s.status));
      for(const u of s.uncertain_spans||[])poly(image,s.points_native.slice(u.start,u.end+1),'ph-uncertain',u.reason);
      const bands=s.uncertainty_bands_native?.length?s.uncertainty_bands_native:s.uncertainty_band_native?[s.uncertainty_band_native]:[];
      for(const band of bands)poly(image,band.points,'ph-band',band.reason);
     }
     const download=el('a','Download mask · '+(c.folio||c.id));
     download.href=base+c.masks.envelope_mask.asset;download.download=c.id.replaceAll(':','-')+'.png';wrap.append(download);
    }
    for(const p of cap.panels||[])if(p.folio===alias)poly(image,p.polygon_native,'ph-fold',p.folio+' · panel region');
    for(const points of cap.folds||[])poly(image,points,'ph-fold','Approximate fold');
    for(const s of cap.observed)if(!s.needs_review&&s.status!=='withdrawn')
     poly(image,s.points,s.status==='reviewed'?'ph-observed':'ph-provisional',s.edge+' · '+s.status+' support');
   }
   if(damage.checked){
    const list=el('ul');
    for(const d of cap.damage){
     const item=el('li',d.family+' · '+d.status+' — '+d.note+(d.support_review?' ('+d.support_review+')':''));
     list.append(item);
     for(const line of d.paths){
      const cls=d.kind==='window' || d.status==='none'?'ph-window':/possible|unconfirmed|locator/.test(d.status)?'ph-possible':'ph-mark';
      if(d.kind==='samples')line.forEach(p=>poly(image,[p],cls,d.family));
      else poly(image,line,cls,d.family+' · '+d.kind);
     }
    }
    if(list.children.length)wrap.append(list);
    else wrap.append(el('p','No damage assessment in this capture.'));
   }
   if(!reg)wrap.append(el('p','Recorded word positions are unavailable on this photograph.'));
   if(words.checked&&reg)wrap.append(el('p','Word boxes use the page-wide recorded registration. Residual '+reg.residual_px.toFixed(1)+' px. '+(reg.flags||[]).join(', ')));
   const reset=el('button','Fit photograph');reset.type='button';reset.onclick=()=>setView(full);wrap.append(reset);
   image.addEventListener('wheel',e=>{
    e.preventDefault();
    const point=new DOMPoint(e.clientX,e.clientY).matrixTransform(image.getScreenCTM().inverse());
    const factor=Math.max(.03*width/viewBox[2],Math.min(width/viewBox[2],e.deltaY<0?.8:1.25));
    setView([point.x+(viewBox[0]-point.x)*factor,point.y+(viewBox[1]-point.y)*factor,viewBox[2]*factor,viewBox[3]*factor]);
   },{passive:false});
   image.onpointerdown=e=>{image.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY,...viewBox];};
   image.onpointermove=e=>{if(drag){const k=image.getScreenCTM().a;setView([drag[2]-(e.clientX-drag[0])/k,drag[3]-(e.clientY-drag[1])/k,drag[4],drag[5]]);}};
   image.onpointerup=image.onpointercancel=()=>{drag=null;};
  }
  function drawModel(surface,ref) {
   const wrap=el('section'),canvas=el('canvas');canvas.width=720;canvas.height=570;
   canvas.setAttribute('aria-label','Interpolated height of '+surface.leaf);
   wrap.append(el('h3',surface.leaf+' · closed-book relief'),canvas);
   function slider(label,max,start) {
    const row=el('label',label+' '),input=el('input');input.type='range';input.min='0';input.max=max;input.value=start;
    row.append(input);wrap.append(row);return input;
   }
   const rotation=slider('Rotate',360,28), tilt=slider('Tilt',85,48);
   const paint=()=>relief(canvas,surface,+rotation.value,+tilt.value);
   rotation.oninput=tilt.oninput=paint;paint();
   wrap.append(el('p','Interpolated interior · '+surface.grid_mm+' mm grid. Absolute peak '+surface.peak_mm+' mm.'));
   const dl=el('a','Download height grid and edge curves');dl.href=base+ref;dl.download=surface.leaf+'.json.gz';wrap.append(dl);body.append(wrap);
  }
  function selectLayer(control){
   if(!control.checked)return;
   if(control===model){edges.checked=false;damage.checked=false;}
   else if(control===edges||control===damage)model.checked=false;
  }
  for(const c of [edges,damage,model,photo,words])c.addEventListener('change',()=>{selectLayer(c);render();onChange();});
  region.onchange=()=>{preferredPanel=region.value;render();onChange();};
  all.onchange=()=>{currentSource=null;render();};
  source.onchange=()=>{currentSource=source.value;render();};
  return {
   readHash(h){
    for(const control of Object.values(layers))control.checked=false;
    for(const name of (h.physical||'').split(',')){
     const control=layers[name];
     if(control){control.checked=true;selectLayer(control);}
    }
    preferredPanel=h.panel||null;},
   hash(){return {physical:Object.keys(layers).filter(k=>layers[k].checked).join(',')||undefined,
                  panel:preferredPanel||undefined};},
   expand(next,enabled) {
   figure=next;available=enabled;page=figure?.dataset.page;
   if(page!==currentAlias){currentSource=null;currentAlias=page;all.checked=false;}
   render();
  }};
 }
 return {create,project,relief};
})();
if(typeof module!=='undefined')module.exports=PhysicalAtlas;
