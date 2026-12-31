/** Browser-only consumer for ring.browser/1. No rendering or mechanics code. */
export async function loadRingMap(baseURL) {
  const base = new URL(baseURL, globalThis.location?.href);
  const [indexResponse, geometryResponse] = await Promise.all([
    fetch(new URL('map.json', base)), fetch(new URL('geometry.bin', base)),
  ]);
  if (!indexResponse.ok || !geometryResponse.ok) throw new Error('Map fetch failed');
  const [index, buffer] = await Promise.all([indexResponse.json(), geometryResponse.arrayBuffer()]);
  if (index.schema !== 'ring.browser/1') throw new Error('Unsupported map schema');
  return {index, buffer};
}

export function typedView(buffer, descriptor) {
  if (new Uint8Array(new Uint32Array([1]).buffer)[0] !== 1) {
    throw new Error('This reader requires a little-endian host');
  }
  const types = {'<f4': Float32Array, '<f8': Float64Array, '<u4': Uint32Array};
  const Type = types[descriptor.dtype];
  if (!Type) throw new Error('Unsupported array dtype');
  const length = descriptor.shape.reduce((a, b) => a*b, 1);
  if (length*Type.BYTES_PER_ELEMENT !== descriptor.byte_length) throw new Error('Invalid descriptor');
  return new Type(buffer, descriptor.byte_offset, length);
}

export function frameData(map, runId, frameIndex) {
  const run = map.index.runs.find(r => r.id === runId);
  if (!run || !Number.isInteger(frameIndex) || !run.frames[frameIndex]) throw new Error('Unknown frame');
  const mesh = map.index.meshes[run.mesh];
  const all = typedView(map.buffer, run.positions);
  const vertices = run.positions.shape[1];
  const positions = all.subarray(frameIndex*vertices*3, (frameIndex+1)*vertices*3);
  return {run, status: run.frames[frameIndex], positions,
          faces: typedView(map.buffer, mesh.F), X: typedView(map.buffer, mesh.X),
          outer: typedView(map.buffer, mesh.outer), fixed: typedView(map.buffer, mesh.fixed),
          materialAngles: typedView(map.buffer, mesh.material_angles)};
}

export function materialRim(frame) {
  // outer is already sorted by stored material angle. Never sort current xyz.
  const z = Array.from(frame.outer, id => frame.positions[3*id+2]);
  const theta = Array.from(frame.outer, id => frame.materialAngles[id]);
  const mean = z.reduce((a,b) => a+b,0)/z.length;
  const rms = Math.sqrt(z.reduce((a,b) => a+(b-mean)**2,0)/z.length);
  const power=[], amplitude=[], phase=[];
  for (let k=0; k<=Math.floor(z.length/2); k++) {
    let re=0, im=0;
    for (let j=0; j<z.length; j++) {
      const angle=2*Math.PI*k*j/z.length;
      re+=(z[j]-mean)*Math.cos(angle)/z.length;
      im-=(z[j]-mean)*Math.sin(angle)/z.length;
    }
    const weight=(k===0 || (z.length%2===0 && 2*k===z.length)) ? 1 : 2;
    power.push(k===0 ? 0 : weight*(re*re+im*im));
    amplitude.push(k===0 ? 0 : weight*Math.hypot(re,im));
    phase.push(Math.atan2(im,re));
  }
  let peak=1;
  for (let k=2; k<power.length; k++) if (power[k]>power[peak]) peak=k;
  return {theta,z,mean,rms,power,amplitude,phase,
          visibleK: rms>=frame.status.visibility_threshold ? peak : null};
}
