/** Node 22+: independent DFT and binary coordinate/metadata integrity. */
import fs from 'node:fs/promises';
import path from 'node:path';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {frameData,materialRim} from './browser.mjs';
const root=process.argv[2] || 'experiments/edge/data/v1';
const index=JSON.parse(await fs.readFile(path.join(root,'index.json'),'utf8'));
assert.equal(index.schema,'edge.browser/1');
const bytes=await fs.readFile(path.join(root,'geometry.bin'));
const map={index,buffer:bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength)};
let frames=0,maxRmsError=0,maxPowerError=0;
for(const run of index.runs) {
  for(const [name,sha] of Object.entries(run.archive_sha256)) {
    const content=await fs.readFile(path.join(root,run.archive,name));
    assert.equal(createHash('sha256').update(content).digest('hex'),sha);
  }
  const meta=JSON.parse(await fs.readFile(path.join(root,run.archive,'history.json'),'utf8'));
  assert.deepEqual(run.config,meta.config);
  for(let i=0;i<run.frames.length;i++) {
    const f=frameData(map,run.id,i),rim=materialRim(f),s=f.status;
    const err=Math.abs(rim.rms-s.rim_rms); maxRmsError=Math.max(maxRmsError,err);
    assert.ok(err<1e-12);
    assert.equal(rim.visibleK,s.visible_k);
    assert.equal(s.usable_visible_k,s.usable_equilibrium?s.visible_k:null);
    for(let k=0;k<rim.power.length;k++) {
      const err=Math.abs(rim.power[k]-s.power[k]); maxPowerError=Math.max(maxPowerError,err);
      assert.ok(err<1e-12);
    }
    const archive=meta.frames[i];
    assert.equal(archive.g,s.g);assert.equal(archive.load,s.load);
    assert.deepEqual(archive.geometry,s.geometry);
    assert.equal(archive.solver.force_converged,s.force_converged);
    assert.equal(s.usable_equilibrium, s.force_converged && s.geometry.status==='certified_no_intersection' &&
      archive.validity.finite && archive.validity.fixed_position_error===0 && !archive.failure);
    const fixed=run.mesh.fixed_positions;
    const coords=new Float64Array(map.buffer,fixed.byte_offset,fixed.byte_length/8);
    for(let j=0;j<f.fixed.length;j++) for(let d=0;d<3;d++) assert.equal(f.positions[3*f.fixed[j]+d],coords[3*j+d]);
    frames++;
  }
}
const result={schema:'edge.browser-check/1',status:'passed',frames,maxRmsError,maxPowerError,
  note:'Node uses the browser reader and independent direct DFT. Python audit binds these float64 bytes to NPZ.'};
await fs.writeFile(path.join(root,'browser-check.json'),JSON.stringify(result,null,2)+'\n');
console.log(JSON.stringify(result,null,2));
