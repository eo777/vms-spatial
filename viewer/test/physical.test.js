'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {project, relief} = require('../physical.js');

test('recorded word corners use the page-wide homogeneous transform', () => {
  assert.deepEqual(project([[2,0,4],[0,3,6],[0,0,2]],[3,8]), [5,15]);
});

test('the same metric cells render in plan view and tilted relief', () => {
  const model={nx:3,ny:2,grid_mm:4,warp_mm:[[0,1,0],[0,-1,0]]};
  const draws=[];
  const ctx={fillRect(){},beginPath(){},moveTo(x,y){draws.push([x,y]);},
    lineTo(){},closePath(){},fill(){},stroke(){},fillText(){}};
  const canvas={width:700,height:400,getContext(){return ctx;}};
  relief(canvas,model,0,0);
  assert.equal(draws.length,2);
  const flat=draws.splice(0);
  relief(canvas,model,30,50);
  assert.equal(draws.length,2);
  assert.notDeepEqual(draws,flat);
  assert.ok(draws.flat().every(Number.isFinite));
});
