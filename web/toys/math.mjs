// Small allocation-friendly geometry helpers shared by simulation and rendering.
export const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
export const sub = (a,b) => a.map((x,i)=>x-b[i]);
export const dot = (a,b) => a.reduce((s,x,i)=>s+x*b[i],0);
export const cross = (a,b) => [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
export const norm = a => Math.hypot(...a);
export const key = (a,b) => a<b ? `${a}:${b}` : `${b}:${a}`;
export function random(seed) { let s=seed>>>0; return ()=>{s=(Math.imul(s,1664525)+1013904223)>>>0;return s/4294967296;}; }
export function hashPairs(points, radius, visit) {
  const cells=new Map(), dim=points[0].length;
  for(let i=0;i<points.length;i++) {
    const p=points[i], c=p.map(x=>Math.floor(x/radius));
    for(let x=-1;x<=1;x++) for(let y=-1;y<=1;y++) for(let z=dim===3?-1:0;z<=(dim===3?1:0);z++) {
      const k=dim===3?`${c[0]+x},${c[1]+y},${c[2]+z}`:`${c[0]+x},${c[1]+y}`;
      for(const j of cells.get(k)||[]) visit(i,j);
    }
    const k=c.join(','); if(!cells.has(k)) cells.set(k,[]); cells.get(k).push(i);
  }
}
