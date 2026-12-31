/** Test-owned NPZ identity, actual GPU highlights, framing, links and mobile input. */
import assert from 'node:assert/strict';
export async function checkResolution(c){
  const {go,ready,snap,evaluate,send,viewport,freshTarget,choose,click,audit,screenshot,waitFor,report,oracle,beginProjectionSequence,setFailure,releaseHeld,getExpected}=c;
  const selected=oracle.filter(o=>o.scene==='overfold'&&['narrow','refined'].includes(o.case));
  const lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
  for(const o of selected)for(const id of o.detailVertices)for(let k=0;k<3;k++){lo[k]=Math.min(lo[k],o.P[id*3+k]);hi[k]=Math.max(hi[k],o.P[id*3+k]);}
  const focus=[...lo,...hi];report.resolution={focus,frames:[],layouts:[],cold:[],dprNegatives:[]};
  // Explicit old cameras retain priority over the new default, including on reload.
  await viewport(1440,900);await go('scene=overfold&az=.65&el=.6&zoom=1.2');
  assert.ok(Math.abs((await snap()).state.camera.az-.65)<1e-12);await send('Page.reload');await ready();assert.equal((await snap()).state.camera.zoom,1.2);
  await go('');assert.ok(Math.abs((await snap()).state.camera.az+2.15)<1e-12);assert.equal((await snap()).state.camera.el,.44);
  assert.equal(await evaluate(`document.querySelector('#pair option[value=resolution]').hidden`),false);
  const cold=()=>evaluate(`(()=>{const nav=performance.getEntriesByType('navigation')[0],r=performance.getEntriesByType('resource');return {requests:1+r.length,bytes:nav.decodedBodySize+r.reduce((s,e)=>s+e.decodedBodySize,0),files:r.map(e=>new URL(e.name).pathname)};})()`);
  for(const [hash,refined,bins]of [['',false,1],['scene=overfold&pair=resolution&arm=b',true,1],['scene=overfold&pair=resolution&compare=1',true,2]]){
    await freshTarget();await go(hash);await audit();const r=await cold();
    assert.equal(r.files.filter(n=>n.endsWith('.bin')&&!n.includes('/fit-')).length,bins);
    assert.equal(r.files.some(n=>n.includes('refined')),refined);report.resolution.cold.push({hash,...r});
  }
  for(const [w,h]of [[1440,900],[768,900],[390,844],[360,844]]){
    await freshTarget();await viewport(w,h,w<540);await go('scene=overfold&pair=resolution&frame=7');await audit();await screenshot(`resolution-${w}-single-full.png`);
    await click('detail-view');await ready();assert.ok(Math.abs((await snap()).state.camera.az-2.1)<1e-12);assert.deepEqual({...((await snap()).state.camera),az:2.1},{az:2.1,el:.3,zoom:1,focus});await audit();await screenshot(`resolution-${w}-single-close.png`);
    await choose('condition','b');await audit();await screenshot(`resolution-${w}-fine-close.png`);
    await click('compare');await ready();beginProjectionSequence();await audit();await screenshot(`resolution-${w}-pair-close.png`);
    const layout=await evaluate(`(()=>{const ids=['play','load','load-label','reset','detail-view','compare'];return {w:innerWidth,scroll:document.documentElement.scrollWidth,nav:document.querySelector('.shell').getBoundingClientRect().height,boxes:Object.fromEntries(ids.map(id=>[id,document.getElementById(id).getBoundingClientRect().toJSON()]))};})()`);
    assert.equal(layout.scroll,w);assert.equal(layout.nav,48);
    for(const [id,r]of Object.entries(layout.boxes)){assert.ok(r.left>=0&&r.right<=w,`${w} ${id} horizontal reach`);if(w===390||w===360)assert.ok(r.bottom<=h,`${w} ${id} first-screen reach: ${r.bottom}`);}
    report.resolution.layouts.push(layout);
    for(let frame=0;frame<8;frame++){
      await choose('load',frame,'input');await audit();assert.deepEqual((await snap()).state.camera.focus,focus);
      const s=await snap(),text=await evaluate(`document.querySelector('#finding').textContent`),draws=(await evaluate('window.__gpu.draws')).filter(d=>d.mode===4);
      for(let slot=0;slot<2;slot++){
        const o=selected.find(o=>o.case===(slot?'refined':'narrow')&&o.frame===frame),d=draws[slot];
        assert.ok(Math.abs(s.frames[slot].rec.localMax-o.localMax)<1e-9);assert.ok(text.includes(`同一处最大角 ${o.localMax.toFixed(2)}°`));
        assert.equal(d.depthTest,true);assert.equal(d.data.filter((v,j)=>j%24===7&&v===1).length,o.marked.length);
        // The actual marked triangles and the end-peak faces remain inside the fixed all-frame box.
        for(const id of o.detailVertices)for(let k=0;k<3;k++)assert.ok(o.P[id*3+k]>=focus[k]&&o.P[id*3+k]<=focus[k+3]);
        // Actual GPU projection of these vertices fits the viewport at every stored frame.
        for(const id of o.detailVertices)for(let axis=0;axis<2;axis++){
          const {view:m,center:c,extent:e}=d.projection,v=[0,1,2].reduce((s,k)=>s+m[k*3+axis]*(Math.fround(o.P[id*3+k])-c[k]),0)/e[axis];
          assert.ok(Math.abs(v)<1.00001,'closeup must retain core/peak geometry including flat');
        }
      }
      if(w===1440)report.resolution.frames.push({frame,text,local:s.frames.map(f=>f.rec.localMax),global:s.frames.map(f=>f.rec.geometry.adjacent_angle_deg[2])});
      if(frame===0||frame===7)await screenshot(`resolution-${w}-pair-close-f${frame}.png`);
    }
    await click('compare');await ready();beginProjectionSequence();await audit();assert.equal((await snap()).frames[0].rec.case,'refined');await click('compare');await ready();beginProjectionSequence();await audit();
    const saved=(await snap()).state;await send('Page.reload');await ready();assert.deepEqual((await snap()).state,saved);await audit();
    // True playback exercises every frame, not just scrubbing. Projection stays locked.
    beginProjectionSequence();await click('play');await waitFor('grow.snapshot().ready&&grow.snapshot().state.step===0');getExpected().frame=0;await audit();
    for(let frame=1;frame<8;frame++){await waitFor(`grow.snapshot().ready&&grow.snapshot().state.step===${frame}`);getExpected().frame=frame;await audit();}
    await waitFor('!grow.snapshot().playing');assert.deepEqual((await snap()).state.camera.focus,focus);
    await click('reset');await ready();assert.equal((await snap()).state.camera.focus,undefined);await audit();await screenshot(`resolution-${w}-pair-reset.png`);
    if(w===390){
      await click('detail-view');await ready();const s=(await snap()).state.camera;
      const p=await evaluate(`(()=>{const r=document.querySelector('canvas').getBoundingClientRect();return {x:r.x+r.width*.4,y:r.y+r.height*.4};})()`);
      await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{id:1,...p}]});await send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{id:1,x:p.x+25,y:p.y+15}]});await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await ready();assert.notEqual((await snap()).state.camera.az,s.az);
      await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{id:1,...p},{id:2,x:p.x+60,y:p.y}]});
      for(const delta of [10,25])await send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{id:1,...p},{id:2,x:p.x+60+delta,y:p.y}]});
      await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await ready();assert.ok((await snap()).state.camera.zoom>1);await audit();await screenshot('resolution-phone-touch.png');
    }
  }
  for(const mode of ['404','wrong','hold']){
    await go('scene=overfold&pair=resolution&arm=b&frame=0');setFailure(mode);getExpected().frame=1;
    await evaluate(`(()=>{const e=document.querySelector('#load');e.value=1;e.dispatchEvent(new Event('input'));})()`);
    if(mode==='hold'){await waitFor('!grow.snapshot().ready');setFailure(null);await choose('condition','a');await releaseHeld();await ready();assert.equal((await snap()).frames[0].rec.case,'narrow');}
    else{await waitFor('Boolean(grow.snapshot().error)');assert.deepEqual((await snap()).uploads,[]);await screenshot(`resolution-${mode}-error.png`);setFailure(null);await click('retry');await ready();assert.equal((await snap()).frames[0].rec.case,'refined');}
    await audit();
  }
  // Both fractional/2x groups must actually begin a comparison sequence and reject one shifted frame.
  for(const deviceScaleFactor of [1.25,2]){
    await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor,mobile:true});
    await go('scene=coil&pair=mesh&frame=0&compare=1');beginProjectionSequence();await audit();
    await evaluate(`(()=>{const p=WebGLRenderingContext.prototype,original=p.viewport;p.viewport=function(x,y,w,h){return original.call(this,x+7,y,w,h);};window.restoreViewport=()=>p.viewport=original;})()`);
    await choose('load',13,'input');await assert.rejects(audit,/time\/arm\/input changed actual GPU projection/);await evaluate('restoreViewport()');report.resolution.dprNegatives.push({deviceScaleFactor,offset:7,rejected:true});
  }
  await viewport(390,844,true);await go('scene=overfold&pair=resolution&compare=1');await choose('input','material');await audit();await screenshot('resolution-phone-material.png');await choose('input','field');await audit();await screenshot('resolution-phone-field.png');
  await checkResolutionMarkers(c);
  await go('scene=overfold&pair=resolution&arm=b&frame=3');await audit();
  assert.ok(!await evaluate(`document.querySelector('#finding').textContent.includes('135.66')`));
  const command=await evaluate(`document.querySelector('#recompute').textContent`);assert.ok(command.includes('experiments.refinement.study --out /tmp/grow-refinement-new --work /tmp/grow-refinement-work'));assert.ok(!command.includes('--help'));
  await evaluate(`document.querySelector('#evidence').open=true`);await screenshot('resolution-phone-evidence.png');
  report.checks.push('resolution: original NPZ -> real GPU per-face highlight identity, fixed old material point and per-frame angles; all eight frames, full replay and common fixed closeup including flat and both final peaks; cold links, singles/pair, reload, reset, input modes, rapid switching; 360/390/tablet/desktop layout and mobile orbit/pinch; DPR1.25/2 +7px negatives rejected');
  console.log('resolution: all material, camera, replay, mobile and DPR negatives passed');
}

