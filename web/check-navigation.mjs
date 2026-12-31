/** Browser navigation probes. Invoked by check-browser with its isolated CDP session. */
import assert from 'node:assert/strict';

export async function checkNavigation({url,send,evaluate,waitFor,settled,viewport,go,snap,sourceCheck,report,resourcesOnly=false,setRequestHook}){
  const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  const readyView=view=>`window.folds?.snapshot().navigation.status==='ready'&&window.folds.snapshot().state.view===${JSON.stringify(view)}`;
  const resourceSnapshot=()=>evaluate(`({hash:location.hash,viewport:[innerWidth,innerHeight],entries:performance.getEntriesByType('resource').map(r=>({path:new URL(r.name).pathname,decodedBodySize:r.decodedBodySize})),...(()=>{const a=performance.getEntriesByType('resource');return{count:a.length,decodedBodySize:a.reduce((n,r)=>n+r.decodedBodySize,0)}})()})`);
  const fresh=async hash=>{
    const old=await evaluate('performance.timeOrigin');
    await send('Page.navigate',{url:url+'?navigation='+Math.random()+hash});
    await waitFor(`performance.timeOrigin!==${old}&&Boolean(window.folds)`);await settled();
  };
  await send('Network.setCacheDisabled',{cacheDisabled:true});await viewport(1366,850);
  report.resources=[];
  for(const [hash,family,trajectories]of [
    ['', 'ring', []],['#view=edge&scenario=mixed&g=.06','edge',[]],
    ['#view=ear&scenario=area&g=.4','ear',['v1/narrow','v1/broad']],
    ['#view=attachment','attachment',['v1/F05-G05','v1/F05-G10','v1/F10-G05','v1/F10-G10','restarts-v1/F10-G05']],
    ['#view=map','ring',[]],['#view=ring&scenario=stability','ring',[]],['#view=nature',null,[]],['#view=about',null,[]],
    ['#view=ear&scenario=custom&earA=v1/narrow&earB=v1/broad-refined&g=.4','ear',['v1/narrow','v1/broad-refined']],
  ]){
    await fresh(hash);const r=await resourceSnapshot();
    const data=r.entries.filter(e=>e.path.startsWith('/experiments/')&&!e.path.endsWith('.mjs'));
    for(const e of data)assert.ok(e.path.startsWith(`/experiments/${family}/`)||(family==='ring'&&hash!== '#view=map'&&e.path.startsWith('/experiments/stability/')),`Unrelated scene data: ${e.path}`);
    assert.deepEqual(data.filter(e=>e.path.endsWith('trajectory.json')).map(e=>e.path.replace(`/experiments/${family}/data/`,'').replace('/trajectory.json','')).sort(),trajectories.sort());
    if(!family)assert.equal(data.length,0);
    const s=await snap();
    if(family==='ring'&&s.state.view==='ring')assert.equal(s.frames[0].g,.18);
    if(family==='edge')assert.deepEqual(s.frames.map(f=>f.id),['area-p3-b10','area-p16-b10']);
    if(family==='ear'&&s.state.scenario==='area')assert.match(await evaluate(`document.querySelector('#ear-a option[value="continuations-v1/narrow-seed19"]').textContent`),/重启/,'Unloaded restart option retains its archive identity');
    if(s.state.view==='map')assert.equal(s.mapUploads.length,63);
    assert.equal(await evaluate('document.documentElement.scrollWidth'),1366);
    report.resources.push(r);
  }
  report.checks.push('1366×850 cold entry: exact scene frames, operable layout, no unrelated family data or bulk trajectories (nine routes)');

  if(resourcesOnly)return;

  const actualScene=async()=>{const s=await snap();assert.deepEqual(s.uploads.map(u=>[u.id,u.frame]),s.frames.filter(Boolean).map(f=>[f.id,f.fi]));await sourceCheck(s);};

  // Hold actual local responses. No timing guess is used to decide whether a load is pending.
  let held=[];
  const hold=predicate=>{
    held=[];setRequestHook(p=>{if(p.responseStatusCode&&predicate(new URL(p.request.url).pathname)){held.push(p);return true;}return false;});
  };
  const release=async()=>{setRequestHook(null);const pending=held;held=[];await Promise.all(pending.map(p=>send('Fetch.continueRequest',{requestId:p.requestId})));await delay(100);};
  const hash=async value=>{await evaluate(`location.hash=${JSON.stringify(value)}`);};
  const waitHeld=async()=>{for(let i=0;i<120;i++){if(held.length)return;await delay(25);}throw Error('Expected response was not held');};
  const ready=async view=>{await waitFor(readyView(view));await settled();};
  await fresh('#view=nature');
  hold(path=>path==='/experiments/edge/data/v1/geometry.bin');
  await hash('view=edge&scenario=mixed&g=.06');await waitHeld();
  assert.equal((await snap()).navigation.status,'loading');
  assert.equal(await evaluate("document.querySelector('#experiment').hidden"),true);
  await hash('view=ear&scenario=area&g=.4');await ready('ear');
  await evaluate('history.back()');await waitFor("window.folds.snapshot().state.view==='edge'&&window.folds.snapshot().navigation.status==='loading'");
  await evaluate('history.back()');await ready('nature');
  const before=await evaluate('location.hash');await release();
  await ready('nature');assert.equal(await evaluate('location.hash'),before);assert.deepEqual((await snap()).frames,[]);
  await evaluate('history.forward()');await ready('edge');
  assert.deepEqual((await snap()).frames.map(f=>f.id),['area-p3-b10','area-p16-b10']);
  await actualScene();
  report.checks.push('held edge response: rapid edge → ear → Back → Back, late response cannot replace nature, Forward restores actual edge frames');

  await fresh('#view=nature');
  hold(path=>path==='/experiments/ear/data/v1/narrow/trajectory.json');
  await hash('view=ear&scenario=area&g=.4');await waitHeld();
  await hash('view=ear&scenario=mirror&g=.4');await ready('ear');
  assert.deepEqual((await snap()).frames.map(f=>f.id),['continuations-v1/narrow-wide-base','intervention-continuations-v1/narrow-wide-base-mirror']);
  await actualScene();const mirrorHash=await evaluate('location.hash');await release();await settled();
  assert.equal(await evaluate('location.hash'),mirrorHash);assert.equal((await snap()).state.scenario,'mirror');
  await hash('view=ear&scenario=area&g=.4');await ready('ear');
  assert.deepEqual((await snap()).frames.map(f=>f.id),['v1/narrow','v1/broad']);
  await actualScene();
  report.checks.push('held trajectory: later same-family mirror wins, old completion cannot restore area, cached area can be restored');

  await fresh('#view=nature');
  let failures=0;
  setRequestHook(p=>{if(p.responseStatusCode&&new URL(p.request.url).pathname==='/experiments/edge/data/v1/geometry.bin'){
    failures++;send('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:503,body:btoa('temporary local read failure')});return true;
  }return false;});
  await hash('view=edge');await waitFor("window.folds.snapshot().navigation.status==='error'");
  assert.equal(failures,1);assert.equal(await evaluate("document.querySelector('#experiment').hidden"),true);
  setRequestHook(null);await evaluate("document.querySelector('#error button').click()");await ready('edge');
  assert.equal((await snap()).frames[1].id,'area-p16-b10');
  await actualScene();
  report.checks.push('HTTP 503 shows recoverable scene error; retry evicts failed promise and restores actual frames');

  await fresh('#view=nature');
  hold(path=>path==='/experiments/attachment/comparison.json');
  await hash('view=attachment');await waitHeld();
  await hash('view=ring&scenario=seeds&g=.15');await ready('ring');
  setRequestHook(null);await Promise.all(held.map(p=>send('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:503,body:btoa('obsolete failure')})));held=[];await delay(150);
  await ready('ring');assert.equal((await snap()).state.g,.15);assert.equal(await evaluate("document.querySelector('#error').hidden"),true);
  await hash('view=attachment&g=.399');await ready('attachment');
  assert.equal((await snap()).state.g,.4);assert.equal((await snap()).attachmentFrames[2].id,'restarts-v1/F10-G05');
  await actualScene();
  report.checks.push('obsolete failed response cannot hide a newer scene; later attachment retry snaps to actual .4 and same-load restart');

  await go('#view=ring&scenario=seeds&g=.18&point=.25&az=.8&el=.7&zoom=1.1');
  const restored=await snap(),origin=await evaluate('performance.timeOrigin');await send('Page.reload',{ignoreCache:true});
  await waitFor(`performance.timeOrigin!==${origin}&&Boolean(window.folds)`);await settled();
  const after=await snap();assert.deepEqual(after.state,restored.state);assert.deepEqual(after.frames,restored.frames);
  report.checks.push('document reload restores canonical URL, exact actual frame, source coordinates, camera and material point');
  await checkIntentControls({url,send,evaluate,waitFor,settled,viewport,sourceCheck,report,setRequestHook});
  await checkFrameControls({url,send,evaluate,waitFor,settled,viewport,sourceCheck,report,setRequestHook});
  await checkPlayback({url,send,evaluate,waitFor,settled,sourceCheck,report,setRequestHook});
}

// Freeze only the saved-frame playback clock; local HTTP and rendering stay real.
export async function checkPlayback({url,send,evaluate,waitFor,settled,sourceCheck,report,setRequestHook}){
  const script=await send('Page.addScriptToEvaluateOnNewDocument',{source:`(()=>{const schedule=window.setTimeout.bind(window),cancel=window.clearTimeout.bind(window),jobs=new Map();let serial=0;window.setTimeout=(fn,ms,...args)=>{if(ms!==850)return schedule(fn,ms,...args);const id=--serial;jobs.set(id,()=>fn(...args));return id;};window.clearTimeout=id=>id<0?jobs.delete(id):cancel(id);window.playbackClock={pending:()=>jobs.size,next:()=>{const job=jobs.entries().next().value;if(!job)throw Error('No playback wakeup');jobs.delete(job[0]);job[1]();}};})();`});
  const origin=await evaluate('performance.timeOrigin');
  await send('Page.navigate',{url:url+'?playback-clock#view=ring&g=.15'});
  await waitFor(`performance.timeOrigin!==${origin}&&Boolean(window.folds)`);await settled();
  let held=[];
  setRequestHook(p=>{if(p.responseStatusCode&&/\/stability\/data\/v1\/map-b50u-s(?:7|19)\.json$/.test(new URL(p.request.url).pathname)){held.push(p);return true;}return false;});
  await evaluate("document.querySelector('#play').click()");await settled();
  for(let i=0;i<5;i++){await evaluate('playbackClock.next()');await settled();}
  assert.equal(await evaluate('window.folds.snapshot().state.g'),.15);
  await evaluate('playbackClock.next()');
  for(let i=0;i<120&&!held.length;i++)await new Promise(r=>setTimeout(r,25));assert.ok(held.length);
  assert.equal(await evaluate('window.folds.snapshot().navigation.status'),'loading');
  await evaluate("location.hash='view=edge'");await waitFor("window.folds.snapshot().navigation.status==='ready'&&window.folds.snapshot().state.view==='edge'");await settled();
  await evaluate("document.querySelector('#play').click()");await settled();
  const before=await evaluate('playbackClock.pending()');assert.equal(before,1);
  setRequestHook(null);await Promise.all(held.map(p=>send('Fetch.continueRequest',{requestId:p.requestId})));await new Promise(r=>setTimeout(r,100));
  const after=await evaluate('playbackClock.pending()');
  report.playbackRace={before,after};
  assert.equal(after,1,'Obsolete playback completion must not schedule another wakeup in the new scene');
  await evaluate('playbackClock.next()');await settled();
  assert.equal(await evaluate('window.folds.snapshot().state.g===window.folds.snapshot().loads[1]'),true);
  await evaluate("document.querySelector('#play').click()");assert.equal(await evaluate('playbackClock.pending()'),0);
  if(sourceCheck)await sourceCheck(await evaluate('window.folds.snapshot()'));
  await send('Page.removeScriptToEvaluateOnNewDocument',{identifier:script.identifier});
  report.checks.push('held old playback completion cannot add a second new-scene wakeup; one tick advances one actual frame; pause clears wakeup');
}

export async function checkFrameControls({url,send,evaluate,waitFor,settled,viewport,sourceCheck,report,setRequestHook}){
  await viewport(390,844,true);report.frameControls=[];
  const measure=()=>evaluate(`(()=>{const e=document.querySelector('#load'),r=e.getBoundingClientRect(),s=window.folds.snapshot();return{scrollY,top:r.top,focus:document.activeElement===e,visible:r.top>=0&&r.bottom<=innerHeight,state:s.state.g,requested:s.navigation.requested?.g,frames:s.frames.map(f=>f&&[f.id,f.fi,f.g]),hidden:document.querySelector('#experiment').hidden}})()`);
  const fresh=async mode=>{const old=await evaluate('performance.timeOrigin');await send('Page.navigate',{url:url+'?frame-controls='+mode+'#view=ring&g=.15'});await waitFor(`performance.timeOrigin!==${old}&&Boolean(window.folds)`);await settled();await evaluate(`document.querySelector('#load').scrollIntoView({block:'center'});document.querySelector('#load').focus({preventScroll:true})`);};
  const arrow=async()=>{await send('Input.dispatchKeyEvent',{type:'rawKeyDown',key:'ArrowRight',code:'ArrowRight',windowsVirtualKeyCode:39});await send('Input.dispatchKeyEvent',{type:'keyUp',key:'ArrowRight',code:'ArrowRight',windowsVirtualKeyCode:39});};
  const stable=(before,after,focus)=>{assert.ok(after.visible&&!after.hidden);assert.ok(Math.abs(after.scrollY-before.scrollY)<2,JSON.stringify({before,after}));assert.ok(Math.abs(after.top-before.top)<2);if(focus)assert.ok(after.focus);};
  const identity=async()=>{const s=await evaluate('window.folds.snapshot()');assert.equal(s.state.g,.24);assert.deepEqual(s.frames.map(f=>f&&[f.id,f.fi,f.g]),[['map-b50u-s7',7,.24],['map-b50u-s19',7,.24]]);await sourceCheck(s);};
  for(const mode of ['keyboard','keyboard-pending','touch-pending']){
    await fresh(mode);const before=await measure();let held=[];
    if(mode!=='keyboard')setRequestHook(p=>{if(p.responseStatusCode&&/\/stability\/data\/v1\/map-b50u-s(?:7|19)\.json$/.test(new URL(p.request.url).pathname)){held.push(p);return true;}return false;});
    let touch;
    if(mode==='touch-pending'){
      touch=await evaluate(`(()=>{const r=document.querySelector('#load').getBoundingClientRect();return{x:r.left+8,w:r.width-16,y:r.top+r.height/2}})()`);
      await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:touch.x+touch.w*5/8,y:touch.y}]});
      await send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:touch.x+touch.w*6/8,y:touch.y}]});
    }else await arrow();
    if(mode==='keyboard'){await settled();stable(before,await measure(),true);assert.equal((await measure()).state,.18);await arrow();}
    else{
      for(let i=0;i<120&&!held.length;i++)await new Promise(r=>setTimeout(r,25));assert.ok(held.length);
      await evaluate("document.querySelector('#boundary').click()");
      assert.equal(await evaluate("new URLSearchParams(location.hash.slice(1)).get('g')"),'0.18');
      assert.equal(await evaluate('window.folds.snapshot().navigation.requested.boundary'),true);
      const pending=await measure();stable(before,pending,mode==='keyboard-pending');assert.equal(pending.state,.15);assert.equal(pending.requested,.18);
      if(touch){await send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:touch.x+touch.w*7/8,y:touch.y}]});await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});}else await arrow();
    }
    await settled();await identity();if(mode!=='keyboard')assert.equal(await evaluate('window.folds.snapshot().state.boundary'),true);stable(before,await measure(),mode!=='touch-pending');
    setRequestHook(null);await Promise.all(held.map(p=>send('Fetch.continueRequest',{requestId:p.requestId})));await new Promise(r=>setTimeout(r,100));await identity();
    report.frameControls.push({mode,before,after:await measure()});
  }
  report.checks.push('cold .15 across .18: native repeated ArrowRight and continuous touch retain viewport/focus/capture, skip held obsolete request to exact .24 source frames');
}

