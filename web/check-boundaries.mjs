/** Native activation across a commit at either end of the scroll range. */
import assert from 'node:assert/strict';

export async function checkScrollBoundaries({url,send,evaluate,waitFor,settled,viewport,report,setRequestHook}){
  report.scrollBoundaries=[];
  const clock=await send('Page.addScriptToEvaluateOnNewDocument',{source:"const later=setTimeout.bind(window);window.setTimeout=(fn,ms,...a)=>ms===850?-1:later(fn,ms,...a);"});
  const fresh=async hash=>{setRequestHook(null);const old=await evaluate('performance.timeOrigin');await send('Page.navigate',{url:url+'?boundaries='+Math.random()+hash});await waitFor(`performance.timeOrigin!==${old}&&Boolean(window.folds)`);await settled();};
  let held=[];
  const hold=pattern=>{held=[];setRequestHook(p=>{if(p.responseStatusCode&&pattern.test(new URL(p.request.url).pathname)){held.push(p);return true;}return false;});};
  const heldCount=async count=>{for(let i=0;i<300&&held.length<count;i++)await new Promise(r=>setTimeout(r,25));assert.equal(held.length,count);};
  const release=async()=>{setRequestHook(null);await Promise.all(held.splice(0).map(p=>send('Fetch.continueRequest',{requestId:p.requestId})));await settled();};
  const key=async()=>{for(const type of ['rawKeyDown','keyUp'])await send('Input.dispatchKeyEvent',{type,key:'End',code:'End',windowsVirtualKeyCode:35});};
  const touch=(type,p)=>send('Input.dispatchTouchEvent',{type,touchPoints:type==='touchEnd'||type==='touchCancel'?[]:[{...p,id:1}]});
  const mouse=(type,p)=>send('Input.dispatchMouseEvent',{type,...p,button:'left',clickCount:1});
  const measure=p=>evaluate(`({top:boundaryNode.getBoundingClientRect().top,left:boundaryNode.getBoundingClientRect().left,connected:boundaryNode.isConnected,hit:boundaryNode.contains(document.elementFromPoint(${p.x},${p.y})),scrollY,maxScroll:document.documentElement.scrollHeight-innerHeight,padding:document.querySelector('#experiment').style.paddingTop,minHeight:document.body.style.minHeight})`);
  const watch=selector=>evaluate(`window.boundaryNode=document.querySelector(${JSON.stringify(selector)});window.boundaryClicks=[];if(!window.boundaryWatching){window.boundaryWatching=true;window.addEventListener('click',e=>boundaryClicks.push({id:e.target.id||e.target.tagName,trusted:e.isTrusted,original:boundaryNode.contains(e.target),top:boundaryNode.getBoundingClientRect().top,hit:boundaryNode.contains(document.elementFromPoint(e.clientX,e.clientY))}),true)}`);
  const clean=async()=>{await waitFor("!document.body.style.minHeight&&!document.querySelector('#experiment').style.paddingTop");return evaluate('({height:document.documentElement.scrollHeight,scrollY,padding:document.querySelector("#experiment").style.paddingTop,minHeight:document.body.style.minHeight})');};
  const checkPosition=(before,after)=>{assert.equal(after.connected,true);assert.equal(after.hit,true,'Original touch coordinate still hits pressed control: '+JSON.stringify({before,after}));assert.ok(Math.abs(before.top-after.top)<1,JSON.stringify({before,after}));};

  // Exact review-03 path, plus a second native selector, a button and a label.
  // The held control is chosen AFTER native End changes the operation domain.
  for(const selector of ['#scenario','#stability-id','#reset','#boundary'])for(const mode of ['pending','commit']){
    await viewport(390,844,true);await fresh('#view=ring&scenario=seeds&g=.18');hold(/\/surfaces.bin$/);
    await evaluate("document.querySelector('#scenario').focus({preventScroll:true})");await key();await heldCount(1);
    if(selector==='#boundary')await watch('#boundary').then(()=>evaluate('window.boundaryNode=boundaryNode.parentElement'));
    else await watch(selector);
    const p=await evaluate(`(()=>{if(${JSON.stringify(selector)}!=='#scenario'&&${JSON.stringify(selector)}!=='#stability-id')boundaryNode.scrollIntoView({block:'center'});const r=boundaryNode.getBoundingClientRect();return{x:${selector==='#scenario'?'130':'r.left+r.width/2'},y:r.top+${selector==='#scenario'?'27':'r.height/2'}};})()`);
    await touch('touchStart',p);const before=await measure(p);
    if(mode==='commit')await release();
    const after=await measure(p);
    if(mode==='commit')assert.equal(await evaluate('window.folds.snapshot().navigation.status'),'ready','Ready while touch is still held');
    await touch('touchEnd');await waitFor('boundaryClicks.length>0');
    const clicks=await evaluate('boundaryClicks');checkPosition(before,after);assert.ok(clicks.every(c=>c.trusted));assert.equal(clicks[0].original,true);assert.equal(clicks[0].hit,true);assert.ok(Math.abs(clicks[0].top-before.top)<1);
    if(selector==='#boundary'){assert.deepEqual(clicks.map(c=>c.id),['LABEL','boundary']);assert.equal(await evaluate('window.folds.snapshot().target.boundary'),true);}else assert.deepEqual(clicks.map(c=>c.id),[selector.slice(1)]);
    if(mode==='pending')await release();
    const cleaned=await clean();report.scrollBoundaries.push({case:'stability-native-end',selector,mode,p,before,after,clicks,cleaned});
    // Close a native select popup without synthesizing a select change.
    for(const type of ['rawKeyDown','keyUp'])await send('Input.dispatchKeyEvent',{type,key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
  }
  report.checks.push('review-03: native End → held stability response → full 390 touch preserves scenario/stability selector, reset and label geometry and trusted click; ready precedes release; pending controls agree');

  // Shortening content BELOW the pressed disclosure used to clamp scrollY at
  // the bottom before scrollBy could restore it. Real diagnostic selection
  // removes one case while leaving this summary and its native action valid.
  for(const input of ['touch','mouse'])for(const mode of ['pending','commit']){
    await viewport(input==='touch'?390:1366,input==='touch'?844:850,input==='touch');
    await fresh('#view=ring&scenario=seeds&g=.18');
    hold(/\/surfaces.bin$/);
    await evaluate("document.querySelector('#scenario').focus({preventScroll:true})");await key();await heldCount(1);
    // Fit the whole remaining document beneath the summary into a real layout
    // viewport; this places that valid control at the lower scroll boundary.
    const height=await evaluate("Math.ceil(document.documentElement.scrollHeight-(document.querySelector('#evidence summary').getBoundingClientRect().top+scrollY)+180)");
    await viewport(input==='touch'?390:1366,height,input==='touch');
    await watch('#evidence > summary');await evaluate('scrollTo(0,document.documentElement.scrollHeight)');
    const p=await evaluate('(()=>{const r=boundaryNode.getBoundingClientRect();return{x:r.left+30,y:r.top+12}})()');
    if(input==='touch')await touch('touchStart',p);else await mouse('mousePressed',p);
    const before=await measure(p);assert.ok(Math.abs(before.maxScroll-before.scrollY)<1);assert.equal(before.hit,true);
    if(mode==='commit')await release();
    const after=await measure(p);
    if(input==='touch')await touch('touchEnd');else await mouse('mouseReleased',p);
    await waitFor('boundaryClicks.length>0');const clicks=await evaluate('boundaryClicks');
    if(mode==='pending')await release();const cleaned=await clean();report.scrollBoundaries.push({case:'bottom-diagnostics',input,mode,height,p,before,after,clicks,cleaned});
    checkPosition(before,after);assert.equal(clicks[0].original,true);assert.equal(clicks[0].trusted,true);assert.equal(clicks[0].hit,true);assert.ok(Math.abs(clicks[0].top-before.top)<1);assert.equal(await evaluate('boundaryNode.parentElement.open'),true);
  }
  report.checks.push('review-03: lower scroll boundary full mouse/touch on persistent evidence disclosure survives real stability commit shortening evidence below it, preserving trusted click/default open and releasing space');

  // Repeated ready/cancel cycles must not retain top padding, a minimum page
  // height, or an old pointer which steals the following keyboard operation.
  await viewport(390,844,true);await fresh('#view=ring&scenario=seeds&g=.18');
  const naturalHeights=[];
  for(let cycle=0;cycle<3;cycle++){
    // A fresh load ensures the binary remains a genuine asynchronous response.
    await fresh('#view=ring&scenario=seeds&g=.18');hold(/\/surfaces.bin$/);
    await evaluate("document.querySelector('#scenario').focus({preventScroll:true})");await key();await heldCount(1);await watch('#scenario');
    const p=await evaluate('({x:130,y:boundaryNode.getBoundingClientRect().top+27})');await touch('touchStart',p);const before=await measure(p);await release();const after=await measure(p);checkPosition(before,after);
    await touch('touchCancel');const cleaned=await clean();assert.deepEqual(await evaluate('boundaryClicks'),[]);
    // Touch the button again after cancellation and verify its actual action.
    await watch('#zoom-in');const button=await evaluate("(()=>{boundaryNode.scrollIntoView({block:'center'});const r=boundaryNode.getBoundingClientRect();return{x:r.left+r.width/2,y:r.top+r.height/2}})()");await touch('touchStart',button);await touch('touchEnd');await waitFor('window.folds.snapshot().target.zoom===1.1');assert.equal((await evaluate('boundaryClicks'))[0].id,'zoom-in');
    await evaluate("document.querySelector('#point').focus({preventScroll:true})");const value=await evaluate("document.querySelector('#point').value");
    for(const type of ['rawKeyDown','keyUp'])await send('Input.dispatchKeyEvent',{type,key:'ArrowRight',code:'ArrowRight',windowsVirtualKeyCode:39});assert.notEqual(await evaluate("document.querySelector('#point').value"),value);
    naturalHeights.push(cleaned.height);report.scrollBoundaries.push({case:'cancel-and-recover',cycle,before,after,cleaned});
  }
  assert.equal(new Set(naturalHeights).size,1,'Repeated cancellation does not accumulate empty document space');
  report.checks.push('review-03: three ready-before-cancel cycles release all temporary space, produce no click, retain identical natural heights and allow next native touch plus keyboard');

  // Keep one document/study alive: repeated cached async commits still exercise
  // acquisition/release, including a release outside that produces no click.
  await fresh('#view=ring&scenario=seeds&g=.18');const heights=new Map();
  for(let cycle=0;cycle<6;cycle++){
    await evaluate('scrollTo(0,0)');await watch('#scenario');
    const p=await evaluate('(()=>{const r=boundaryNode.getBoundingClientRect();return{x:130,y:r.top+27}})()');
    const revision=await evaluate('window.folds.snapshot().navigation.revision'),seed=cycle%2?19:7;
    await touch('touchStart',p);const before=await measure(p);
    await evaluate(`location.hash='view=ring&scenario=seeds&seed=${seed}&g=.18'`);await waitFor(`window.folds.snapshot().navigation.revision>${revision}`);await settled();
    const after=await measure(p);checkPosition(before,after);await touch(cycle%2?'touchEnd':'touchCancel');
    if(cycle%2){await waitFor('boundaryClicks.length===1');assert.equal((await evaluate('boundaryClicks'))[0].id,'scenario');for(const type of ['rawKeyDown','keyUp'])await send('Input.dispatchKeyEvent',{type,key:'Escape',code:'Escape',windowsVirtualKeyCode:27});}else assert.deepEqual(await evaluate('boundaryClicks'),[]);
    const cleaned=await clean();if(heights.has(seed))assert.equal(cleaned.height,heights.get(seed));else heights.set(seed,cleaned.height);
    report.scrollBoundaries.push({case:'same-document-repeat',cycle,seed,before,after,cleaned});
  }
  await watch('#reset');
  const p=await evaluate("(()=>{boundaryNode.scrollIntoView({block:'center'});const r=boundaryNode.getBoundingClientRect();return{x:r.left+r.width/2,y:r.top+r.height/2}})()");
  await mouse('mousePressed',p);await evaluate("location.hash='view=ring&scenario=seeds&seed=7&g=.18'");await waitFor('window.folds.snapshot().target.seed===7');await settled();
  await mouse('mouseReleased',{x:1,y:1});await clean();assert.deepEqual(await evaluate('boundaryClicks.filter(c=>c.original)'),[]);
  // Abandoning a scene during a press releases the reservation synchronously.
  await watch('#reset');const p2=await evaluate('(()=>{const r=boundaryNode.getBoundingClientRect();return{x:r.left+r.width/2,y:r.top+r.height/2}})()');await mouse('mousePressed',p2);await evaluate("location.hash='view=ring&scenario=seeds&seed=19&g=.18'");await settled();
  await evaluate("location.hash='view=about'");await settled();await clean();await mouse('mouseReleased',{x:1,y:1});
  report.checks.push('review-03: six commits in one document alternate native click/cancel with stable natural heights; mouseup outside and cross-page abandonment release all space without activation');
  await send('Page.removeScriptToEvaluateOnNewDocument',{identifier:clock.identifier});setRequestHook(null);
}
