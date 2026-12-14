'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {heightAt,paint,predecessors}=require('../warp_maps.js');
const model=(warp_mm,grid_mm=4)=>({warp_mm,grid_mm,ny:warp_mm.length,nx:warp_mm[0].length});
function raster(current,previous=null,size=9) {
 let pixels;
 const ctx={createImageData:(w,h)=>({width:w,data:new Uint8ClampedArray(w*h*4)}),
            putImageData:image=>{pixels=image;}};
 paint({getContext:()=>ctx},current,previous,size);
 return (x,y)=>Array.from(pixels.data.slice((y*pixels.width+x)*4,(y*pixels.width+x)*4+3));
}
test('signed height starts at the fold and head, with contours and fixed saturation',()=>{
 const sampled=model([[-6,0],[0,6]]);
 assert.equal(heightAt(sampled,1,3),0);
 assert.equal(heightAt(sampled,0,0),-6);
 assert.equal(heightAt(sampled,4,4),6);
 const pixels=raster(model([[-6,6],[-6,6]]),null,49);
 assert.deepEqual(pixels(0,0),[0,0,255]);
 assert.deepEqual(pixels(48,0),[255,0,0]);
 assert.deepEqual(pixels(19,2),[90,90,90]); // first pixel strictly above -1.5 mm
});
test('difference uses current minus previous at equal mm with changed grid spacing',()=>{
 const reference=model([[0,2,4],[2,4,6],[4,6,8]],2);
 const current=model([[0,4],[4,8]]);
 const zero=raster(current,reference);
 for(const [x,y] of [[0,0],[1,7],[4,4],[8,8]])assert.deepEqual(zero(x,y),[255,255,255]);
 const raised=model([[2,6],[6,10]]);
 assert.deepEqual(raster(raised,reference)(2,4),[255,170,170]);
 assert.deepEqual(raster(reference,raised)(2,4),[170,170,255]);
 const narrower=model([[0,2],[2,4],[4,6]],2);
 assert.equal(heightAt(narrower,4,2),null);
 assert.deepEqual(raster(current,narrower)(7,4),[177,177,177]);
});
test('the preceding physical leaf comes from the stack even across numbering gaps',()=>{
 const lines=['f1','f11','f13','f58','f65'].map(in_front_of=>({in_front_of,block:'Q1–8'}));
 lines.push({in_front_of:'f70',block:'another block'});
 const prev=predecessors({lines});
 assert.equal(prev.get('f1'),null);
 assert.equal(prev.get('f13'),'f11');
 assert.equal(prev.get('f65'),'f58');
 assert.equal(prev.get('f70'),null);
});

test('switching the warp view replaces one frame per page and restores the original nodes',async()=>{
 const vm=require('node:vm'),fs=require('node:fs');
 const frames=new Set();
 function node(){
  return {isConnected:false,replaceWith(next){
   assert.ok(frames.delete(this),'only the current frame can be replaced');
   this.isConnected=false;next.isConnected=true;frames.add(next);
  }};
 }
 const originals=[node(),node()];
 for(const frame of originals){frame.isConnected=true;frames.add(frame);}
 const figures=new Map(originals.map((frame,i)=>['f'+(i+1)+'r',{querySelector:()=>frame}]));
 const api=vm.runInNewContext(fs.readFileSync(require.resolve('../warp_maps.js'),'utf8')+'\nAtlasMaps;',{
  document:{createElement:node},
  SG:{load:async path=>path.endsWith('index.json')?{surfaces:{},exterior:{head:'head.json'}}:{lines:[]}}
 });
 const view=api.createView(figures);
 const loading=view.show('warp');
 const first=[...frames];
 await view.show('warp-diff');await loading;
 assert.equal(frames.size,2);
 assert.ok(first.every(frame=>!frame.isConnected));
 assert.ok([...frames].every(frame=>frame.textContent==='No reconstructed height grid.'));
 view.show(null);
 assert.deepEqual([...frames],originals);
});

test('classifier and stain modes share the atlas page renderer',()=>{
 const {isMap}=require('../warp_maps.js');
 for(const mode of ['classifier','stain','warp','warp-diff'])assert.ok(isMap(mode));
 for(const mode of ['none','mattr','m:warp','unrecognised'])assert.ok(!isMap(mode));
});