// Combine independent controls while real archive responses are pending.
export async function checkIntentControls({url,send,evaluate,waitFor,settled,viewport,sourceCheck,report,setRequestHook}){
  await viewport(1366,850);await send('Network.setCacheDisabled',{cacheDisabled:true});
  report.intentControls=[];
  const snap=()=>evaluate('window.folds.snapshot()');
  const fresh=async hash=>{const origin=await evaluate('performance.timeOrigin');await send('Page.navigate',{url:url+'?intent-controls='+Math.random()+hash});await waitFor(`performance.timeOrigin!==${origin}&&Boolean(window.folds)`);await settled();};
  const select=(id,value,type='change')=>evaluate(`(()=>{const e=document.getElementById(${JSON.stringify(id)});e.value=${JSON.stringify(String(value))};e.dispatchEvent(new Event(${JSON.stringify(type)},{bubbles:true}));})()`);
  const click=selector=>evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);
  let held=[];
  const hold=pattern=>{held=[];setRequestHook(p=>{if(p.responseStatusCode&&pattern.test(new URL(p.request.url).pathname)){held.push(p);return true;}return false;});};
  const waitHeld=async count=>{for(let i=0;i<200&&held.length<count;i++)await new Promise(r=>setTimeout(r,25));assert.equal(held.length,count);};
  const pending=async expected=>{
    const s=await snap(),hash=await evaluate('location.hash');
    assert.equal(s.navigation.status,'loading');assert.equal(s.navigation.retained,true);
    for(const [k,v]of Object.entries(expected)){assert.equal(s.navigation.requested[k],v,`Latest requested ${k}`);assert.equal(new URLSearchParams(hash.slice(1)).get(k),String(v));}
    if(s.target?.view==='attachment'){
      const t=s.target;
      assert.equal(await evaluate("document.querySelector('#attachment-cells [aria-pressed=true]').dataset.case"),`F${t.fixedRange}-G${t.growthRegion}`,'Pending four-cell selection follows target');
      for(const [id,key]of [['control','control'],['fixed-range','fixedRange'],['growth-region','growthRegion'],['source','source'],['diagonal','diagonal']])assert.equal(await evaluate(`document.getElementById('${id}').value`),t[key]);
    }
    assert.deepEqual(s.uploads.map(u=>[u.id,u.frame]),s.frames.filter(Boolean).map(f=>[f.id,f.fi]));await sourceCheck(s);
    return {requested:s.navigation.requested,displayed:s.state,frames:s.frames.map(f=>f&&[f.id,f.fi,f.g]),hash};
  };
  const actual=async(expected,ids)=>{
    await settled();const s=await snap();
    const hash=new URLSearchParams((await evaluate('location.hash')).slice(1));
    for(const [k,v]of Object.entries(expected)){assert.equal(s.state[k],v);assert.equal(hash.get(k),typeof v==='boolean'?(v?'1':'0'):String(v));}
    assert.deepEqual(s.frames.map(f=>f?.id),ids);
    assert.deepEqual(s.uploads.map(u=>[u.id,u.frame]),s.frames.filter(Boolean).map(f=>[f.id,f.fi]));
    assert.deepEqual(s.attachmentUploads?.map(u=>[u.id,u.frame])||[],s.state.view==='attachment'?s.attachmentFrames.filter(Boolean).map(f=>[f.id,f.fi]):[]);
    await sourceCheck(s);
    assert.ok(s.frames.filter(Boolean).every(f=>f.g===s.state.g));
    if(s.state.view==='attachment')assert.equal(await evaluate("document.querySelector('#attachment-cells [aria-pressed=true]').dataset.case"),`F${s.state.fixedRange}-G${s.state.growthRegion}`);
    if(s.state.view==='attachment')for(const [id,key]of [['control','control'],['fixed-range','fixedRange'],['growth-region','growthRegion'],['source','source'],['diagonal','diagonal']])assert.equal(await evaluate(`document.getElementById('${id}').value`),s.state[key]);
    assert.equal(Number(await evaluate("document.querySelector('#load').value")),s.loads.indexOf(s.state.g));
    return {state:s.state,frames:s.frames.map(f=>f&&[f.id,f.fi,f.g]),uploads:s.uploads.map(u=>[u.id,u.frame])};
  };
  const release=async()=>{setRequestHook(null);await Promise.all(held.map(p=>send('Fetch.continueRequest',{requestId:p.requestId})));};
  for(const mode of ['selectors','cells','load-step','playback']){
    await fresh(mode==='load-step'?'#view=attachment&g=.2':'#view=attachment');hold(/\/attachment\/data\/controls-v1\/F\d+-G\d+-seed43\/trajectory\.json$/);
    await select('control','seed43');await waitHeld(4);
    await select('fixed-range','10');const first=await pending({control:'seed43',fixedRange:'10'});
    const expected={control:'seed43',fixedRange:'10',growthRegion:'10',source:'selected',g:.4};
    if(mode==='selectors'){await select('growth-region','05');await select('source','original');Object.assign(expected,{growthRegion:'05',source:'original'});}
    if(mode==='cells')await click('#attachment-cells button[data-case="F10-G10"]');
    if(mode==='load-step'){await select('load',3,'input');await click('#prev');await click('#next');expected.g=.2;}
    if(mode==='playback'){await click('#play');await click('#play');expected.g=0;}
    const before=await pending(expected);await release();
    const result=await actual(expected,['controls-v1/F05-G05-seed43',`controls-v1/F10-G${expected.growthRegion}-seed43`]);
    report.intentControls.push({mode,held:held.length,first,before,after:result});
  }
  report.checks.push('held four seed43 responses: independent attachment selectors, four-cell selection, load/prev/next and playback preserve latest intent, URL, controls, uploads and source coordinates');

  await fresh('#view=ear&scenario=custom&earA=v1/narrow&earB=v1/broad');hold(/\/ear\/data\/v1\/broad-refined\/trajectory\.json$/);
  await select('ear-a','v1/broad-refined');await waitHeld(1);await select('ear-b','v1/broad-seed19');await select('load',3,'input');
  const earExpected={earA:'v1/broad-refined',earB:'v1/broad-seed19',scenario:'custom',g:.2};
  const earBefore=await pending(earExpected);await release();const earAfter=await actual(earExpected,['v1/broad-refined','v1/broad-seed19']);
  assert.equal(await evaluate("document.querySelector('#ear-a').value"),earExpected.earA);assert.equal(await evaluate("document.querySelector('#ear-b').value"),earExpected.earB);
  report.intentControls.push({mode:'ear-pair-load',before:earBefore,after:earAfter});

  await fresh('#view=ear&scenario=area');hold(/\/ear\/data\/continuations-v1\/narrow-wide-base\/trajectory\.json$/);
  await select('scenario','attachment');await waitHeld(1);await select('scenario','custom');
  const custom={scenario:'custom',earA:'v1/narrow',earB:'continuations-v1/narrow-wide-base'};
  const customBefore=await pending(custom);await release();report.intentControls.push({mode:'ear-scenario-custom',before:customBefore,after:await actual(custom,['v1/narrow','continuations-v1/narrow-wide-base'])});
  report.checks.push('held ear trajectories: two history selectors plus load compose; custom scenario derives pair from the pending scenario, with exact source/upload identity');

  await fresh('#view=ring&g=.15');hold(/\/stability\/data\/v1\/(?:map-b\d+u-s\d+|sensitivity-halfstep)\.json$/);
  await click('#next');await waitHeld(2);await click('#again');await pending({seed:41,g:.18});await select('beta',.0002);await pending({seed:41,beta:.0002,g:.18});await select('seed',19);await select('scenario','step');
  const ringExpected={seed:19,beta:.0002,scenario:'step',g:.18};const ringBefore=await pending(ringExpected);
  // Later dependencies can pause after the initial pair has been intercepted.
  await release();report.intentControls.push({mode:'ring-combined',before:ringBefore,after:await actual(ringExpected,['map-b200u-s7','sensitivity-halfstep'])});
  report.checks.push('held ring diagnostics: load, repeat seed, beta, seed and scenario compose without reverting pending conditions');

  await fresh('#view=ring&g=.15');let failed=0;
  setRequestHook(p=>{if(p.responseStatusCode&&/\/stability\/data\/v1\/map-b50u-s(?:7|19)\.json$/.test(new URL(p.request.url).pathname)){failed++;send('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:503,body:btoa('intent retry probe')});return true;}return false;});
  await click('#next');await waitFor("window.folds.snapshot().navigation.status==='error'");
  await click('#boundary');await click('#input');await click('#growth');await click('#zoom-in');await select('point',20,'input');
  const error=await snap(),errorHash=await evaluate('location.hash');assert.ok(failed>0);
  const edited={boundary:true,input:true,growth:true,zoom:error.state.zoom,point:error.state.point,g:.18};
  for(const [k,v]of Object.entries(edited)){assert.equal(error.navigation.requested?.[k],v);assert.equal(new URLSearchParams(errorHash.slice(1)).get(k),typeof v==='boolean'?(v?'1':'0'):String(v));}
  setRequestHook(null);await click('#error button');const retried=await actual(edited,['map-b50u-s7','map-b50u-s19']);
  for(const key of ['boundary','input','growth'])assert.equal(await evaluate(`document.getElementById('${key}').checked`),true);
  report.intentControls.push({mode:'error-edit-retry',failed,errorHash,requested:error.navigation.requested,after:retried});
  report.checks.push('HTTP 503 retains failed target; layer, zoom and material edits survive retry with canonical URL and exact .18 archived frames');
}