/** Three phone views plus a real single-arm race; also part of the full suite. */
export async function checkResolutionMarkers(c){
  const {go,ready,snap,evaluate,viewport,choose,click,audit,screenshot,report,beginProjectionSequence,getExpected}=c;
  await viewport(390,844,true);
  await go('scene=overfold&pair=resolution&frame=7&compare=1');
  await click('detail-view');await ready();beginProjectionSequence();await audit();
  report.markers={rasters:[],rapid:null,negatives:[]};
  const pixels=()=>evaluate(`(()=>{const c=document.querySelector('canvas'),g=c.getContext('webgl'),p=new Uint8Array(c.width*c.height*4);g.readPixels(0,0,c.width,c.height,g.RGBA,g.UNSIGNED_BYTE,p);return Array.from(p);})()`);
  const ink=p=>{let n=0;for(let j=0;j<p.length;j+=4)if(p[j+1]>p[j]*1.6&&p[j+2]>p[j]*1.8&&p[j+2]>35)n++;return n;};
  const assertInk=p=>assert.ok(ink(p)>10,'visible cyan material ink');
  const shape=await pixels();assert.equal(ink(shape),0,'shape keeps warm gold, no cyan');
  let warmGold=0;for(let j=0;j<shape.length;j+=4)if(shape[j]>shape[j+2]*1.5&&shape[j+1]>shape[j+2]*1.2)warmGold++;assert.ok(warmGold>10,'shape retains visible warm gold material');report.markers.shape={warmGold,cyanPixels:0};
  await screenshot('markers-390-shape.png');
  // Deliberately suppress only the material overlay, then force the old solid
  // overlay. Same field, normals, coordinates, camera and depth in all passes.
  const force=async mode=>{
    await evaluate(`(async()=>{const {Renderer}=await import('./render.mjs');window.markerDraw=Renderer.prototype.draw;Renderer.prototype.draw=function(frame,rect,camera,options){const g=this.gl,old=g.uniform1i,loc=this.u.detailFieldOn;g.uniform1i=function(l,v){return old.call(this,l,l===loc?0:v);};try{return markerDraw.call(this,frame,rect,camera,{...options,detail:${mode==='solid'}});}finally{g.uniform1i=old;}};})()`);
    await choose('input',getExpected().input);const p=await pixels();
    await evaluate(`(async()=>{const {Renderer}=await import('./render.mjs');Renderer.prototype.draw=markerDraw;})()`);
    return p;
  };
  for(const input of ['field','material']){
    await choose('input',input);await audit();
    const legend=await evaluate(`document.querySelector('#legend').textContent`);assert.ok(legend.includes('青蓝疏纹')&&legend.includes('纹间底色')&&legend.includes('λ'));
    const hatch=await pixels();assertInk(hatch);
    await screenshot(`markers-390-${input}.png`);
    const base=await force('none'),solid=await force('solid');
    let covered=0,gaps=0,outsideChanged=0;const bySlot=[];
    const draws=(await evaluate('window.__gpu.draws')).filter(d=>d.mode===4),width=await evaluate(`document.querySelector('canvas').width`);
    for(const d of draws){let n=0;const [x,y,w,h]=d.viewport;for(let yy=y;yy<y+h;yy++)for(let xx=x;xx<x+w;xx++){const j=(yy*width+xx)*4;if(hatch[j+1]>hatch[j]*1.6&&hatch[j+2]>hatch[j]*1.8&&hatch[j+2]>35)n++;}bySlot.push(n);}
    assert.ok(bySlot.every(n=>n>5),'both mesh slots show visible cyan ink');assert.equal(bySlot.reduce((s,n)=>s+n,0),ink(hatch),'actual framebuffer width assigns every cyan pixel to its slot');
    for(let j=0;j<base.length;j+=4){const same=(a,b)=>a[j]===b[j]&&a[j+1]===b[j+1]&&a[j+2]===b[j+2];if(!same(solid,base)){covered++;if(same(hatch,base))gaps++;}else if(!same(hatch,base))outsideChanged++;}
    assert.ok(covered>20&&gaps/covered>.4,'marked surface retains actual lambda base between sparse stripes');
    assert.equal(outsideChanged,0,'unmarked pixels keep original field and occlusion');
    assert.equal(ink(base),0,'lambda alone never produces cyan');
    assert.throws(()=>assertInk(solid),/visible cyan material ink/);
    report.markers.rasters.push({input,cyanPixels:ink(hatch),bySlot,covered,gaps,outsideChanged});
    report.markers.negatives.push({input,fault:'old solid gold overlay',rejected:true});
    await choose('input',input);await audit();
  }
  // Start with A only. Final B/f3 differs in slot identity, frame and size.
  await go('scene=overfold&pair=resolution&arm=a&frame=7&input=field');
  beginProjectionSequence();await audit();
  const expected=getExpected();Object.assign(expected,{pair:'resolution',arm:'b',frame:3});
  await evaluate(`(()=>{const c=document.querySelector('#condition'),p=document.querySelector('#pair'),l=document.querySelector('#load');for(let i=0;i<8;i++){c.value=i%2?'a':'b';c.dispatchEvent(new Event('change'));}p.value='direction';p.dispatchEvent(new Event('change'));c.value='b';c.dispatchEvent(new Event('change'));p.value='resolution';p.dispatchEvent(new Event('change'));c.value='b';c.dispatchEvent(new Event('change'));l.value=3;l.dispatchEvent(new Event('input'));})()`);
  await ready();await audit(); // No navigation before this external NPZ -> GPU audit.
  const actual=await snap();assert.equal(actual.uploads.length,1);assert.equal(actual.uploads[0].slot,0);assert.equal(actual.uploads[0].case,'refined');assert.equal(actual.uploads[0].frame,3);
  report.markers.rapid={expected:{...expected},uploads:actual.uploads,projectionLocked:true};
  // Simulate the exact false-final failure: genuine spread/f3 bytes are drawn,
  // while controls, frame records and receipts all claim refined/f3. Only the
  // independent raw/GPU checks may reject it; a controls-only check is insufficient.
  await evaluate(`(async()=>{const {Library}=await import('./data.mjs'),{Renderer}=await import('./render.mjs');window.markerLibraryFrame=Library.prototype.frame;window.markerRendererDraw=Renderer.prototype.draw;const spread=await markerLibraryFrame.call(new Library(),'overfold','spread',.09);Renderer.prototype.draw=function(frame,rect,camera,options){const result=markerRendererDraw.call(this,{...spread,rec:frame.rec,mesh:{...spread.mesh,materialDetail:frame.mesh.materialDetail}},rect,camera,options);return result;};})()`);
  await choose('input','field');
  await assert.rejects(audit,/requested GPU topology size|GPU vertex/);
  report.markers.negatives.push({fault:'spread/f3 GPU under claimed refined/f3 after rapid switch',rejected:true});
  await evaluate(`(async()=>{const {Renderer}=await import('./render.mjs');Renderer.prototype.draw=markerRendererDraw;})()`);
  await choose('input','field');await audit();
  report.checks.push('marker phone probe: shape + field + material, actual cyan pixels in both slots; lambda gaps and all outside pixels unchanged; old gold raster rejected; single A/f7 -> rapid switches -> refined B/f3 audited before navigation with fixed projection and original layers; wrong final spread GPU rejected');
}
