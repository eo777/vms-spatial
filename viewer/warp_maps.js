"use strict";
// The model grid is measured from the head/fold corner in millimetres on both faces.
const AtlasMaps = (() => {
 const base = '../data/manuscript/physical/';
 const images=new WeakMap();
 const maskBase='../data/manuscript/atlas_masks/';
 const isMask = mode => mode==='classifier' || mode==='stain';
 const isMap = mode => isMask(mode) || mode==='warp' || mode==='warp-diff';

 function heightAt(model, x, y) {
  const u=x/model.grid_mm, v=y/model.grid_mm;
  if (u<0 || v<0 || u>model.nx-1 || v>model.ny-1) return null;
  const i=Math.min(Math.floor(u),model.nx-2), j=Math.min(Math.floor(v),model.ny-2);
  const fx=u-i, fy=v-j, a=model.warp_mm[j], b=model.warp_mm[j+1];
  const top=a[i]*(1-fx)+a[i+1]*fx, bottom=b[i]*(1-fx)+b[i+1]*fx;
  return top*(1-fy)+bottom*fy;
 }

 // The exterior tracing lists physical neighbours, including gaps in the folio numbering.
 function predecessors(trace) {
  const order=new Map();
  let prior=null;
  for (const row of trace.lines) {
   const leaf=row.in_front_of;
   if (/^f\d+$/.test(leaf) && !order.has(leaf))
    order.set(leaf,prior?.block===row.block ? prior.in_front_of : null);
   prior=row;
  }
  return order;
 }
 function previousOrder(index) {
  return SG.load(base+index.exterior.head).then(predecessors);
 }
 function surface(index,leaf) {
  return index.surfaces[leaf] ? SG.load(base+index.surfaces[leaf]) : Promise.resolve(null);
 }

 // Rasterize the same signed scale and contour thresholds as the study preview. Sample both
 // grids in physical units, even when dimensions or grid spacings differ after a rebuild.
 function paint(canvas, model, previous, longSide) {
  const width=(model.nx-1)*model.grid_mm, height=(model.ny-1)*model.grid_mm;
  const scale=longSide/Math.max(width,height);
  const w=canvas.width=Math.max(2,Math.round(width*scale));
  const h=canvas.height=Math.max(2,Math.round(height*scale));
  const ctx=canvas.getContext('2d'), pixels=ctx.createImageData(w,h);
  const lastRow=new Int8Array(w).fill(-1);
  for (let j=0;j<h;j++) {
   const y=(j/(h-1))*height;
   let left=-1;
   for (let i=0;i<w;i++) {
    const x=(i/(w-1))*width, offset=(j*w+i)*4;
    const other=previous ? heightAt(previous,x,y) : 0;
    const value=heightAt(model,x,y);
    let r,g,b,band=-1;
    if (other===null || value===null) {
     r=g=b=(i+j)%10<2 ? 177 : 235;
    } else {
     const z=value-other;
     // Count crossings of the 13 levels at -3, -2.5, ..., 3 mm.
     band=Math.max(0,Math.min(13,Math.ceil((z+3)*2)));
     if ((left>=0 && band!==left) || (lastRow[i]>=0 && band!==lastRow[i])) {
      r=g=b=90;
     } else {
      const signed=Math.max(-1,Math.min(1,z/6));
      r=255*(1+Math.min(0,signed)); b=255*(1-Math.max(0,signed));
      g=255*(1-Math.abs(signed));
     }
    }
    pixels.data[offset]=r; pixels.data[offset+1]=g; pixels.data[offset+2]=b; pixels.data[offset+3]=255;
    left=band; lastRow[i]=band;
   }
  }
  ctx.putImageData(pixels,0,0);
 }
 function imageFor(model,prior) {
  // Recto and verso share a surface. Reuse the encoded image across both faces and atlas orders.
  if(!images.has(model))images.set(model,new Map());
  const cache=images.get(model);
  if(!cache.has(prior)){
   const canvas=document.createElement('canvas');
   paint(canvas,model,prior,640);
   cache.set(prior,{src:canvas.toDataURL('image/png'),width:canvas.width,height:canvas.height});
  }
  return cache.get(prior);
 }
 async function renderKey(host) {
  if(host.childElementCount)return;
  try {
   const {palettes}=await SG.load(maskBase+'index.json');
   host.replaceChildren(...palettes.classifier.map(([label,colour])=>{
    const swatch=document.createElement('span');
    swatch.style.setProperty('--swatch','#'+colour);
    swatch.textContent=label;
    return swatch;
   }));
  } catch {
   host.textContent='Could not load the classifier key.';
  }
 }
 function putImage(frame,asset,alt,filename) {
  const image=document.createElement('img');
  image.alt=alt;
  image.loading='lazy';
  image.onerror=()=>{frame.textContent='Could not load this map.';};
  Object.assign(image,asset);
  const link=document.createElement('a');
  link.href=image.src;
  link.download=filename;
  link.title=alt;
  link.append(image);
  frame.replaceChildren(link);
 }
 async function populateMasks(mode,frames) {
  const {pages}=await SG.load(maskBase+'index.json');
  const label=mode==='classifier'?'classifier mask':'stain mask';
  for(const [{page},frame] of frames){
   if(!frame.isConnected)continue;
   const asset=pages[page]?.[mode];
   if(!asset){
    frame.textContent='No '+label+' for this page.';
    continue;
   }
   putImage(frame,{src:maskBase+asset.path},page+' · '+label,page+'-'+mode+'.png');
  }
 }
 // Keep the original frame and its word interactions intact while a page map occupies its place.
 function createView(figures) {
  const slots=Array.from(figures,([page,figure])=>({
   page, leaf:/^(f\d+)[rv]\d*$/.exec(page)?.[1],
   original:figure.querySelector(':scope > svg, :scope > .missing'), frame:null
  }));
  let current=null, loading;
  async function fill(slot,frame,mode,index,order) {
   if(!frame.isConnected)return;
   if(!index.surfaces[slot.leaf]){
    frame.textContent='No reconstructed height grid.';return;
   }
   const difference=mode==='warp-diff';
   const priorLeaf=difference ? order.get(slot.leaf) : null;
   if(difference && !priorLeaf){
    frame.textContent='No preceding leaf in this block.';return;
   }
   try {
    const [model,prior]=await Promise.all([surface(index,slot.leaf),surface(index,priorLeaf)]);
    if(!frame.isConnected)return;
    if(difference && !prior){frame.textContent='No height grid for '+priorLeaf+'.';return;}
    const label=difference?'height difference, '+slot.leaf+' minus '+priorLeaf:'absolute closed-book height';
    const filename=(difference?slot.leaf+'-minus-'+priorLeaf:slot.leaf+'-height')+'.png';
    putImage(frame,imageFor(model,prior),slot.page+' · '+label+' in millimetres',filename);
   } catch {
    frame.textContent='Could not load the height grid.';
   }
  }
  async function populate(mode,frames) {
   try {
    if(isMask(mode)){
     await populateMasks(mode,frames);
     return;
    }
    const index=await SG.load(base+'index.json');
    const order=mode==='warp-diff' ? await previousOrder(index) : null;
    await Promise.all(frames.map(([slot,frame])=>fill(slot,frame,mode,index,order)));
   } catch {
    for(const [,frame] of frames)frame.textContent=isMask(mode)?'Could not load the masks.':'Could not load the closed-book model.';
   }
  }
  function show(mode) {
   if(mode===current)return loading;
   current=mode;
   const frames=[];
   for(const slot of slots){
    const visible=slot.frame||slot.original;
    if(mode){
     slot.frame=document.createElement('div');slot.frame.className='map-frame';
     slot.frame.textContent='Loading…';
     visible.replaceWith(slot.frame);
     frames.push([slot,slot.frame]);
    }else{
     visible.replaceWith(slot.original);slot.frame=null;
    }
   }
   loading=mode?populate(mode,frames):null;
   return loading;
  }
  return {show,get mode(){return current;}};
 }
 return {createView,isMap,renderKey,predecessors,heightAt,paint};
})();
if (typeof module!=='undefined') module.exports=AtlasMaps;
