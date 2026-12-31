/** Hot-cache / response-order equivalence, including the Owner's two counterexamples. */
import assert from 'node:assert/strict';

export async function checkTargetEquivalence({url,send,evaluate,waitFor,settled,viewport,sourceCheck,report,setRequestHook}){
  await checkPendingLayout({url,send,evaluate,waitFor,settled,viewport,sourceCheck,report,setRequestHook});
  await viewport(1366,850);await send('Network.setCacheDisabled',{cacheDisabled:true});
  const snap=()=>evaluate('window.folds.snapshot()');
  const click=id=>evaluate(`document.querySelector(${JSON.stringify(id)}).click()`);
  const select=(id,value,type='change')=>evaluate(`(()=>{const e=document.getElementById(${JSON.stringify(id)});e.value=${JSON.stringify(String(value))};e.dispatchEvent(new Event(${JSON.stringify(type)},{bubbles:true}));})()`);
  const hash=value=>evaluate(`location.hash=${JSON.stringify(value)}`);
  const fresh=async value=>{const origin=await evaluate('performance.timeOrigin');await send('Page.navigate',{url:url+'?target-equivalence='+Math.random()+value});await waitFor(`performance.timeOrigin!==${origin}&&Boolean(window.folds)`);await settled();};
  let held=[];
  const hold=pattern=>{held=[];setRequestHook(p=>{if(p.responseStatusCode&&pattern.test(new URL(p.request.url).pathname)){held.push(p);return true;}return false;});};
  const waitHeld=async()=>{for(let i=0;i<200&&!held.length;i++)await new Promise(r=>setTimeout(r,25));assert.ok(held.length,'A real response must be held');};
  const release=async reverse=>{setRequestHook(null);const batch=held.splice(0);for(const p of reverse?batch.reverse():batch)await send('Fetch.continueRequest',{requestId:p.requestId});};
  const controls=()=>evaluate(`(()=>{const s=window.folds.snapshot(),t=s.target||s.navigation.requested||s.state;return{load:[Number(document.querySelector('#load').value),Number(document.querySelector('#load').max)],endpoints:[document.querySelector('#prev').disabled,document.querySelector('#next').disabled],scenario:document.querySelector('#scenario').value,point:Number(document.querySelector('#point').value),pointMax:Number(document.querySelector('#point').max),layers:['input','growth','boundary'].map(k=>document.getElementById(k).checked),target:t};})()`);
  const actual=async()=>{
    await settled();const s=await snap(),c=await controls(),t=s.target||s.state;
    assert.deepEqual(s.state,t,'At ready the display and target agree');if(s.target)assert.deepEqual(s.display,t);
    const params=new URLSearchParams((await evaluate('location.hash')).slice(1));
    for(const [k,v]of Object.entries(t))if(v!==undefined)assert.equal(params.get(k),typeof v==='boolean'?(v?'1':'0'):String(v),`URL ${k}`);
    assert.deepEqual(s.uploads.map(u=>[u.id,u.frame]),s.frames.filter(Boolean).map(f=>[f.id,f.fi]));
    assert.equal(c.load[0],s.loads.indexOf(t.g));assert.equal(c.load[1],s.loads.length-1);
    assert.deepEqual(c.endpoints,[t.g===s.loads[0],t.g===s.loads.at(-1)]);
    assert.deepEqual(c.layers,['input','growth','boundary'].map(k=>t[k]));
    const angle=t.point*(['ring','edge'].includes(t.view)?2*Math.PI:Math.PI);let nearest=0;s.pointAngles.forEach((a,i)=>{if(Math.abs(a-angle)<Math.abs(s.pointAngles[nearest]-angle))nearest=i;});assert.equal(c.point,nearest);
    await sourceCheck(s);
    return {target:t,controls:c,frames:s.frames.map(f=>f&&[f.id,f.fi,f.g]),uploads:s.uploads.map(u=>[u.id,u.frame]),points:s.frames.map(f=>f?.point),camera:s.camera};
  };
  report.targetEquivalence=[];
  for(const direction of ['seeds-to-step','step-to-seeds']){
    const forward=direction==='seeds-to-step',start=forward?'#view=ring&scenario=seeds&beta=.00005&g=.18':'#view=ring&scenario=step&g=.18';
    const destination=forward?'view=ring&scenario=step&g=.18':'view=ring&scenario=seeds&beta=.00005&g=.18';
    let reference;
    for(const mode of ['hot','delayed','reverse-release']){
      await fresh(start);
      if(mode==='hot'){await hash(destination);await settled();await hash(start);await settled();}
      else hold(forward?/\/stability\/data\/v1\/(?:map-b200u-s7|sensitivity-halfstep)\.json$/:/\/stability\/data\/v1\/map-b50u-s(?:7|19)\.json$/);
      await hash(destination);
      if(mode==='hot')await settled();else await waitHeld();
      const before=await controls();assert.equal(before.load[1],forward?20:8,'Controls use destination timeline before diagnostics');
      await click('#next');
      const expected=forward?.195:.24;
      assert.equal(Number(await evaluate("new URLSearchParams(location.hash.slice(1)).get('g')")),expected);
      // Neither next target needs the held .18 diagnostics; it can commit immediately.
      const first=await actual();assert.equal(first.target.g,expected);
      if(forward)assert.deepEqual(first.frames,[null,['sensitivity-halfstep',13,.195]],'Union-only frame remains missing on A');
      else assert.deepEqual(first.frames,[['map-b50u-s7',7,.24],['map-b50u-s19',7,.24]]);
      if(mode!=='hot'){await release(mode==='reverse-release');await new Promise(r=>setTimeout(r,80));}
      const after=await actual();assert.deepEqual(after,first,'Late completion cannot rewrite URL, target, frame or upload');
      if(reference)assert.deepEqual(after,reference,'Identical operations yield identical hot/delayed targets and display');else reference=after;
      report.targetEquivalence.push({direction,mode,...after});
    }
  }
  report.checks.push('review-03 bidirectional timeline counterexamples: hot, held and reverse response order agree at .195 missing A / .24 exact frames, controls, URL and GPU source');

  // Deep-link fields all differ from the retained .15 picture. Editing just one
  // field cannot copy any of the other six from that picture, even after failure.
  const deep='view=ring&g=.18&point=.25&az=.8&el=.7&zoom=1.1&growth=1';
  const expected={point:.25,az:.8,el:.7,zoom:1.1,growth:true,boundary:true,g:.18};
  for(const mode of ['hot','delayed','503']){
    await fresh('#view=ring&g=.15');
    if(mode==='hot'){await hash(deep);await settled();await hash('view=ring&g=.15');await settled();}
    else if(mode==='delayed')hold(/\/stability\/data\/v1\/map-b50u-s(?:7|19)\.json$/);
    else setRequestHook(p=>{if(p.responseStatusCode&&/\/stability\/data\/v1\/map-b50u-s(?:7|19)\.json$/.test(new URL(p.request.url).pathname)){send('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:503,body:btoa('target failure')});return true;}return false;});
    await hash(deep);
    if(mode==='hot')await settled();else if(mode==='delayed')await waitHeld();else await waitFor("window.folds.snapshot().navigation.status==='error'");
    await click('#boundary');
    const t=(await controls()).target;for(const [k,v]of Object.entries(expected))assert.equal(t[k],v,`${mode} unchanged deep-link ${k}`);
    if(mode==='delayed')await release(true);
    if(mode==='503'){setRequestHook(null);await click('#error button');}
    const result=await actual();for(const [k,v]of Object.entries(expected))assert.equal(result.target[k],v);
    report.targetEquivalence.push({direction:'deep-link-boundary-only',mode,...result});
  }
  report.checks.push('review-03 deep link with seven differing fields: boundary-only edit retains point, camera, growth and g through held diagnostics or 503 + retry');

  report.review01=[];
  for(const mode of ['hot','delayed','503']){
    setRequestHook(null);
    if(mode==='delayed')hold(/\/stability\/data\/v1\/map-b50u-s(?:7|19)\.json$/);
    if(mode==='503')setRequestHook(p=>{if(p.responseStatusCode&&/\/stability\/data\/v1\/map-b50u-s(?:7|19)\.json$/.test(new URL(p.request.url).pathname)){send('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:503,body:btoa('cold pointer failure')});return true;}return false;});
    const origin=await evaluate('performance.timeOrigin');await send('Page.navigate',{url:url+'?cold-pointer='+mode+'#view=ring&g=.18&point=.25'});
    await waitFor(`performance.timeOrigin!==${origin}&&Boolean(window.folds)`);
    if(mode==='hot')await settled();else if(mode==='delayed')await waitHeld();else await waitFor("window.folds.snapshot().navigation.status==='error'");
    await viewport(768,1024);await evaluate("document.querySelector('#rim-chart').scrollIntoView({block:'center'})");
    const hit=await evaluate(`(()=>{const e=document.querySelector('#rim-chart'),w=e.viewBox.baseVal.width,p=new DOMPoint(44+(w-56)*.6,75).matrixTransform(e.getScreenCTM());return{x:p.x,y:p.y};})()`);
    await send('Input.dispatchMouseEvent',{type:'mouseMoved',...hit});
    let t=(await snap()).target;assert.ok(Number.isFinite(t.point)&&Math.abs(t.point-.6)<.005);assert.doesNotMatch(await evaluate('location.hash'),/NaN|Infinity/);
    if(mode==='delayed')await release(true);
    if(mode==='503'){setRequestHook(null);await click('#error button');}
    const result=await actual();assert.ok(Math.abs(result.target.point-.6)<.005);assert.doesNotMatch(await evaluate("document.querySelector('#point-label').textContent"),/—/);
    report.review01.push({case:'cold-pointer-resize-retry',mode,...result});await viewport(1366,850);
  }
  report.checks.push('review-01 cold chart: hot/delayed/503 pointer and resize before first draw retain finite URL/material point through retry and exact source upload');
  for(const [source,view] of [['stability','ear'],['stability','attachment'],['attachment','ear']])for(const mode of ['delayed','503']){
    await fresh(source==='attachment'?'#view=attachment&input=1&growth=1':'#view=ring&scenario=stability&input=1&growth=1');
    const pattern=new RegExp('/'+view+'/data/.+/trajectory[.]json$');
    if(mode==='delayed')hold(pattern);else setRequestHook(p=>{if(p.responseStatusCode&&pattern.test(new URL(p.request.url).pathname)){send('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:503,body:btoa('cross-page failure')});return true;}return false;});
    await hash('view='+view+'&g=.4');if(mode==='delayed')await waitHeld();else await waitFor("window.folds.snapshot().navigation.status==='error'");
    assert.equal((await snap()).display,null);
    const dom=await evaluate(`({texts:['load-caption','rim-title','rim-help','point-label','attachment-area','attachment-finding','evidence-body','local-evidence'].map(id=>document.getElementById(id).textContent),layers:['growth-key','input-note'].map(id=>document.getElementById(id).hidden),controls:!document.querySelector('#experiment').hidden})`);
    assert.ok(dom.texts.every(t=>t===''));assert.deepEqual(dom.layers,[true,true]);assert.equal(dom.controls,true);
    if(mode==='delayed')await release(true);else{setRequestHook(null);await click('#error button');}
    await actual();assert.match(await evaluate("document.querySelector('#load-caption').textContent"),/目标自然面积/);assert.doesNotMatch(await evaluate("document.querySelector('#load-caption').textContent"),/Newton/);
    report.review01.push({case:'cross-page-descriptions',source,view,mode,dom});
  }
  report.checks.push('review-01 cross-page delay/503: null display clears descriptions, legends, rim help and attachment area while controls stay operable; successful retry restores matching evidence');

  // Continuous presentation edits and endpoint operations all read the target.
  // Freeze the playback clock so one input sequence has exactly the same ticks.
  const script=await send('Page.addScriptToEvaluateOnNewDocument',{source:`(()=>{const later=setTimeout.bind(window),cancel=clearTimeout.bind(window),jobs=new Map();let id=0;window.setTimeout=(fn,ms,...args)=>{if(ms!==850)return later(fn,ms,...args);jobs.set(--id,()=>fn(...args));return id;};window.clearTimeout=k=>k<0?jobs.delete(k):cancel(k);window.targetClock={next:()=>{const j=jobs.entries().next().value;if(!j)throw Error('No clock job');jobs.delete(j[0]);j[1]();},size:()=>jobs.size};})();`});
  let reference;
  for(const mode of ['hot','delayed','503']){
    await fresh('#view=ring&g=.15');
    if(mode==='hot'){await hash(deep);await settled();await hash('view=ring&g=.15');await settled();}
    else if(mode==='delayed')hold(/\/stability\/data\/v1\/map-b50u-s(?:7|19)\.json$/);
    else setRequestHook(p=>{if(p.responseStatusCode&&/\/stability\/data\/v1\/map-b50u-s(?:7|19)\.json$/.test(new URL(p.request.url).pathname)){send('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:503,body:btoa('continuous failure')});return true;}return false;});
    await hash(deep);if(mode==='hot')await settled();else if(mode==='delayed')await waitHeld();else await waitFor("window.folds.snapshot().navigation.status==='error'");
    await click('#zoom-in');await click('#zoom-in');await click('#zoom-out');
    await click('#input');await click('#boundary');await click('#growth');
    await select('point',10,'input');await select('point',20,'input');
    await evaluate(`(()=>{const e=document.querySelector('#surface');e.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}));e.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowUp',bubbles:true}));e.scrollIntoView({block:'center'});})()`);
    const rect=await evaluate(`(()=>{const r=document.querySelector('#surface').getBoundingClientRect();return{x:r.left+r.width/2,y:r.top+r.height/2};})()`);
    await send('Input.dispatchMouseEvent',{type:'mousePressed',...rect,button:'left',clickCount:1});
    await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:rect.x+10,y:rect.y+5,buttons:1});
    await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:rect.x+20,y:rect.y+10,buttons:1});
    await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:rect.x+20,y:rect.y+10,button:'left',clickCount:1});
    if(mode==='delayed')await release(true);
    if(mode==='503'){setRequestHook(null);await click('#error button');}
    const presented=await actual();
    assert.ok(Math.abs(presented.target.az-1.1)<1e-12);assert.ok(Math.abs(presented.target.el-.91)<1e-12);assert.ok(Math.abs(presented.target.zoom-1.2)<1e-12);
    assert.deepEqual(['input','growth','boundary'].map(k=>presented.target[k]),[true,false,true]);
    await click('#reset');
    assert.deepEqual((await snap()).camera,{az:-.45,el:.68,zoom:1});
    for(let i=0;i<12;i++)await click('#zoom-in');assert.equal((await controls()).target.zoom,1.7);
    for(let i=0;i<20;i++)await click('#zoom-out');assert.equal((await controls()).target.zoom,.65);
    await evaluate("document.querySelector('#surface').dispatchEvent(new KeyboardEvent('keydown',{key:'Home',bubbles:true}))");
    assert.deepEqual((await snap()).camera,{az:-.45,el:.68,zoom:1});
    await select('load',8,'input');await settled();assert.equal((await controls()).endpoints[1],true);
    await click('#prev');await click('#next');await settled();assert.equal((await snap()).target.g,.3);
    await select('load',0,'input');await settled();assert.equal((await controls()).endpoints[0],true);
    await click('#next');await click('#prev');await settled();assert.equal((await snap()).target.g,0);
    await click('#play');await evaluate('targetClock.next();targetClock.next();');await click('#play');
    assert.equal(await evaluate('targetClock.size()'),0);await settled();assert.equal((await snap()).target.g,.06);
    const result={presented,final:await actual()};
    if(reference)assert.deepEqual(result,reference);else reference=result;
    report.targetEquivalence.push({direction:'continuous-presentation-endpoints-play',mode,...result});
  }
  for(const sequence of ['pause-pending','advance-pending']){
    let reference;
    for(const mode of ['hot','delayed','503']){
      await fresh('#view=ring&g=.15');
      if(mode==='hot'){await hash('view=ring&g=.18');await settled();await hash('view=ring&g=.15');await settled();}
      else if(mode==='delayed')hold(/\/stability\/data\/v1\/map-b50u-s(?:7|19)\.json$/);
      else setRequestHook(p=>{if(p.responseStatusCode&&/\/stability\/data\/v1\/map-b50u-s(?:7|19)\.json$/.test(new URL(p.request.url).pathname)){send('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:503,body:btoa('clock failure')});return true;}return false;});
      await click('#play');await evaluate('for(let i=0;i<6;i++)targetClock.next()');
      if(mode==='hot')await settled();else if(mode==='delayed')await waitHeld();else await waitFor("window.folds.snapshot().navigation.status==='error'");
      assert.equal((await controls()).target.g,.18);assert.equal(await evaluate('targetClock.size()'),1);
      if(sequence==='advance-pending')await evaluate('targetClock.next();targetClock.next()');
      await click('#play');assert.equal(await evaluate('targetClock.size()'),0);
      if(mode==='delayed')await release(true);
      if(mode==='503'){setRequestHook(null);if(sequence==='pause-pending')await click('#error button');}
      const result=await actual();assert.equal(result.target.g,sequence==='pause-pending'?.18:.3);
      assert.equal((await snap()).playing,false);assert.equal(await evaluate('targetClock.size()'),0);
      if(reference)assert.deepEqual(result,reference);else reference=result;
      report.targetEquivalence.push({direction:sequence,mode,...result});
      if(sequence==='pause-pending'){
        assert.equal((await snap()).playbackMode,'paused');await click('#play');await settled();assert.equal((await snap()).target.g,.18);assert.equal(await evaluate('targetClock.size()'),1);
        await evaluate('targetClock.next()');await settled();assert.equal((await snap()).target.g,.24);await click('#play');assert.equal(await evaluate('targetClock.size()'),0);await actual();
      }
    }
  }
  report.checks.push('playback timing equivalence: six ticks reach .18 under hot/delayed/503; pause remains paused after release/retry; two further pending ticks reach .30 with no lost inputs or extra wakeups');
  await fresh('#view=ring&g=.15');
  setRequestHook(p=>{if(p.responseStatusCode&&/\/stability\/data\/v1\/map-b50u-s(?:7|19)\.json$/.test(new URL(p.request.url).pathname)){send('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:503,body:btoa('playing retry')});return true;}return false;});
  await click('#play');await evaluate('for(let i=0;i<6;i++)targetClock.next()');await waitFor("window.folds.snapshot().navigation.status==='error'");
  setRequestHook(null);await click('#error button');await settled();assert.equal((await snap()).playbackMode,'playing');assert.equal(await evaluate('targetClock.size()'),1);
  await evaluate('targetClock.next()');await settled();assert.equal((await snap()).target.g,.24);await click('#play');assert.equal(await evaluate('targetClock.size()'),0);await actual();
  report.checks.push('review-01 explicit playback: paused retry resumes .18 then .24; playing retry keeps exactly one existing clock and advances .24');
  await send('Page.removeScriptToEvaluateOnNewDocument',{identifier:script.identifier});
  report.checks.push('hot / delay / 503 equivalence: continuous point/layer/zoom/camera edits, target slider and endpoint prev/next, two playback ticks and pause, exact source and uploads');
}

// The target layout must outlive operations even before its first display exists.
export async function checkPendingLayout({url,send,evaluate,waitFor,settled,viewport,sourceCheck,report,setRequestHook}){
  await viewport(1366,850);report.pendingLayout=[];
  let held=[];
  const hook=mode=>{held=[];setRequestHook(p=>{if(p.responseStatusCode&&/\/ear\/data\/v1\/(narrow|broad)\/trajectory.json$/.test(new URL(p.request.url).pathname)){
    if(mode==='delayed')held.push(p);else send('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:503,body:btoa('first frame failure')});return true;}return false;});};
  const snap=()=>evaluate('window.folds.snapshot()');
  const fresh=async hash=>{const old=await evaluate('performance.timeOrigin');await send('Page.navigate',{url:url+'?layout='+Math.random()+hash});await waitFor(`performance.timeOrigin!==${old}&&Boolean(window.folds)`);};
  const measure=id=>evaluate(`(()=>{const e=document.getElementById('${id}'),r=e.getBoundingClientRect();return{top:r.top,y:r.top+r.height/2,x:r.left+r.width/2,scrollY,focus:document.activeElement===e,hit:document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)===e};})()`);
  const stable=(a,b,focus=false)=>{assert.ok(b.hit&&Math.abs(a.top-b.top)<2,JSON.stringify({a,b}));if(focus)assert.equal(b.focus,true);};
  const release=async mode=>{setRequestHook(null);await Promise.all(held.splice(0).map(p=>send('Fetch.continueRequest',{requestId:p.requestId})));if(mode==='503')await evaluate("document.querySelector('#error button').click()");await settled();};
  for(const input of ['click','keyboard'])for(const mode of ['hot','delayed','503']){
    setRequestHook(null);if(mode!=='hot')hook(mode);
    await fresh('#view=ear&g=.1');
    if(mode==='hot')await settled();else await waitFor(`!document.querySelector('#experiment').hidden&&window.folds.snapshot().navigation.status==='${mode==='503'?'error':'loading'}'`);
    if(mode!=='hot')assert.equal((await snap()).display,null);
    const id=input==='click'?'next':'load';await evaluate(`document.getElementById('${id}').scrollIntoView({block:'center'});document.getElementById('${id}').focus({preventScroll:true})`);
    const before=await measure(id);
    for(let i=0;i<2;i++){
      stable(before,await measure(id),input==='keyboard');
      if(input==='click'){
        await send('Input.dispatchMouseEvent',{type:'mousePressed',x:before.x,y:before.y,button:'left',clickCount:1});await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:before.x,y:before.y,button:'left',clickCount:1});
      }else{await send('Input.dispatchKeyEvent',{type:'rawKeyDown',key:'ArrowRight',code:'ArrowRight',windowsVirtualKeyCode:39});await send('Input.dispatchKeyEvent',{type:'keyUp',key:'ArrowRight',code:'ArrowRight',windowsVirtualKeyCode:39});}
      await evaluate('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
      stable(before,await measure(id),input==='keyboard');
    }
    assert.equal((await snap()).target.g,.3);
    if(mode==='503')await waitFor("window.folds.snapshot().navigation.status==='error'");
    const pending=await measure(id);await release(mode);const after=await measure(id);stable(before,after,input==='keyboard');
    const s=await snap();assert.equal(s.target.g,.3);assert.equal(Number(await evaluate("new URLSearchParams(location.hash.slice(1)).get('g')")),.3);assert.ok(s.frames.every(f=>f.g===.3));assert.deepEqual(s.uploads.map(u=>[u.id,u.frame]),s.frames.filter(Boolean).map(f=>[f.id,f.fi]));await sourceCheck(s);
    report.pendingLayout.push({input,mode,before,pending,after,g:s.target.g});
  }
  setRequestHook(null);await fresh('#view=ring&g=.15');await settled();hook('delayed');
  await evaluate("location.hash='view=ear&g=.1'");await waitFor("window.folds.snapshot().target.view==='ear'&&!document.querySelector('#experiment').hidden");
  assert.equal((await snap()).display,null);
  await evaluate("document.querySelector('#point').scrollIntoView({block:'center'});document.querySelector('#point').focus({preventScroll:true})");
  const before=await measure('point');await send('Input.dispatchKeyEvent',{type:'rawKeyDown',key:'ArrowRight',code:'ArrowRight',windowsVirtualKeyCode:39});await send('Input.dispatchKeyEvent',{type:'keyUp',key:'ArrowRight',code:'ArrowRight',windowsVirtualKeyCode:39});
  const point=(await snap()).target.point;assert.ok(point>0);stable(before,await measure('point'),true);
  await evaluate(`window.layoutSamples=[];window.samplingLayout=true;requestAnimationFrame(function sample(){if(!window.samplingLayout)return;window.layoutSamples.push(document.querySelector('#point').getBoundingClientRect().top);requestAnimationFrame(sample);});`);
  await release('delayed');await evaluate('window.samplingLayout=false');const samples=await evaluate('window.layoutSamples');assert.ok(samples.length);for(const top of samples)assert.ok(Math.abs(top-before.top)<2,JSON.stringify({before,samples}));const after=await measure('point');stable(before,after,true);assert.equal((await snap()).target.point,point);await sourceCheck(await snap());
  report.pendingLayout.push({input:'cross-page-point',before,after,point,samples});
  report.checks.push('review-02 null-display layout: native repeated same-coordinate clicks and ArrowRight at hot/delayed/503 reach .3; first response and cross-page point commit preserve control viewport/hit/focus');
}
