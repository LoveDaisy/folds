/** Node check of the exact browser reader against all exported frames. */
import {readFileSync} from 'node:fs';
import {resolve} from 'node:path';
import assert from 'node:assert/strict';
import {frameData,materialRim} from './browser.mjs';
const root=resolve(process.argv[2] || 'experiments/ring/data/v1');
const index=JSON.parse(readFileSync(resolve(root,'map.json'),'utf8'));
const bytes=readFileSync(resolve(root,'geometry.bin'));
const buffer=bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength);
let count=0, maxRMS=0, maxPower=0;
for (const run of index.runs) for (const frame of run.frames) {
  const data=frameData({index,buffer},run.id,frame.frame);
  const rim=materialRim(data);
  maxRMS=Math.max(maxRMS,Math.abs(rim.rms-frame.rim_rms));
  assert.ok(Math.abs(rim.rms-frame.rim_rms)<1e-7);
  assert.equal(rim.visibleK,frame.visible_k);
  for (let k=0;k<rim.power.length;k++) {
    maxPower=Math.max(maxPower,Math.abs(rim.power[k]-frame.power[k]));
    assert.ok(Math.abs(rim.power[k]-frame.power[k])<1e-7);
  }
  for (const id of data.fixed) {
    assert.equal(data.positions[3*id+2],0);
    assert.ok(Math.abs(data.positions[3*id]-data.X[2*id])<1e-7);
    assert.ok(Math.abs(data.positions[3*id+1]-data.X[2*id+1])<1e-7);
  }
  count++;
}
console.log(JSON.stringify({schema:'ring.browser-check/1',frames:count,max_rms_error:maxRMS,
                           max_power_error:maxPower,result:'passed'},null,2));
