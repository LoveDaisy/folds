/** Additional independent Chrome probes; called by check-browser.mjs on the same owned CDP session. */
import assert from 'node:assert/strict';
import {isGrowColdResource} from './check-cold-resources.mjs';
export async function checkGrowth(c){
  const {go,ready,snap,evaluate,send,viewport,freshTarget,choose,click,auditGPU,screenshot,waitFor,report,oracle,beginProjectionSequence,getExpected,setFailure,releaseHeld}=c;
  const audit=()=>auditGPU(getExpected());
  report.growthCold=[];
  const cold=()=>evaluate(`(()=>{const n=performance.getEntriesByType('navigation')[0],r=performance.getEntriesByType('resource').filter(r=>!r.name.startsWith('data:'));return {origin:location.origin,requests:1+r.length,decodedBytes:n.decodedBodySize+r.reduce((s,r)=>s+r.decodedBodySize,0),resources:r.map(r=>({url:r.name,file:new URL(r.name).pathname,decodedBytes:r.decodedBodySize}))};})()`);
  for(const scene of ['overfold','fork','frond','coil']){
    await freshTarget();await viewport(1440,900);await go(scene==='overfold'?'':`scene=${scene}`);await audit();
    const r=await cold(),bins=r.resources.filter(r=>r.file.endsWith('.bin')&&!r.file.includes('/fit-'));
    assert.equal(bins.length,1);assert.ok(bins[0].file.includes(`/${scene}-`));
    assert.ok(r.resources.every(resource=>isGrowColdResource(resource.url,r.origin)));assert.ok(r.decodedBytes<1700000);
    report.growthCold.push({scene,...r});
  }
  console.log('growth: four cold opens passed');
  // Readouts are checked against independent NPZ calculations, including the second slot.
  report.growthReadouts=[];
  const labels={narrow:'集中到窄边',spread:'继续给宽带',relinked:'窄边 · 换连边',edge:'集中到窄边',broad:'继续给宽带'};
  async function checkReadout(hash,scene,cases,frame,compare){
    await go(hash);await audit();
    const finding=await evaluate(`document.querySelector('#finding').textContent`),expected=cases.map(name=>oracle.find(o=>o.scene===scene&&o.case===name&&o.frame===frame));
    for(const [slot,o]of expected.entries()){
      const name=scene==='overfold'&&hash.includes('pair=mesh')&&o.case==='narrow'?'窄边 · 原连边':labels[o.case];
      const prefix=compare?`第${slot+1}片（${name}）：`:name+'：',reading=scene==='overfold'?`这帧有 ${o.downFaces} 个朝下的三角面`:`这段有 ${o.tracePeakCount} 个局部峰（突出度 ≥ .005）`;
      assert.ok(finding.includes(prefix+reading),hash+' '+prefix+reading);
    }
    assert.equal((finding.match(scene==='overfold'?/个朝下的三角面/g:/个局部峰/g)||[]).length,cases.length,hash+' exactly one attributed count per displayed slot');
    assert.ok(!finding.includes('当前4峰'));
    report.growthReadouts.push({hash,finding,expected:expected.map(o=>({case:o.case,count:scene==='overfold'?o.downFaces:o.tracePeakCount}))});
  }
  for(const pair of ['direction','mesh'])for(const frame of [4,7])for(const arm of ['a','b'])for(const compare of [false,true]){
    const cases=['narrow',pair==='mesh'?'relinked':'spread'];
    await checkReadout(`scene=overfold&pair=${pair}&compare=${+compare}&arm=${arm}&frame=${frame}`,'overfold',compare?cases:[cases[arm==='a'?0:1]],frame,compare);
  }
  // Every saved ring frame, both single arms and the ordered comparison.
  for(let frame=0;frame<6;frame++)for(const arm of ['a','b'])for(const compare of [false,true]){
    const cases=['edge','broad'];
    await checkReadout(`scene=fork&trace=1&compare=${+compare}&arm=${arm}&frame=${frame}`,'fork',compare?cases:[cases[arm==='a'?0:1]],frame,compare);
  }
  await screenshot('desktop-fork-attributed-readout.png');
  await go('scene=overfold&pair=mesh&compare=1&frame=4');await screenshot('desktop-overfold-mesh-12-readout.png');
  report.checks.push('direct-link readouts: +12/+24 overfold growth/mesh comparisons and both single arms match NPZ cross products (0/8, 178/95, 178/159); all six fork frames report each displayed slot peak count without unowned current count');
  report.growthSpectrum=[];report.growthFocus=[];
  for(const frame of [0,5])for(const arm of ['a','b']){
    await go(`scene=fork&frame=${frame}&arm=${arm}`);
    await evaluate(`document.querySelector('#evidence').open=true`);
    const o=oracle.find(o=>o.scene==='fork'&&o.case===(arm==='a'?'edge':'broad')&&o.frame===frame);
    const spectrum=await evaluate(`(()=>{const dt=[...document.querySelectorAll('#frame-evidence dt')].find(e=>e.textContent==='主谱');return dt.nextElementSibling.textContent;})()`);
    assert.ok(spectrum.includes(o.visibleK===null?'全外圈无可辨主峰':`全外圈 k = ${o.visibleK}`));
    assert.ok(spectrum.includes('高度 RMS = '+o.rimRms.toExponential(5)));
    assert.ok(spectrum.includes('可辨阈值 '+o.visibilityThreshold.toExponential(5)));
    if(frame===0)assert.ok(!spectrum.includes('k = 1'));
    report.growthSpectrum.push({case:o.case,frame,spectrum});
  }
  // Exact material-angle membership, no atan2 reconstruction or rounded angle bounds.
  for(const frame of [0,5])for(const input of ['shape','material'])for(const arm of ['a','b'])for(const compare of [false,true]){
    await go(`scene=fork&frame=${frame}&input=${input}&arm=${arm}&compare=${+compare}`);
    const cases=compare?['edge','broad']:[arm==='a'?'edge':'broad'],lo=[Infinity,Infinity,Infinity],hi=[-Infinity,-Infinity,-Infinity];
    for(const name of cases){
      const o=oracle.find(o=>o.scene==='fork'&&o.case===name&&o.frame===frame),p=input==='material'?o.X:o.P;
      assert.equal(o.focusVertices.length,1200);
      for(const id of o.focusVertices)for(let k=0;k<3;k++){lo[k]=Math.min(lo[k],p[3*id+k]);hi[k]=Math.max(hi[k],p[3*id+k]);}
    }
    await click('detail-view');await ready();assert.deepEqual((await snap()).state.camera.focus,[...lo,...hi]);await audit();
    report.growthFocus.push({frame,input,arm,compare,cases,verticesPerArm:1200,focus:[...lo,...hi]});
  }
  report.checks.push('fork evidence: flat ring has no visible spectral peak at RMS 0; end-frame visible k/RMS match NPZ; local framing equals exact original [109,157) angle membership and r>.72 (1200 vertices/arm), flat/end shape/material, single/pair');
  console.log('growth: attributed readouts, visible spectrum and exact material focus passed');
  await go('frame=3&arm=b');assert.equal((await snap()).state.scene,'frond');await audit();
  for(const [w,h,label]of [[1440,900,'desktop'],[820,1180,'tablet'],[390,844,'phone']]){
    await freshTarget();await viewport(w,h,w===390);
    for(const scene of ['overfold','fork']){
      await go(`scene=${scene}`);await audit();
      const box=await evaluate(`({w:innerWidth,scroll:document.documentElement.scrollWidth,nav:document.querySelector('.shell').getBoundingClientRect().height,play:document.querySelector('#play').getBoundingClientRect().bottom,surface:document.querySelector('#surface').getBoundingClientRect().toJSON()})`);
      assert.equal(box.w,w);assert.equal(box.scroll,w);assert.equal(box.nav,48);assert.ok(box.play<=h);report[`${label}-${scene}-layout`]=box;
      await screenshot(`${label}-${scene}.png`);
      // Native range interaction, with trusted input events, reaches the exact raw end frame.
      await choose('load',0,'input');
      await evaluate(`window.rangeEvents=[];document.querySelector('#load').addEventListener('input',e=>rangeEvents.push({trusted:e.isTrusted,value:e.target.value}));`);
      const slider=await evaluate(`(()=>{const r=document.querySelector('#load').getBoundingClientRect();return {x:r.x+2,y:r.y+r.height/2,end:r.right-2};})()`);
      if(w===390){await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{id:1,x:slider.x,y:slider.y}]});for(let k=1;k<=8;k++)await send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{id:1,x:slider.x+(slider.end-slider.x)*k/8,y:slider.y}]});await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});}
      else{await send('Input.dispatchMouseEvent',{type:'mousePressed',x:slider.x,y:slider.y,button:'left',clickCount:1});for(let k=1;k<=8;k++)await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:slider.x+(slider.end-slider.x)*k/8,y:slider.y,button:'left',buttons:1});await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:slider.end,y:slider.y,button:'left',clickCount:1});}
      await ready();assert.equal((await snap()).state.step,scene==='fork'?5:7);getExpected().frame=scene==='fork'?5:7;
      const native=await evaluate('window.rangeEvents');assert.ok(native.length&&native.every(e=>e.trusted));(report.nativeGrowthInput??=[]).push({label,scene,events:native});await audit();
      // Actual mouse/touch orbit, native keyboard, reset and serialized local view.
      const {x,y,width,height}=box.surface,p={x:x+width*.5,y:y+height*.55};const before=(await snap()).state.camera.az;
      if(w===390){await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{id:1,...p}]});await send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{id:1,x:p.x+35,y:p.y+15}]});await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});}
      else{await send('Input.dispatchMouseEvent',{type:'mousePressed',...p,button:'left',clickCount:1});await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:p.x+35,y:p.y+15,button:'left',buttons:1});await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:p.x+35,y:p.y+15,button:'left',clickCount:1});}
      await ready();assert.notEqual((await snap()).state.camera.az,before);
      await evaluate(`document.querySelector('#surface').focus()`);await send('Input.dispatchKeyEvent',{type:'keyDown',key:'ArrowLeft',code:'ArrowLeft'});await send('Input.dispatchKeyEvent',{type:'keyUp',key:'ArrowLeft',code:'ArrowLeft'});await ready();await audit();
      await click('reset');await ready();await audit();
      if(scene==='fork'){await click('trace');await ready();await audit();}
      await click('detail-view');await ready();const local=(await snap()).state.camera;assert.ok(local.focus);await audit();await screenshot(`${label}-${scene}-local.png`);
      await send('Page.reload');await ready();assert.deepEqual((await snap()).state.camera,local);if(scene==='fork')assert.equal((await snap()).state.trace,true);await audit();
      beginProjectionSequence();await audit();await choose('load',2,'input');await audit();assert.deepEqual((await snap()).state.camera,local);
      await click('reset');await ready();await click('compare');await ready();beginProjectionSequence();await audit();await screenshot(`${label}-${scene}-compare-6.png`);
      await choose('load',scene==='fork'?5:7,'input');await audit();await screenshot(`${label}-${scene}-compare.png`);
      const ds=(await evaluate('window.__gpu.draws')).filter(d=>d.mode===4);assert.equal(ds.length,2);assert.equal(ds[0].viewport[2],ds[1].viewport[2]);assert.equal(ds[0].viewport[3],ds[1].viewport[3]);
      if(w===390){assert.equal(ds[0].viewport[0],ds[1].viewport[0]);assert.ok(ds[0].viewport[1]>ds[1].viewport[1]);assert.ok(await evaluate(`document.querySelector('#play').getBoundingClientRect().bottom<=innerHeight`));}
      await choose('input','material');await audit();await screenshot(`${label}-${scene}-where.png`);
      await choose('input','shape');await audit();
    }
    console.log('growth: '+label+' gestures, native range, local and comparison passed');
  }
  report.checks.push('new scenes desktop/tablet/390x844: native mouse/touch orbit, keyboard, same-scale pairs, material input, local material framing, reset and exact URL reload; cold open loads only current trajectory/frame');
  // Follow the exact same original material vertices and peak IDs through real GPU uploads.
  await viewport(1440,900);
  for(let frame=0;frame<6;frame++){
    await go(`scene=fork&frame=${frame}&compare=1&trace=1`);await audit();
    const probe=await evaluate('window.__gpu');const paths=probe.draws.filter(d=>d.mode===3),points=probe.draws.filter(d=>d.mode===0&&d.uniforms.mode?.[0]===4);
    for(let i=0;i<2;i++){
      const o=oracle.find(o=>o.scene==='fork'&&o.case===(i?'broad':'edge')&&o.frame===frame);
      assert.equal(paths[i].count,48);assert.equal(paths[i].depthTest,true);
      assert.deepEqual(paths[i].data.filter((_,j)=>j%8<3),o.trace.flatMap(id=>o.P.slice(id*3,id*3+3).map(Math.fround)));
      if(frame>=2){assert.equal(points[i].count,o.peakVertices.length);assert.equal(points[i].depthTest,true);assert.deepEqual(points[i].data.filter((_,j)=>j%8<3),o.peakVertices.flatMap(id=>o.P.slice(id*3,id*3+3).map(Math.fround)));}
    }
  }
  await go('scene=fork&frame=5&trace=1');await click('play');await waitFor('grow.snapshot().ready&&grow.snapshot().state.step===0');await waitFor('grow.snapshot().ready&&grow.snapshot().state.step===2');await click('play');assert.equal((await snap()).state.trace,true);
  report.checks.push('fork material trace and peak marker GPU coordinates equal NPZ at all 6 actual frames on both arms, depth tested without raised coordinates; 1/4 peaks at stated original vertices; replay retains tracking');
  await go('scene=overfold&frame=7');await audit();
  const deep=(await snap()).frames[0].rec,draw=(await evaluate('window.__gpu.draws')).find(d=>d.mode===4),o=oracle.find(o=>o.scene==='overfold'&&o.case==='narrow'&&o.frame===7);
  const [a,b]=deep.geometry.max_angle_pair,shared=o.F.slice(a*3,a*3+3).filter(id=>o.F.slice(b*3,b*3+3).includes(id));assert.equal(shared.length,2);
  for(const id of shared){const corner=(f)=>draw.data.slice((f*3+o.F.slice(f*3,f*3+3).indexOf(id))*8+3,(f*3+o.F.slice(f*3,f*3+3).indexOf(id))*8+6);assert.ok(Math.hypot(...corner(a).map((x,k)=>x-corner(b)[k]))>.5,'acute faces must retain distinct corner normals');}
  for(const frame of [4,5]){await go(`scene=overfold&frame=${frame}`);await audit();assert.equal((await snap()).frames[0].rec.geometry.down_faces>0,frame===5);}
  await go('scene=overfold&pair=mesh&frame=7&compare=1');await audit();await screenshot('desktop-overfold-relinked.png');
  report.checks.push('deep fold +12/+16 down-face distinction, raw end vertices and path/replay credential; acute face normals remain separate; relinked is explicit independent challenge');
  await go('scene=coil&pair=mesh&frame=13&compare=1');await click('meet-view');await ready();const meeting=(await snap()).state.camera;assert.ok(meeting.focus);await audit();await screenshot('desktop-coil-meeting.png');await send('Page.reload');await ready();assert.deepEqual((await snap()).state.camera,meeting);await audit();
  await choose('input','material');assert.equal(await evaluate(`document.querySelector('#meet-view').hidden`),true);await choose('input','shape');
  await go('scene=coil&frame=11');assert.equal(await evaluate(`document.querySelector('#meet-view').disabled`),true);await audit();
  for(const pair of ['direction','mesh']){await go(`scene=overfold&pair=${pair}&compare=1`);const cmd=await evaluate(`document.querySelector('#recompute').textContent`);for(const name of ['narrow',pair==='mesh'?'relinked':'spread'])assert.ok(cmd.includes('--case '+name+' --out /tmp/grow-'+name)&&cmd.includes('experiments.overfold.audit /tmp/grow-'+name));}
  console.log('growth: material trace, deep credentials and coil meeting passed');
  // New scene failures exercise the shared loader and stale-response token too.
  for(const scene of ['overfold','fork']){
    for(const mode of ['404','wrong','hold']){
      setFailure(mode);await go(`scene=${scene}&frame=0`);await evaluate(`(()=>{const e=document.querySelector('#load');e.value=1;e.dispatchEvent(new Event('input'));})()`);
      if(mode==='hold'){
        await waitFor('!grow.snapshot().ready');await choose('condition','b');setFailure(null);await releaseHeld();await ready();assert.equal((await snap()).frames[0].rec.case,scene==='fork'?'broad':'spread');
      }else{await waitFor('Boolean(grow.snapshot().error)');assert.deepEqual((await snap()).uploads,[]);setFailure(null);await click('retry');await ready();}
      assert.equal((await snap()).frames[0].rec.frame,1);
    }
  }
  // Reproduce 7px single-frame viewport drift: the expected sequence never keys by returned camera/viewport.
  await viewport(390,844,true);await go('scene=coil&pair=mesh&frame=0&compare=1');beginProjectionSequence();await audit();
  await evaluate(`(()=>{const p=WebGLRenderingContext.prototype,original=p.viewport;p.viewport=function(x,y,w,h){return original.call(this,x+7,y,w,h);};window.restoreViewport=()=>p.viewport=original;})()`);
  await choose('load',2,'input');await assert.rejects(audit,/time\/arm\/input changed actual GPU projection/);await evaluate('restoreViewport()');
  report.checks.push('negative: k0 -> k2 injected +7px actual viewport shift rejected under explicit fixed projection sequence, with no actual viewport/camera in grouping key');
  await go('scene=coil&frame=0&compare=1');
  // Force history writes to refuse for 600ms. Rendering may be visible while ready remains false.
  await evaluate(`(()=>{const original=history.replaceState.bind(history),until=performance.now()+600;history.replaceState=(...args)=>{if(performance.now()<until)throw Error('quota-probe');return original(...args);};document.querySelector('#contact').click();document.querySelector('#next').click();})()`);
  await waitFor(`document.querySelector('#surface').style.visibility==='visible'&&!grow.snapshot().ready`);
  assert.equal(await evaluate(`document.querySelector('#loading').hidden`),true);await screenshot('phone-url-quota-visible.png');await ready();
  assert.equal((await snap()).state.step,1);report.checks.push('negative: URL quota delays readiness; successful canvas draw immediately hides loading, so continuous input never overlays visible surface');
}
