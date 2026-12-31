/** Real input spanning response commits: never replace a complete click by pointerdown. */
import assert from 'node:assert/strict';
import {checkScrollBoundaries} from './check-boundaries.mjs';

export async function checkLifecycle({url,send,evaluate,waitFor,settled,viewport,sourceCheck,report,setRequestHook,screenshot}){
  await checkLocalIdentity({url,send,evaluate,waitFor,settled,viewport,report,setRequestHook});
  await checkScrollBoundaries({url,send,evaluate,waitFor,settled,viewport,report,setRequestHook});
  await checkTouchAnchors({url,send,evaluate,waitFor,settled,viewport,report,setRequestHook});
  await checkReviewContinuity({url,send,evaluate,waitFor,settled,viewport,report,setRequestHook});
  await send('Network.setCacheDisabled',{cacheDisabled:true});
  report.lifecycle=[];
  const snap=()=>evaluate('window.folds.snapshot()');
  const fresh=async hash=>{
    setRequestHook(null);const origin=await evaluate('performance.timeOrigin');
    await send('Page.navigate',{url:url+'?lifecycle='+Math.random()+hash});
    await waitFor(`performance.timeOrigin!==${origin}&&Boolean(window.folds)`);await settled();
  };
  let held=[];
  const hold=(pattern,count)=>{
    held=[];setRequestHook(p=>{if(p.responseStatusCode&&pattern.test(new URL(p.request.url).pathname)){held.push(p);return true;}return false;});
    return async()=>{for(let i=0;i<300&&held.length<count;i++)await new Promise(r=>setTimeout(r,25));assert.equal(held.length,count,'Hold all expected real responses');};
  };
  const release=async()=>{setRequestHook(null);const count=held.length;await Promise.all(held.splice(0).map(p=>send('Fetch.continueRequest',{requestId:p.requestId})));await settled();return count;};
  const key=async(name,down=true)=>send('Input.dispatchKeyEvent',{type:down?'rawKeyDown':'keyUp',key:name,code:name===' '?'Space':name,windowsVirtualKeyCode:({' ':32,Enter:13,ArrowRight:39,ArrowDown:40,Escape:27})[name]});
  const point=selector=>evaluate(`(()=>{const e=window.lifecycleNode=document.querySelector(${JSON.stringify(selector)});e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return{x:r.left+r.width/2,y:r.top+r.height/2};})()`);
  const inspect=p=>evaluate(`(()=>{const e=window.lifecycleNode,r=e.getBoundingClientRect();return{connected:e.isConnected,focus:document.activeElement===e,hit:e.contains(document.elementFromPoint(${p.x},${p.y})),top:r.top,left:r.left};})()`);
  const stable=(a,b,focus=false)=>{assert.equal(b.connected,true,'In-flight control stays connected');assert.equal(b.hit,true,'Original coordinate still hits original control');assert.ok(Math.abs(a.top-b.top)<2&&Math.abs(a.left-b.left)<2,JSON.stringify({a,b}));if(focus)assert.equal(b.focus,true,'In-flight focus survives response');};
  const mouse=(type,p)=>send('Input.dispatchMouseEvent',{type,...p,button:'left',clickCount:1});
  const touch=(type,p)=>send('Input.dispatchTouchEvent',{type,touchPoints:type==='touchEnd'?[]:[{...p,id:1}]});
  const actual=async()=>{await settled();const s=await snap();assert.deepEqual(s.target,s.display);assert.deepEqual(s.uploads.map(u=>[u.id,u.frame]),s.frames.filter(Boolean).map(f=>[f.id,f.fi]));await sourceCheck(s);return{target:s.target,frames:s.frames.map(f=>f&&[f.id,f.fi,f.g]),uploads:s.uploads.map(u=>[u.id,u.frame]),hash:await evaluate('location.hash')};};

  // Owner's exact same-page four-response counterexample, plus native Space and touch.
  for(const input of ['mouse','keyboard','touch']){
    await viewport(input==='touch'?390:1366,input==='touch'?844:850,input==='touch');
    let reference;
    for(const mode of ['hot','delayed']){
      await fresh('#view=attachment&g=.1');
      const waiting=mode==='delayed'?hold(/\/attachment\/data\/controls-v1\/[^/]+-mirror\/trajectory.json$/,4):null;
      await evaluate("location.hash='view=attachment&control=mirror&g=.1'");
      await waitFor("window.folds.snapshot().target.control==='mirror'");
      if(waiting)await waiting();else await settled();
      const p=await point('button[data-case="F10-G10"]');
      if(input==='keyboard')await evaluate('lifecycleNode.focus({preventScroll:true})');
      if(input==='mouse')await mouse('mousePressed',p);else if(input==='touch')await touch('touchStart',p);else await key(' ');
      const before=await inspect(p);assert.equal(before.connected,true);assert.equal(before.hit,true);if(input!=='touch')assert.equal(before.focus,true);
      const count=waiting?await release():0,after=await inspect(p);stable(before,after,input!=='touch');
      // No application activation is allowed before the actual release.
      assert.equal((await snap()).target.fixedRange,'05');
      if(input==='mouse')await mouse('mouseReleased',p);else if(input==='touch')await touch('touchEnd',p);else await key(' ',false);
      const result=await actual();assert.equal(result.target.fixedRange,'10');assert.equal(new URLSearchParams(result.hash.slice(1)).get('fixedRange'),'10');
      assert.equal(result.frames[1][0],'controls-v1/F10-G10-mirror');assert.equal(result.uploads[1][0],'controls-v1/F10-G10-mirror');
      if(reference)assert.deepEqual(result,reference,'Full input produces hot-cache target, source frame and GPU upload');else reference=result;
      report.lifecycle.push({case:'attachment-press-response-release',input,mode,held:count,before,after,...result});
      if(screenshot&&mode==='delayed')await screenshot('lifecycle-'+input+'.png',false);
    }
  }
  report.checks.push('lifecycle: F10-G10 full mouse/Space/touch activation spans four mirror responses; identity, focus, hit, target, URL, original coordinates and GPU equal hot cache');

  // Every visible native selector keeps its option objects during presentation and
  // async completion. Arrow keys operate on the real focused select, not a synthetic change.
  for(const scene of [
    {hash:'#view=ring&g=.15',dest:'view=ring&g=.18',pattern:/\/stability\/data\/v1\/map-b50u-s(?:7|19)\.json$/,count:2,selector:'#seed',ids:['scenario','beta','seed','stability-id']},
    {hash:'#view=ear&scenario=custom&g=.1',dest:'view=ear&scenario=custom&earA=v1/narrow&earB=intervention-v1/narrow-wide-base-seed43&g=.1',pattern:/\/ear\/data\/intervention-v1\/narrow-wide-base-seed43\/trajectory.json$/,count:1,selector:'#ear-b',ids:['scenario','ear-a','ear-b']}
  ]){
    await viewport(1366,850);await fresh(scene.hash);const waiting=hold(scene.pattern,scene.count);
    await evaluate(`location.hash=${JSON.stringify(scene.dest)}`);await waiting();
    const p=await point(scene.selector);
    await evaluate(`lifecycleNode.focus({preventScroll:true});window.optionNodes=${JSON.stringify(scene.ids)}.flatMap(id=>Array.from(document.getElementById(id).options));`);
    const before=await inspect(p);
    await evaluate("document.querySelector('#boundary').click()"); // must not rewrite open selector contents
    const count=await release();stable(before,await inspect(p),true);
    assert.equal(await evaluate('optionNodes.every(o=>o.isConnected)'),true,'Metadata-valid options outlive response and presentation sync');
    const prior=await evaluate('lifecycleNode.value');await key('ArrowDown');await key('ArrowDown',false);await settled();
    assert.notEqual(await evaluate('lifecycleNode.value'),prior,'Native select keyboard remains operational');await actual();
    report.lifecycle.push({case:'native-select-options',scene:scene.hash,held:count,before,after:await inspect(p)});
  }
  report.checks.push('lifecycle: native ring/ear selector option identities and focus survive layer sync and diagnostics/trajectory commit; real ArrowDown still changes target');

  // Buttons, range thumb capture, canvas capture, chart tracing and details use
  // the same temporal split: an unfinished operation brackets the response commit.
  // As in the existing playback checks, hold only the 850ms intent clock. A slow
  // GPU/CDP snapshot must not turn the assertion into a race against a real tick.
  const clock=await send('Page.addScriptToEvaluateOnNewDocument',{source:`(()=>{const later=setTimeout.bind(window),cancel=clearTimeout.bind(window),jobs=new Map();let id=0;window.setTimeout=(fn,ms,...args)=>{if(ms!==850)return later(fn,ms,...args);jobs.set(--id,()=>fn(...args));return id;};window.clearTimeout=k=>k<0?jobs.delete(k):cancel(k);window.lifecycleClock={size:()=>jobs.size};})();`});
  for(const control of ['next','prev','play','again','reset','zoom-in','boundary','load','point','surface','rim-chart','summary','link']){
    await viewport(1366,850);await fresh('#view=ring&g=.15&az=.8');
    if(control==='summary'||control==='link')await evaluate("document.querySelector('#evidence').open=true");
    const waiting=hold(/\/stability\/data\/v1\/map-b50u-s(?:7|19)\.json$/,2);
    await evaluate("location.hash='view=ring&g=.18&az=.8'");await waiting();
    const selector=control==='summary'?'#evidence-body details summary':control==='link'?'#evidence-body article[data-evidence-key] .source-links a':'#'+control;
    const p=await point(selector);
    if(control==='link')await evaluate("lifecycleNode.addEventListener('click',e=>{e.preventDefault();window.clickedArchive=e.currentTarget.getAttribute('href')},{once:true})");
    if(['load','point'].includes(control)){
      // Press the real native thumb, rather than jumping to an arbitrary track position.
      Object.assign(p,await evaluate(`(()=>{const e=lifecycleNode,r=e.getBoundingClientRect(),f=(+e.value-e.min)/(e.max-e.min);return{x:r.left+8+f*(r.width-16),y:r.top+r.height/2};})()`));
    }
    await mouse('mousePressed',p);const before=await inspect(p),pending=(await snap()).target;
    const count=await release(),after=await inspect(p);stable(before,after,!['rim-chart'].includes(control));
    if(['load','point','surface','rim-chart'].includes(control))await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:p.x+(control==='load'?-140:22),y:p.y+3,button:'left',buttons:1});
    await mouse('mouseReleased',{...p,x:p.x+(['load','point','surface','rim-chart'].includes(control)?(control==='load'?-140:22):0),y:p.y+(['load','point','surface','rim-chart'].includes(control)?3:0)});
    const result=await actual();
    if(control==='next')assert.equal(result.target.g,.24);
    if(control==='prev')assert.equal(result.target.g,.15);
    if(control==='play'){assert.equal(result.target.g,0);assert.equal((await snap()).playing,true);assert.equal(await evaluate('lifecycleClock.size()'),1);await evaluate("document.querySelector('#play').click()");assert.equal(await evaluate('lifecycleClock.size()'),0);}
    if(control==='again')assert.equal(result.target.seed,41);
    if(control==='reset')assert.equal(result.target.az,-.45);
    if(control==='link')assert.equal(await evaluate('window.clickedArchive'),await evaluate('lifecycleNode.getAttribute("href")'));
    if(control==='zoom-in')assert.ok(result.target.zoom>pending.zoom);
    if(control==='boundary')assert.equal(result.target.boundary,true);
    if(control==='load')assert.notEqual(result.target.g,pending.g,JSON.stringify({p,before,after,range:await evaluate('({value:lifecycleNode.value,min:lifecycleNode.min,max:lifecycleNode.max,rect:lifecycleNode.getBoundingClientRect().toJSON()})')}));
    if(control==='point'||control==='rim-chart')assert.notEqual(result.target.point,pending.point);
    if(control==='surface')assert.notEqual(result.target.az,pending.az);
    if(control==='summary')assert.equal(await evaluate('lifecycleNode.parentElement.open'),true,'Full click opens the original nested details');
    report.lifecycle.push({case:'other-inflight-control',control,held:count,before,after,...result});
  }
  await send('Page.removeScriptToEvaluateOnNewDocument',{identifier:clock.identifier});
  report.checks.push('lifecycle: next/prev/play/again/reset/zoom/layer full clicks, native load/point drags, captured camera, chart pointer, nested disclosure and archive click survive real diagnostic commit; playback establishes one clock');
  for(const display of ['retained','first-frame']){
    await viewport(1366,850);
    await fresh(display==='retained'?'#view=ring&g=.15':'#view=about');
    const waiting=hold(display==='retained'?/\/stability\/data\/v1\/map-b50u-s(?:7|19)\.json$/:/\/ear\/data\/v1\/(?:narrow|broad)\/trajectory.json$/,2);
    await evaluate(`location.hash=${JSON.stringify(display==='retained'?'view=ring&g=.18':'view=ear&g=.1')}`);await waiting();
    const p=await point('#next');await mouse('mousePressed',p);const before=await inspect(p);
    setRequestHook(null);await Promise.all(held.splice(0).map(p=>send('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:503,body:btoa('in-flight failure')})));
    await waitFor("window.folds.snapshot().navigation.status==='error'");const after=await inspect(p);stable(before,after,true);
    await mouse('mouseReleased',p);const result=await actual();assert.equal(result.target.g,display==='retained'?.24:.2);
    report.lifecycle.push({case:'press-error-release',display,before,after,...result});
  }
  report.checks.push('lifecycle: retained and first-frame 503 arrivals preserve pressed next button, focus and hit; release advances the target and recovers exact saved frames');
  setRequestHook(null);
}


export async function checkReviewContinuity({url,send,evaluate,waitFor,settled,viewport,report,setRequestHook}){
  report.reviewContinuity=[];
  const clock=await send('Page.addScriptToEvaluateOnNewDocument',{source:"const later=setTimeout.bind(window);window.setTimeout=(fn,ms,...a)=>ms===850?-1:later(fn,ms,...a);"});
  const fresh=async()=>{setRequestHook(null);const old=await evaluate('performance.timeOrigin');await send('Page.navigate',{url:url+'?review='+Math.random()+'#view=ear&scenario=custom&g=.1'});await waitFor(`performance.timeOrigin!==${old}&&Boolean(window.folds)`);await settled();};
  let held=[];
  const start=async(side)=>{held=[];setRequestHook(p=>{if(p.responseStatusCode&&p.request.url.endsWith('/intervention-v1/narrow-wide-base-seed43/trajectory.json')){held.push(p);return true;}return false;});await evaluate(`location.hash='view=ear&scenario=custom&g=.1&earA=${side==='left'?'intervention-v1/narrow-wide-base-seed43':'v1/narrow'}&earB=${side==='right'?'intervention-v1/narrow-wide-base-seed43':'v1/broad'}'`);for(let i=0;i<300&&!held.length;i++)await new Promise(r=>setTimeout(r,25));assert.equal(held.length,1);};
  const release=async(fail=false)=>{setRequestHook(null);await Promise.all(held.splice(0).map(p=>send(fail?'Fetch.fulfillRequest':'Fetch.continueRequest',{requestId:p.requestId,...(fail?{responseCode:503,body:btoa('review failure')}:{})})));if(fail)await waitFor("window.folds.snapshot().navigation.status==='error'");else await settled();};
  const key=type=>send('Input.dispatchKeyEvent',{type,key:' ',code:'Space',windowsVirtualKeyCode:32});
  for(const side of ['left','right'])for(const mode of ['hot','delayed']){
    await viewport(1366,850);await fresh();await evaluate("document.querySelector('#evidence').open=true");await start(side);if(mode==='hot')await release();
    const k=side==='left'?'1:ear:v1/broad':'0:ear:v1/narrow';
    await evaluate(`window.reviewNode=document.querySelector('[data-evidence-key="${k}"] summary');reviewNode.scrollIntoView({block:'center'});reviewNode.focus({preventScroll:true});`);
    await key('rawKeyDown');const before=await evaluate('({focus:document.activeElement===reviewNode,top:reviewNode.getBoundingClientRect().top})');
    if(mode==='delayed')await release();
    const after=await evaluate('({focus:document.activeElement===reviewNode,connected:reviewNode.isConnected,top:reviewNode.getBoundingClientRect().top})');
    report.reviewContinuity.push({case:'unchanged-sibling-space',side,mode,before,after});
    assert.equal(after.focus,true,'Unchanged sibling keeps keyboard focus');assert.equal(after.connected,true);assert.ok(Math.abs(before.top-after.top)<2);
    await key('keyUp');assert.equal(await evaluate('reviewNode.parentElement.open'),true);
  }
  report.checks.push('review-01: changing either sample preserves opposite summary focus and full Space activation across real response commit, matching hot state');
  for(const mode of ['held','503']){
    await viewport(390,844,true);await fresh();await start('left');
    await evaluate("scrollTo(0,document.querySelector('#play').getBoundingClientRect().top+scrollY-778);window.reviewClicks=[];document.addEventListener('click',e=>reviewClicks.push(e.target.closest('button')?.id),true)");
    const p={x:71,y:800};assert.equal(await evaluate('document.elementFromPoint(71,800).closest("button")?.id'),'play');
    await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[p]});if(mode==='503')await release(true);
    const hit=await evaluate('document.elementFromPoint(71,800).closest("button")?.id');
    await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await waitFor('reviewClicks.length>0');
    const result=await evaluate('({clicks:reviewClicks,playing:window.folds.snapshot().playing,hit:document.elementFromPoint(71,800).closest("button")?.id})');
    report.reviewContinuity.push({case:'touch-play-error',mode,hit,...result});
    assert.equal(hit,'play','Error action must not cover in-flight touch');assert.deepEqual(result.clicks,['play']);assert.equal(result.playing,true);
    if(mode==='held')await release();else await settled();
    await evaluate("document.querySelector('#play').click()");
    if(mode==='503'){
      // A new failure still exposes a real, reachable retry button in its own slot.
      await fresh();await start('left');await release(true);
      const retry=await evaluate("(()=>{const e=document.querySelector('#retry');e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return{x:r.left+r.width/2,y:r.top+r.height/2,hit:document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)===e}})()");assert.equal(retry.hit,true);
      await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:retry.x,y:retry.y}]});await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await settled();
    }
  }
  report.checks.push('review-01: 390 touchStart/play → held or 503 → touchEnd clicks only play, stays playing; separate retry remains touch reachable');
  await send('Page.removeScriptToEvaluateOnNewDocument',{identifier:clock.identifier});setRequestHook(null);
}

