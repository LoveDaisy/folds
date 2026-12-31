/** Lossless edge.browser/1 reader. Coordinates are actual archived float64. */
import {typedView, materialRim} from '../ring/browser.mjs';
export {materialRim};
export async function loadEdge(baseURL) {
  const base=new URL(baseURL,globalThis.location?.href);
  const responses=await Promise.all(['index.json','geometry.bin'].map(n=>fetch(new URL(n,base))));
  if(responses.some(r=>!r.ok)) throw Error('Evidence fetch failed');
  const [index,buffer]=await Promise.all([responses[0].json(),responses[1].arrayBuffer()]);
  if(index.schema!=='edge.browser/1') throw Error('Unsupported edge schema');
  return {index,buffer};
}
export function frameData(map,id,frameIndex) {
  const run=map.index.runs.find(r=>r.id===id);
  if(!run || !Number.isInteger(frameIndex) || !run.frames[frameIndex]) throw Error('Unknown frame');
  const mesh=run.mesh, all=typedView(map.buffer,run.positions),n=run.positions.shape[1];
  return {run,status:run.frames[frameIndex],positions:all.subarray(frameIndex*n*3,(frameIndex+1)*n*3),
    faces:typedView(map.buffer,mesh.F),X:typedView(map.buffer,mesh.X),
    outer:typedView(map.buffer,mesh.boundary_outer),fixed:typedView(map.buffer,mesh.fixed),
    materialAngles:typedView(map.buffer,mesh.material_angles)};
}
