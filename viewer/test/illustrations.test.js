'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {presets,rowsFor,arrange}=require('../illustrations.js');
const library=require('../../data/manuscript/illustration_masks/index.json');
const maps=require('../../data/manuscript/atlas_masks/index.json');
const fs=require('node:fs'),zlib=require('node:zlib');
const layout=JSON.parse(zlib.gunzipSync(fs.readFileSync(require.resolve('../data/layout.json.gz'))));

test('gallery includes every illustration exactly once in each Atlas order',()=>{
 const nodes=new Map(layout.nodes.map(n=>[n.id,n.pages]));
 const included=p=>Object.hasOwn(library.assets,p);
 assert.deepEqual(library.orders.manuscript,layout.folio_pages.filter(included));
 assert.deepEqual(library.orders.golf,layout.orders.path1.flatMap(n=>nodes.get(n)).filter(included));
 for(const order of Object.values(library.orders)){
  assert.deepEqual([...order].sort(),Object.keys(library.assets).sort());
 }
 for(const item of Object.values(library.assets)){
  assert.equal(item.preview.path,'preview/'+item.preview.sha256+'.webp');
  assert.notEqual(item.preview.path,item.cutout.path);
 }
});

test('all comparison presets use catalogue panels, original scale and contained placements',()=>{
 for(const text of Object.values(presets)){
  const rows=rowsFor(text,library),plan=arrange(rows,library.assets);
  assert.deepEqual(plan.placements.map(p=>p.id),rows.flat());
  for(const p of plan.placements){
   const {cutout,mask}=library.assets[p.id];
   const scale=plan.pixels_per_mm/cutout.pixels_per_mm;
   assert.deepEqual(p.size,[Math.round(cutout.width*scale),Math.round(cutout.height*scale)]);
   assert.ok(p.xy.every((x,i)=>x>=0 && x+p.size[i]<=plan.dimensions[i]));
   assert.equal(p.mask_sha256,mask.sha256);
  }
 }
});
test('saved rows preserve the catalogue foldout order, repeats and reviewed revision',()=>{
 assert.deepEqual(rowsFor('F90v, f4r; f4r\nf95r',library),[['f90v2','f90v1','f4r'],['f4r'],['f95r1','f95r2']]);
 assert.equal(library.assets.f4r.status,'reviewed_revision');
 assert.throws(()=>rowsFor('f999r',library),/No Herbal mask/);
 assert.throws(()=>rowsFor('constructor',library),/No Herbal mask/);
 assert.throws(()=>rowsFor('f4v '.repeat(151),library),/150/);
});
test('panel mapping accounts for f101 and for unmeasured outer panels',()=>{
 assert.deepEqual(maps.pages.f101v.panels,['101.1v','101.2v']);
 assert.deepEqual(maps.pages.f90v2.panels,['090.2v']);
 assert.ok(maps.pages.f90v2.classifier && !maps.pages.f90v2.stain);
 assert.ok(maps.pages.f90v1.stain);
 const panels=Object.values(maps.pages).flatMap(entry=>entry.panels);
 assert.deepEqual(panels.sort(),Object.keys(maps.sources).sort());
});

test('Rosettes has both masks on each outer page and a single unfolded inside',()=>{
 const outside=['f85r1','f85r2','f86v3','f86v4','f86v5','f86v6'];
 const inside=['f85v1','f85v2','f86r3','f86r4','f86r5','f86r6'];
 const faces=page=>maps.pages[page].panels.map(uid=>maps.sources[uid].folio);
 assert.deepEqual(faces('fRos').sort(),inside);
 for(const page of outside){
  assert.deepEqual(faces(page),[page]);
 }
 for(const page of [...outside,'fRos']){
  const row=maps.pages[page];
  assert.ok(row.classifier&&row.stain&&maps.rosettes.captures[row.capture]);
  assert.notEqual(row.classifier.sha256,row.stain.sha256);
 }
 for(const face of inside)assert.equal(maps.pages[face],undefined);
});
