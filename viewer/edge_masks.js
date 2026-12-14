"use strict";
// One sample per original photo pixel. Canvas decoding would truncate 16-bit void IDs.
const EdgeMasks=(()=>{
 const kinds=['ply','fold','quire','bifolium','surface','void'];
 function paeth(a,b,c){
  const p=a+b-c,da=Math.abs(p-a),db=Math.abs(p-b),dc=Math.abs(p-c);
  return da<=db&&da<=dc?a:db<=dc?b:c;
 }
 async function decode(bytes,[w,h],depth){
  const v=new DataView(bytes);
  if(v.getUint32(0)!==0x89504e47||v.getUint32(4)!==0x0d0a1a0a||v.getUint32(12)!==0x49484452||
     v.getUint32(16)!==w||v.getUint32(20)!==h||v.getUint8(24)!==depth||v.getUint32(25)!==0||
     ![8,16].includes(depth))throw Error('Unexpected edge mask format');
  const blocks=[];
  for(let i=8;i+12<=v.byteLength;){
   const n=v.getUint32(i),tag=v.getUint32(i+4);
   if(i+12+n>v.byteLength)throw Error('Incomplete PNG chunk');
   if(tag===0x49444154)blocks.push(new Uint8Array(bytes,i+8,n));
   i+=n+12;
  }
  const stream=new Blob(blocks).stream().pipeThrough(new DecompressionStream('deflate'));
  const raw=new Uint8Array(await new Response(stream).arrayBuffer());
  const step=depth/8,stride=w*step+1;
  if(raw.length!==stride*h)throw Error('Incomplete edge mask');
  const labels=step===1?new Uint8Array(w*h):new Uint16Array(w*h);
  for(let y=0;y<h;y++){
   const start=y*stride,filter=raw[start];
   if(filter>4)throw Error('Unknown PNG row filter');
   for(let i=start+1;i<start+stride;i++){
    const a=i>start+step?raw[i-step]:0,b=y?raw[i-stride]:0,c=y&&i>start+step?raw[i-stride-step]:0;
    if(filter===1)raw[i]+=a;
    if(filter===2)raw[i]+=b;
    if(filter===3)raw[i]+=(a+b)>>1;
    if(filter===4)raw[i]+=paeth(a,b,c);
   }
   if(step===1)labels.set(raw.subarray(start+1,start+stride),y*w);
   else for(let x=0;x<w;x++)labels[y*w+x]=(raw[start+1+2*x]<<8)|raw[start+2+2*x];
  }
  return labels;
 }
 function owner(ply,fold){
  const result=new Uint8Array(ply.length);
  for(let i=0;i<result.length;i++)result[i]=ply[i]||fold[i];
  return result;
 }
 // Rotate the tall fore-edge counterclockwise on wide displays.
 function nativePoint(x,y,nativeWidth,turned){
  return turned?[nativeWidth-1-Math.floor(y),Math.floor(x)]:[Math.floor(x),Math.floor(y)];
 }
 function describe(data,layer,offset){
  const id=data.labels[offset],pixel=data.owner[offset],s=data.strips[pixel];
  if(!id||layer==='photo')return null;
  if(layer==='void'){
   const gap=data.gaps[id];
   return {id,title:'Void '+id,detail:[gap.front||'Unknown',gap.back||'Unknown'].join(' – ')+
    ' · '+gap.area_px.toLocaleString('en-US')+' px'+(gap.certain?'':' · estimated neighbours')};
  }
  if(!s)return null;
  const name=s.folio+(s.ply==='leaf'?'':' '+s.ply);
  const quire='Quire '+s.quire,sheet='Bifolium '+s.bifolium;
  const evidence=s.visible?'':' · estimated boundaries';
  const leaf={id,title:name,detail:quire+' · '+sheet+evidence,folio:s.folio};
  if(layer==='surface')return {id,title:id===1?'Recessed surface':'Projecting margin',detail:name+' · '+quire};
  if(layer==='quire')return {id,title:quire,detail:name+' · '+sheet+evidence};
  if(layer==='bifolium')return {id,title:sheet,detail:name+' · '+quire+evidence};
  return leaf;
 }
 return {kinds,decode,owner,nativePoint,describe};
})();
if(typeof module!=='undefined')module.exports=EdgeMasks;
