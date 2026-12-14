"use strict";
// The Parchment tools comparison layouts use a shared nominal scale, with
// each illustration aligned to the bottom of its row in photo orientation.
const IllustrationComparison=(()=>{
 const ppm=2.5;
 const presets={
  bifolia:"f4r f4v f5r f5v\nf20r f20v f21r f21v",
  earlier18:"f27r f28r f29r f5r f29v f15r\nf38v f37v f10r f10v f4v f32v\nf4r f20r f21r f21v f36r f5v",
  earlier12:"f39v f34v f55r\nf34r f40r f33r f39r\nf55v f40v f33v f50r f50v",
  foreedge:"f50r f55r f34r f39r\nf33r f40r f57r",
  head:"f13r f13v f38r f38v\nf49r f49v"
 };
 function rowsFor(value,data){
  const rows=value.trim().split(/[\n;]+/).map(line=>{
   const names=line.toLowerCase().split(/[\s,]+/).filter(Boolean);
   if(!names.length)throw Error('Enter folios, one comparison row per line.');
   return names.flatMap(name=>{
    if(Object.hasOwn(data.assets,name))return [name];
    if(Object.hasOwn(data.faces,name))return data.faces[name];
    throw Error('No Herbal mask for '+name+'.');
   });
  });
  if(rows.flat().length>150)throw Error('Use at most 150 panels in a comparison.');
  return rows;
 }
 function arrange(rows,assets){
  const sizes=new Map();
  for(const id of new Set(rows.flat())){
   const cutout=assets[id].cutout;
   const scale=ppm/cutout.pixels_per_mm;
   sizes.set(id,[Math.max(1,Math.round(cutout.width*scale)),Math.max(1,Math.round(cutout.height*scale))]);
  }
  const gap=12,pad=10,label=29;
  const widths=[],heights=[];
  for(const row of rows){
   row.forEach((id,i)=>{widths[i]=Math.max(widths[i]||0,sizes.get(id)[0]+2*pad);});
   heights.push(Math.max(...row.map(id=>sizes.get(id)[1]))+label+2*pad);
  }
  const extent=values=>values.reduce((total,n)=>total+n+gap,-gap);
  const width=extent(widths),height=extent(heights);
  if(width*height>40000000||Math.max(width,height)>16000)throw Error('Split this layout into smaller comparisons.');
  const placements=[];
  let top=0;
  rows.forEach((row,i)=>{
   let left=0;
   row.forEach((id,j)=>{
    const size=sizes.get(id);
    const x=left+Math.floor((widths[j]-size[0])/2);
    const y=top+heights[i]-pad-size[1];
    placements.push({id,row:i,column:j,xy:[x,y],size,status:assets[id].status,mask_sha256:assets[id].mask.sha256});
    left+=widths[j]+gap;
   });
   top+=heights[i]+gap;
  });
  return {schema:'voynich.illustration-comparison/1',rows,pixels_per_mm:ppm,dimensions:[width,height],placements};
 }
 return {presets,rowsFor,arrange};
})();
if(typeof module!=='undefined')module.exports=IllustrationComparison;
if(typeof document!=='undefined') (async()=>{
 const {presets,rowsFor,arrange}=IllustrationComparison;
 const base='../data/manuscript/illustration_masks/';
 const $=id=>document.getElementById(id);
 const status=$('status'),canvas=$('comparison'),rows=$('rows'),preset=$('preset');
 const sort=$('order'),tools=$('tools'),compare=$('compare'),detail=$('detail');
 const labels={reviewed_revision:'Revised',reviewed_legacy:'Earlier reviewed',screened_envelope:'Screened'};
 let data,layout,generation=0;
 const pictures=new Map();
 function saveLink(){
  const parts=[];
  if(sort.value==='golf')parts.push('order=golf');
  if(!tools.hidden&&layout)parts.push('rows='+encodeURIComponent(layout.rows.map(r=>r.join(' ')).join('\n')));
  history.replaceState(null,'',location.pathname+location.search+(parts.length?'#'+parts.join('&'):''));
 }
 function message(text,failed=false){
  status.textContent=text;
  status.classList.toggle('error',failed);
 }
 function invalidate(){
  generation++;
  layout=null;
  $('download').disabled=$('recipe').disabled=true;
  message('');
 }
 async function loadCutout(id){
  const image=new Image();
  image.src=base+data.assets[id].cutout.path;
  try{await image.decode();}
  catch{throw Error('Could not load '+id+'. Select Show to retry.');}
  pictures.set(id,image);
 }
 async function render(){
  invalidate();
  const token=generation;
  try{
   const order=rowsFor(rows.value,data);
   const plan=arrange(order,data.assets);
   const needed=new Set(order.flat());
   for(const id of pictures.keys())if(!needed.has(id))pictures.delete(id);
   message('Loading illustrations…');
   await Promise.all([...needed].filter(id=>!pictures.has(id)).map(loadCutout));
   if(token!==generation)return;
   [canvas.width,canvas.height]=plan.dimensions;
   const ctx=canvas.getContext('2d');
   ctx.fillStyle='white';ctx.fillRect(0,0,canvas.width,canvas.height);
   ctx.font='21px Arial';ctx.textAlign='center';ctx.textBaseline='top';
   ctx.fillStyle='#243e49';ctx.imageSmoothingQuality='high';
   const tops=order.map(()=>Infinity);
   for(const p of plan.placements)tops[p.row]=Math.min(tops[p.row],p.xy[1]-36);
   for(const {id,xy,size,row} of plan.placements){
    ctx.drawImage(pictures.get(id),...xy,...size);
    ctx.fillText(id,xy[0]+size[0]/2,tops[row]);
   }
   canvas.setAttribute('aria-label','Illustrations by row — '+order.map(r=>r.join(', ')).join(' / '));
   canvas.hidden=false;
   layout=plan;
   saveLink();
   $('download').disabled=$('recipe').disabled=false;
   message('');
  }catch(e){
   if(token===generation){canvas.hidden=true;message(e.message,true);}
  }
 }
 function download(blob,filename){
  const link=document.createElement('a');
  link.download=filename;link.href=URL.createObjectURL(blob);
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),10000);
 }
 async function saveImage(){
  const token=generation;
  $('download').disabled=true;
  try{
   const output=document.createElement('canvas');
   for(const scale of [1,.85,.7,.55,.4,.3,.2]){
    output.width=Math.round(canvas.width*scale);
    output.height=Math.round(canvas.height*scale);
    const ctx=output.getContext('2d');
    ctx.imageSmoothingQuality='high';
    ctx.drawImage(canvas,0,0,output.width,output.height);
    for(const quality of [.95,.92,.88,.84,.78]){
     const blob=await new Promise(resolve=>output.toBlob(resolve,'image/jpeg',quality));
     if(token!==generation)return;
     if(blob && blob.size<980000){
      download(blob,'herbal_comparison.jpg');
      message('Saved '+Math.ceil(blob.size/1000)+' KB · '+output.width+' × '+output.height);
      return;
     }
    }
   }
   throw Error('Split this comparison into smaller groups to fit below 980 KB.');
  }catch(e){message(e.message,true);}
  finally{if(token===generation)$('download').disabled=false;}
 }
 function inspect(item){
  $('folio').textContent=item.id;
  $('reviewLabel').textContent=labels[item.status];
  $('full').alt=item.id+' illustration';
  $('full').src=base+item.cutout.path;
  for(const key of ['mask','outlines','cutout']){
   $(key).href=base+item[key].path;
   $(key).download=item.id+'-'+key+(key==='outlines'?'.json.gz':'.png');
  }
  detail.showModal();
 }
 function card(item){
  const article=document.createElement('article');
  const button=document.createElement('button');
  article.dataset.folio=item.id;
  button.setAttribute('aria-label',(tools.hidden?'View ':'Add to comparison ')+item.id);
  const image=document.createElement('img');
  image.loading='lazy';image.alt='';image.src=base+item.preview.path;
  const caption=document.createElement('span');
  caption.className='caption';
  const sheet=document.createElement('small');
  sheet.textContent=item.bifolium;
  caption.append(item.id,sheet);
  button.append(image,caption);
  button.onclick=()=>{
   if(tools.hidden){inspect(item);return;}
   rows.value=(rows.value.trimEnd()+' '+item.id).trimStart();
   preset.value='custom';render();
  };
  article.append(button);
  return article;
 }
 function browse(){
  const query=$('filter').value.toLowerCase().trim(),review=$('review').value;
  const matches=data.orders[sort.value].map(id=>data.assets[id]).filter(item=>{
   if(tools.hidden)return true;
   const name=[item.id,'quire '+item.quire,item.bifolium].join(' ').toLowerCase();
   return (review==='all'||review===item.status)&&name.includes(query);
  });
  $('cards').replaceChildren(...matches.map(card));
  $('coverage').textContent=matches.length;
  if(!matches.length)$('cards').textContent='No matching illustrations.';
 }
 function comparisonMode(open){
  tools.hidden=!open;
  compare.setAttribute('aria-expanded',String(open));
  compare.textContent=open?'Close comparison':'Compare';
  if(open)render();
  else{
   invalidate();canvas.hidden=true;
   $('filter').value='';$('review').value='all';
   saveLink();
  }
  browse();
 }
 function restore(){
  const params=new URLSearchParams(location.hash.slice(1)),saved=params.get('rows');
  sort.value=params.get('order')==='golf'?'golf':'manuscript';
  rows.value=saved||presets.bifolia;
  preset.value=Object.keys(presets).find(k=>presets[k]===rows.value)||'custom';
  comparisonMode(Boolean(saved));
 }
 try{
  const response=await fetch(base+'index.json');
  if(!response.ok)throw Error('Could not load the illustration catalogue.');
  data=await response.json();
  compare.disabled=sort.disabled=$('render').disabled=false;
  sort.onchange=()=>{browse();saveLink();};
  compare.onclick=()=>comparisonMode(tools.hidden);
  detail.onclick=event=>{if(event.target===detail)detail.close();};
  $('filter').oninput=browse;$('review').onchange=browse;
  rows.oninput=()=>{invalidate();preset.value='custom';};
  $('editor').onsubmit=event=>{event.preventDefault();render();};
  preset.onchange=()=>{
   if(preset.value==='custom'){rows.focus();return;}
   rows.value=presets[preset.value];render();
  };
  $('download').onclick=saveImage;
  $('recipe').onclick=()=>download(new Blob([JSON.stringify(layout,null,2)],{type:'application/json'}),'herbal_comparison.json');
  window.addEventListener('hashchange',restore);
  restore();
 }catch(error){$('cards').textContent=error.message;}
})();
