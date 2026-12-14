'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),zlib=require('node:zlib'),path=require('node:path');
const E=require('../edge_masks.js');
const root=path.join(__dirname,'../../data/manuscript/edge_stack');
const index=require('../../data/manuscript/edge_stack/index.json');
const binary=record=>fs.readFileSync(path.join(root,record.path));
const table=record=>JSON.parse(zlib.gunzipSync(binary(record)));

for(const [view,info] of Object.entries(index.views)){
 test(view+' decodes native masks and resolves all assigned leaves, sheets and voids',async()=>{
  const planes={},plies=table(info.files.plies),voids=table(info.files.voids);
  for(const key of E.kinds){
   const file=info.files[key],raw=binary(file);
   planes[key]=await E.decode(raw.buffer.slice(raw.byteOffset,raw.byteOffset+raw.byteLength),info.size,file.bits);
   assert.equal(planes[key].reduce((n,x)=>n+(x>0),0),file.pixels);
  }
  const owner=E.owner(planes.ply,planes.fold),records=new Map(plies.strips.map(s=>[s.index+1,s]));
  const counts=new Uint32Array(voids.voids.length+1);
  const layers=new Uint32Array(256);
  let mismatch=0;
  for(let i=0;i<owner.length;i++){
   const id=owner[i],s=records.get(id);
   layers[id]++;
   if(planes.ply[i]&&planes.fold[i]||planes.void[i]&&id||planes.surface[i]>2)mismatch++;
   if(s&&(planes.quire[i]!==s.quire||planes.bifolium[i]!==s.bifolium_number))mismatch++;
   if(id&&!s&&!index.covers[id])mismatch++;
   counts[planes.void[i]]++;
  }
  assert.equal(mismatch,0);
  assert.equal(new Set(plies.strips.map(s=>s.folio)).size,102);
  for(const [id,strip] of records)assert.equal(layers[id]===0,Boolean(strip.hidden_inside));
  for(const gap of voids.voids)assert.equal(counts[gap.id],gap.area_px);
  const id=plies.strips.find(s=>s.folio==='f27').index+1;
  const data={owner,labels:owner,strips:Object.fromEntries(records)};
  assert.equal(E.describe(data,'ply',owner.indexOf(id)).title,'f27');
  assert.equal(E.describe(data,'ply',owner.indexOf(0)),null);
 });
}
test('wide fore-edge preserves native coordinates at corners and between pixels',()=>{
 assert.deepEqual(E.nativePoint(0,0,1255,true),[1254,0]);
 assert.deepEqual(E.nativePoint(3837.75,1254.25,1255,true),[0,3837]);
 assert.deepEqual(E.nativePoint(73.4,310.2,3838,false),[73,310]);
});