export async function checkTouchAnchors({url,send,evaluate,waitFor,settled,viewport,report,setRequestHook}){
  report.touchAnchors=[];
  const script=await send('Page.addScriptToEvaluateOnNewDocument',{source:"const later=setTimeout.bind(window);window.setTimeout=(fn,ms,...a)=>ms===850?-1:later(fn,ms,...a);"});
  const touch=(type,p)=>send('Input.dispatchTouchEvent',{type,touchPoints:type==='touchEnd'||type==='touchCancel'?[]:[p]});
  for(const action of ['play','label'])for(const mode of ['hot','delayed']){
    await viewport(390,844,true);let held=[];
    setRequestHook(p=>{if(mode==='delayed'&&p.responseStatusCode&&/\/ear\/data\/v1\/(?:narrow|broad)\/trajectory.json$/.test(new URL(p.request.url).pathname)){held.push(p);return true;}return false;});
    const old=await evaluate('performance.timeOrigin');await send('Page.navigate',{url:url+'?anchors='+Math.random()+'#view=ear&g=.1'+(action==='play'?'&growth=1&input=1':'')});
    await waitFor(`performance.timeOrigin!==${old}&&Boolean(window.folds)&&!document.querySelector('#experiment').hidden`);
    if(mode==='hot')await settled();else{for(let i=0;i<300&&held.length<2;i++)await new Promise(r=>setTimeout(r,25));assert.equal(held.length,2);}
    if(action==='play'){
      await evaluate("document.querySelector('#play').scrollIntoView({block:'center'})");
      const reset=await evaluate("(()=>{const r=document.querySelector('#reset').getBoundingClientRect();return{x:r.left+r.width/2,y:r.top+r.height/2}})()");
      await touch('touchStart',reset);await touch('touchEnd');await waitFor("document.activeElement.id==='reset'");
    }else await evaluate("const e=document.querySelector('#boundary').parentElement;scrollTo(0,e.getBoundingClientRect().top+scrollY-680)");
    const p=action==='play'?{x:54,y:422}:{x:238,y:702};
    await evaluate(`window.anchorNode=${action==='play'?"document.querySelector('#play')":"document.querySelector('#boundary').parentElement"};window.anchorClicks=[];document.addEventListener('click',e=>anchorClicks.push(e.target.id||e.target.tagName),true)`);
    const measure=()=>evaluate(`({top:anchorNode.getBoundingClientRect().top,hit:anchorNode.contains(document.elementFromPoint(${p.x},${p.y})),focus:document.activeElement.id})`);
    const before=await measure();assert.equal(before.hit,true);await touch('touchStart',p);
    setRequestHook(null);await Promise.all(held.map(p=>send('Fetch.continueRequest',{requestId:p.requestId})));await settled();
    const after=await measure();await touch('touchEnd');await waitFor('anchorClicks.length>0');
    const outcome=await evaluate('({clicks:anchorClicks,playing:window.folds.snapshot().playing,boundary:window.folds.snapshot().target.boundary})');
    report.touchAnchors.push({action,mode,before,after,...outcome});
    assert.equal(after.hit,true,'Pressed touch area keeps original hit');assert.ok(Math.abs(before.top-after.top)<2,JSON.stringify({before,after}));
    if(action==='play'){assert.deepEqual(outcome.clicks,['play']);assert.equal(outcome.playing,true);await evaluate("document.querySelector('#play').click()");}else{assert.ok(outcome.clicks.includes('boundary'));assert.equal(outcome.boundary,true);}
    // After pointer completion and cancellation, a new keyboard focus owns the anchor.
    await evaluate("document.querySelector('#point').scrollIntoView({block:'center'});document.querySelector('#point').focus({preventScroll:true})");
    const point=await evaluate("(()=>{const r=document.querySelector('#point').getBoundingClientRect();return{x:r.left+r.width/2,y:r.top+r.height/2,top:r.top}})()");
    await touch('touchStart',point);await touch('touchCancel');
    await evaluate("document.querySelector('#point').focus({preventScroll:true});location.hash=location.hash.replace('g=0.1','g=0.2')");await settled();
    assert.equal(await evaluate("document.activeElement.id"),'point');
    const value=await evaluate("document.querySelector('#point').value");
    await send('Input.dispatchKeyEvent',{type:'rawKeyDown',key:'ArrowRight',code:'ArrowRight',windowsVirtualKeyCode:39});await send('Input.dispatchKeyEvent',{type:'keyUp',key:'ArrowRight',code:'ArrowRight',windowsVirtualKeyCode:39});
    assert.notEqual(await evaluate("document.querySelector('#point').value"),value);
  }
  report.checks.push('review-02: cold first-frame reset→play and native label text full touches preserve original hit/top and activation across responses, matching hot state; up/cancel restores keyboard use');
  await send('Page.removeScriptToEvaluateOnNewDocument',{identifier:script.identifier});setRequestHook(null);
}

export async function checkLocalIdentity({url,send,evaluate,waitFor,settled,viewport,report,setRequestHook}){
  report.localIdentity=[];
  const selector='#local-evidence article[data-stability-id="map-b50u-s19"] .source-links a';
  const input=async(type,p,touch)=>send(touch?'Input.dispatchTouchEvent':'Input.dispatchMouseEvent',touch?{type,touchPoints:type==='touchStart'?[p]:[]}:{type,...p,button:'left',clickCount:1});
  const point=async index=>evaluate(`(()=>{const e=document.querySelectorAll(${JSON.stringify(selector)})[${index}];e.scrollIntoView({block:'center'});const r=e.getBoundingClientRect();return{x:r.left+r.width/2,y:r.top+r.height/2};})()`);
  for(const direction of ['shrink','expand'])for(const touch of [false,true])for(const mode of ['pending','commit']){
    setRequestHook(null);await viewport(touch?390:1366,touch?844:850,touch);
    const old=await evaluate('performance.timeOrigin');
    const hash=direction==='shrink'?'#view=ring&scenario=seeds&g=.18':'#view=ring&scenario=stability&stabilityID=map-b50u-s19&g=.18';
    await send('Page.navigate',{url:url+'?local-identity='+Math.random()+hash});await waitFor(`performance.timeOrigin!==${old}&&Boolean(window.folds)`);await settled();
    let held=[];setRequestHook(p=>{if(p.responseStatusCode&&p.request.url.endsWith(direction==='shrink'?'surfaces.bin':'map-b50u-s7.json')){held.push(p);return true;}return false;});
    const start=await point(direction==='shrink'?0:1);
    await input(touch?'touchStart':'mousePressed',start,touch);await input(touch?'touchEnd':'mouseReleased',start,touch);
    for(let i=0;i<300&&!held.length;i++)await new Promise(r=>setTimeout(r,25));assert.equal(held.length,1);
    const index=direction==='shrink'?1:0;
    const p=await point(index);
    await evaluate(`window.localNode=document.querySelectorAll(${JSON.stringify(selector)})[${index}];window.localAncestors=[];for(let n=localNode;n&&n.id!=='local-evidence';n=n.parentElement)localAncestors.push(n);localNode.focus({preventScroll:true});window.localClicks=[];window.addEventListener('click',e=>localClicks.push({tag:e.target.tagName,trusted:e.isTrusted,original:e.target===localNode}),true);window.localHref=localNode.getAttribute('href')`);
    const measure=()=>evaluate(`({connected:localNode.isConnected,focus:document.activeElement===localNode,ancestors:localAncestors.every(n=>n.isConnected),sameArticle:document.querySelector('#local-evidence article[data-stability-id="map-b50u-s19"]')===localAncestors.at(-1),hit:document.elementFromPoint(${p.x},${p.y})===localNode,top:localNode.getBoundingClientRect().top,href:localNode.getAttribute('href')})`);
    const release=async()=>{setRequestHook(null);await Promise.all(held.splice(0).map(p=>send('Fetch.continueRequest',{requestId:p.requestId})));await settled();};
    await input(touch?'touchStart':'mousePressed',p,touch);const before=await measure();assert.equal(before.hit,true);assert.equal(before.focus,true);
    if(mode==='commit')await release();const after=await measure();
    const pressStatus=await evaluate('window.folds.snapshot().navigation.status');
    await input(touch?'touchEnd':'mouseReleased',p,touch);
    await evaluate('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
    const clicks=await evaluate('localClicks');
    if(mode==='pending')await release();else await settled();
    const result=await evaluate('({hash:location.hash,target:window.folds.snapshot().target,caseIDs:Array.from(document.querySelectorAll("#local-evidence article[data-stability-id]"),n=>n.dataset.stabilityId)})');
    report.localIdentity.push({direction,input:touch?'touch':'mouse',mode,p,before,after,pressStatus,clicks,...result});
    assert.equal(after.connected,true,'Still-valid diagnostic link stays connected');assert.equal(after.ancestors,true);assert.equal(after.sameArticle,true);assert.equal(after.focus,true);assert.equal(after.hit,true);assert.equal(after.href,before.href);assert.ok(Math.abs(after.top-before.top)<2);assert.deepEqual(clicks,[{tag:'A',trusted:true,original:true}]);
    assert.equal(result.target.scenario,direction==='shrink'?'seeds':'stability');assert.equal(new URLSearchParams(result.hash.slice(1)).get('scenario'),result.target.scenario);assert.deepEqual(result.caseIDs,direction==='shrink'?['map-b50u-s7','map-b50u-s19']:['map-b50u-s19']);if(direction==='expand')assert.equal(result.target.stabilityID,'map-b50u-s19');if(mode==='commit')assert.equal(pressStatus,'ready');
  }
  report.checks.push('review-04: local s19 identity and all ancestors survive two→one→two cases; full mouse/touch pending/commit controls preserve focus, hit, trusted click and native navigation');
  setRequestHook(null);
}
