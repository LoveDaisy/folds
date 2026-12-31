/** Independent bounded story probe. No npm, solver, full GPU suite or deployment. */
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {createServer} from 'node:http';
import {access, mkdir, mkdtemp, readFile, rm, stat, writeFile} from 'node:fs/promises';
import {join, resolve, sep} from 'node:path';
const arg = n => {const i=process.argv.indexOf(n);return i<0?null:process.argv[i+1];};
assert.ok(arg('--site') && arg('--out'), 'Supply --site and --out.');
const site=resolve(arg('--site')), out=resolve(arg('--out'));
await mkdir(out,{recursive:true});
let browser=arg('--browser');
for (const p of ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome','/usr/bin/chromium','/usr/bin/google-chrome']) {
  if (browser) break; try {await access(p);browser=p;} catch {}
}
assert.ok(browser,'Supply an installed Chrome with --browser.');
const profile=await mkdtemp(join(out,'.chrome-'));
let chrome,ws,control,contextId,endpoint,server,origin,prefix='',seq=0,slow='';
const report={excludedToyRequests:[],scope:'bounded local exhibition media checks; toy iframe execution excluded; no full browser/scientific suite',cases:[],errors:[],responses:[],external:[]};
const pending=new Map();
const pause=ms=>new Promise(r=>setTimeout(r,ms));
const send=(method,params={},connection=ws)=>new Promise((ok,fail)=>{const id=++seq;const timer=setTimeout(()=>{pending.delete(id);fail(Error('CDP timeout: '+method));},20000);pending.set(id,{ok:r=>{clearTimeout(timer);ok(r);},fail:e=>{clearTimeout(timer);fail(e);}});connection.send(JSON.stringify({id,method,params}));});
async function evaluate(expression) {const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;}
async function wait(expression) {
  const end=Date.now()+15000;
  do {
    try {if(await evaluate(expression))return;}
    catch(error) {
      // Root redirects replace the execution context between navigation and
      // the next read. Retry only those protocol lifecycle errors, bounded.
      if(!/Execution context was destroyed|Cannot find context|Inspected target navigated or closed|Cannot find default execution context/.test(String(error)))throw error;
    }
    await pause(60);
  } while(Date.now()<end);
  throw Error('Timed out: '+expression);
}
async function go(url) {
  await send('Page.navigate',{url:'about:blank'});
  await wait(`location.href==='about:blank'`);
  await send('Page.navigate',{url});
  await wait(`location.href===${JSON.stringify(url)}&&document.readyState==='complete'`);
}
async function shot(name) {const r=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});await writeFile(join(out,name+'.png'),Buffer.from(r.data,'base64'));}
const mediaEntries=`performance.getEntriesByType('resource').filter(e=>/\\.webp(?:$|\\?)/.test(e.name)).map(e=>({url:new URL(e.name).pathname,bytes:e.encodedBodySize,transferred:e.transferSize}))`;
const readyPair=`Array.from(document.querySelectorAll('.split img')).every(i=>i.complete&&i.naturalWidth>0)`;
const box=`e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,width:r.width,height:r.height};}`;
const mime={'.html':'text/html','.css':'text/css','.mjs':'text/javascript','.svg':'image/svg+xml','.webp':'image/webp','.mp4':'video/mp4'};
async function serve() {
  server=createServer(async(req,res)=>{try {
    const path=decodeURIComponent(new URL(req.url,'http://local').pathname);
    if(!path.startsWith(prefix+'/')){res.writeHead(404).end();return;}
    let file=resolve(site,'.'+path.slice(prefix.length));
    if(file!==site&&!file.startsWith(site+sep)){res.writeHead(403).end();return;}
    let info=await stat(file);
    if(info.isDirectory()){file=join(file,'index.html');info=await stat(file);}
    if(slow && path.includes(slow)) await pause(500);
    res.writeHead(200,{'Content-Type':mime[file.slice(file.lastIndexOf('.'))]||'application/octet-stream','Content-Length':info.size});
    res.end(req.method==='HEAD'?undefined:await readFile(file));
  } catch {res.writeHead(404).end();}});
  await new Promise(r=>server.listen(0,'127.0.0.1',r));origin=`http://127.0.0.1:${server.address().port}`;
}
const receive=event=>{const m=JSON.parse(event.data);if(m.id){const p=pending.get(m.id);pending.delete(m.id);m.error?p?.fail(Error(JSON.stringify(m.error))):p?.ok(m.result);return;}
    if(m.method==='Network.requestWillBeSent'&&m.params.request.url.includes('/web/toys/'))report.excludedToyRequests.push(m.params.request.url);
    if(m.method==='Runtime.exceptionThrown')report.errors.push(m.params.exceptionDetails.text);
    if(m.method==='Network.responseReceived'&&m.params.response.status>=400&&!m.params.response.url.endsWith('/favicon.ico'))report.responses.push({url:m.params.response.url,status:m.params.response.status});
    if(m.method==='Network.requestWillBeSent'&&/^https?:/.test(m.params.request.url)&&new URL(m.params.request.url).origin!==origin)report.external.push(m.params.request.url);
  };

async function freshPage() {
  // Each cold scenario gets an isolated HTTP cache. Browser-global cache-clear
  // commands can stall on this platform with active media; contexts also keep
  // normal cache reuse intact during poster, view and playback checks.
  if(ws)ws.close();
  if(contextId)await send('Target.disposeBrowserContext',{browserContextId:contextId},control);
  contextId=(await send('Target.createBrowserContext',{},control)).browserContextId;
  const {targetId}=await send('Target.createTarget',{url:'about:blank',browserContextId:contextId},control);
  const pages=await(await fetch(`http://127.0.0.1:${new URL(endpoint).port}/json/list`)).json();
  ws=new WebSocket(pages.find(p=>p.id===targetId).webSocketDebuggerUrl);
  await new Promise((ok,fail)=>{ws.onopen=ok;ws.onerror=fail;});
  ws.onmessage=receive;
  await send('Page.enable');await send('Runtime.enable');await send('Network.enable');
  await send('Page.bringToFront');
  // The exhibition probe must not start unrelated live toy solvers. Their
  // files/links remain covered by the static boundary and startup checks.
  await send('Network.setBlockedURLs',{urls:['*/web/toys/*']});
  await send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
}
try {
  chrome=spawn(browser,['--headless=new','--no-sandbox','--use-angle=swiftshader','--enable-unsafe-swiftshader','--no-first-run','--no-default-browser-check',`--user-data-dir=${profile}`,'--remote-debugging-port=0','about:blank'],{stdio:['ignore','ignore','pipe']});
  let log='';
  endpoint=await new Promise((ok,fail)=>{const t=setTimeout(()=>fail(Error('Chrome startup timeout')),15000);chrome.stderr.on('data',b=>{log+=b;const m=log.match(/DevTools listening on (ws:\/\/\S+)/);if(m){clearTimeout(t);ok(m[1]);}});chrome.once('error',fail);});
  control=new WebSocket(endpoint);
  await new Promise((ok,fail)=>{control.onopen=ok;control.onerror=fail;});
  control.onmessage=receive;
  report.browser=await send('Browser.getVersion',{},control);
  // Cold contexts still exercise normal cache reuse inside each scenario.
  for(prefix of ['','/folds']) {
    await serve();const base=origin+prefix+'/';
    for(const [width,dpr] of [[390,3],[1440,1]]) {
      await freshPage();
      await send('Emulation.setDeviceMetricsOverride',{width,height:844,deviceScaleFactor:dpr,mobile:width===390});
      await go(base+'web/story/');await wait(readyPair);await pause(2200);
      const record={base:prefix||'/',width,dpr};report.cases.push(record);
      record.initial=await evaluate(mediaEntries);
      record.initialBytes=record.initial.reduce((n,e)=>n+e.bytes,0);
      assert.equal(record.initial.length,2,'only opening stills before scrolling');
      assert.ok(record.initialBytes<172*1024,'opening bytes below previous opening originals alone');
      assert.ok(record.initial.every(e=>e.url.includes('/media/display/')&&/(brain|walnut)-top/.test(e.url)));
      record.opening=await evaluate(`({boxes:Array.from(document.querySelectorAll('.split img'),${box}),images:Array.from(document.querySelectorAll('.split img'),i=>({src:i.currentSrc,sizes:i.sizes,fit:getComputedStyle(i).objectFit,inset:getComputedStyle(i).inset})),scroll:scrollY,posters:Array.from(document.querySelectorAll('video'),v=>v.getAttribute('poster'))})`);
      assert.deepEqual(record.opening.boxes[0],record.opening.boxes[1]);
      assert.equal(record.opening.scroll,0);assert.ok(record.opening.posters.every(p=>p===null));
      assert.ok(record.opening.images.every(i=>i.fit==='cover'&&i.inset==='0px'));
      await evaluate(`(()=>{const s=document.querySelector('.split input');s.value=72;s.dispatchEvent(new Event('input'));})()`);
      assert.equal(await evaluate(`getComputedStyle(document.querySelector('.split')).getPropertyValue('--seam')`),'72%');
      await evaluate(`(()=>{const s=document.querySelector('.split input');s.value=50;s.dispatchEvent(new Event('input'));})()`);
      await shot(`${prefix? 'folds':'root'}-${width}-opening`);
      record.scriptedLayout=await evaluate(`Array.from(document.querySelectorAll('.views'),p=>({fallbacks:Array.from(p.querySelectorAll('noscript'),n=>getComputedStyle(n).display),text:p.innerText,height:p.getBoundingClientRect().height,imageHeight:p.querySelector('img').getBoundingClientRect().height,captionHeight:p.querySelector('figcaption').getBoundingClientRect().height}))`);
      assert.equal(record.scriptedLayout.length,5);
      for(const p of record.scriptedLayout) {
        assert.ok(p.fallbacks.every(d=>d==='none'),'JS-enabled noscript must stay hidden');
        assert.ok(!/<(?:a|img)[ >]|srcset=|data-fallback-view=/.test(p.text),'no rendered fallback markup');
        assert.ok(p.height<=p.imageHeight+p.captionHeight+24,'figure only contains image and caption rows');
      }
      const ear=`document.querySelector('.ear .views')`;
      await evaluate(`${ear}.scrollIntoView({block:'center',behavior:'instant'})`);
      await wait(`${ear}.querySelector('img.selected').complete&&${ear}.querySelector('img.selected').naturalWidth>0`);
      record.earLayout=await evaluate(`({image:(${box})(${ear}.querySelector('img.selected')),caption:(${box})(${ear}.querySelector('figcaption')),viewport:innerHeight,text:${ear}.innerText})`);
      assert.ok(record.earLayout.image.y>=60&&record.earLayout.image.y+record.earLayout.image.height<=844,'whole specimen visible after centering');
      record.earBefore=await evaluate(`Array.from(${ear}.querySelectorAll(':scope>img'),i=>({label:i.dataset.view,src:i.getAttribute('src'),original:i.dataset.original}))`);
      assert.deepEqual(record.earBefore.map(i=>i.label),['看透光','看光泽']);
      assert.equal(record.earBefore[1].src,null,'hidden view remains inert until intent');
      slow='wood-ear-hero-';
      await evaluate(`${ear}.querySelectorAll('button')[1].click()`);
      await pause(80);
      record.pending=await evaluate(`({view:${ear}.querySelector('img.selected').dataset.view,opacity:getComputedStyle(${ear}.querySelector('img.selected')).opacity,original:${ear}.querySelector('.original').getAttribute('href')})`);
      assert.equal(record.pending.view,'看透光');assert.equal(record.pending.opacity,'1');assert.ok(record.pending.original.endsWith('wood-ear-backlit.webp'));
      await wait(`${ear}.querySelector('img.selected').dataset.view==='看光泽'`);slow='';
      record.earAfter=await evaluate(`({src:${ear}.querySelector('img.selected').currentSrc,original:${ear}.querySelector('.original').href,ready:${ear}.querySelector('img.selected').naturalWidth})`);
      assert.ok(record.earAfter.original.endsWith('/stage1/wood-ear-hero.webp'));assert.ok(record.earAfter.src.includes('/display/wood-ear-hero-'));
      await shot(`${prefix? 'folds':'root'}-${width}-ear`);
      // Rapid choices are ordered by the latest intent, including cached decode.
      await evaluate(`${ear}.querySelectorAll('button')[0].click();${ear}.querySelectorAll('button')[1].click()`);
      await wait(`${ear}.getAttribute('aria-busy')===null`);
      assert.equal(await evaluate(`${ear}.querySelector('img.selected').dataset.view`),'看光泽');
      record.readingResources=await evaluate(mediaEntries);
      assert.ok(record.readingResources.every(e=>e.url.includes('/display/')), 'scrolling and switching use display images only');
      assert.equal(record.readingResources.filter((e,i,a)=>e.transferred>0&&a.slice(0,i).some(p=>p.url===e.url&&p.transferred>0)).length,0, 'no duplicate still transfers while reading');
      // A native link action, and only that action, requests the full original.
      await evaluate(`${ear}.querySelector('.original').click()`);
      await wait(`location.pathname.endsWith('/stage1/wood-ear-hero.webp')`);
      record.originalNavigation=await evaluate('location.pathname');
      assert.equal((await fetch(record.earAfter.original,{method:'HEAD'})).status,200);
      // Deep link, poster selection, manual playback and seeking under reduce.
      await go(base+'web/story/#cortex');await wait(`document.querySelector('.brain video').poster!==''`);
      record.deepLink=await evaluate(`({hash:location.hash,section:document.querySelector('#cortex').getBoundingClientRect().top})`);
      assert.equal(record.deepLink.hash,'#cortex');
      await evaluate(`document.querySelector('.brain video').scrollIntoView({block:'center',behavior:'instant'})`);
      await wait(`document.querySelector('.brain video').src.startsWith('blob:')`);
      record.video=await evaluate(`({poster:document.querySelector('.brain video').poster,paused:document.querySelector('.brain video').paused,preload:document.querySelector('.brain video').preload})`);
      assert.ok(record.video.poster.includes('/display/brain-hero-'));assert.equal(record.video.paused,true);
      await evaluate(`document.querySelector('.brain video').play()`);
      await wait(`document.querySelector('.brain video').currentTime>0.1`);
      await evaluate(`(()=>{const v=document.querySelector('.brain video');v.pause();v.currentTime=v.duration/2;})()`);
      await wait(`document.querySelector('.brain video').currentTime>1`);
      record.video.seek=await evaluate(`({time:document.querySelector('.brain video').currentTime,duration:document.querySelector('.brain video').duration,paused:document.querySelector('.brain video').paused})`);
      record.deepResources=await evaluate(mediaEntries);
      assert.ok(record.deepResources.every(e=>e.url.includes('/display/')),'reading and initialization never request originals');
      record.duplicateTransfers=record.deepResources.filter((e,i,a)=>e.transferred>0&&a.slice(0,i).some(p=>p.url===e.url&&p.transferred>0));
      assert.equal(record.duplicateTransfers.length,0);
      // Motion preference permits autoplay but never forces it under reduce.
      await send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'no-preference'}]});
      await go(base+'web/story/#cortex');
      await evaluate(`document.querySelector('.brain video').scrollIntoView({block:'center',behavior:'instant'})`);
      await wait(`document.querySelector('.brain video').src.startsWith('blob:')`);
      await pause(500);
      // The runtime explicitly allows browsers to require a tap. Observe this
      // best-effort behavior; playback, seeking and reduce-motion pause remain
      // hard assertions, including manual fallback when autoplay did not start.
      record.autoplay=await evaluate(`({started:!document.querySelector('.brain video').paused&&document.querySelector('.brain video').currentTime>0.1,visibility:document.visibilityState,time:document.querySelector('.brain video').currentTime,policy:'browser default; best effort'})`);
      assert.equal(record.autoplay.visibility,'visible');
      if(!record.autoplay.started) {
        await evaluate(`document.querySelector('.brain video').play()`);
        await wait(`!document.querySelector('.brain video').paused&&document.querySelector('.brain video').currentTime>0.1`);
        record.autoplay.manualFallback=true;
      }
      await send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
      await wait(`document.querySelector('.brain video').paused`);
      // Root entry retains query/hash under both mounts.
      await send('Page.navigate',{url:base+'?probe=1#cage'});
      await wait(`location.pathname===${JSON.stringify(prefix+'/web/story/')}&&location.search==='?probe=1'&&location.hash==='#cage'&&document.readyState==='complete'`);
      record.rootDeepLink=await evaluate('location.pathname+location.search+location.hash');
    }
    for(const noJSWidth of [390,1440]) {
    // No JS: all original-order views, responsive fallback stills, native video.
    await freshPage();
    await send('Emulation.setDeviceMetricsOverride',{width:noJSWidth,height:844,deviceScaleFactor:1,mobile:noJSWidth===390});
    await send('Emulation.setScriptExecutionDisabled',{value:true});
    await go(base+'web/story/');
    await evaluate(`document.querySelector('.ear').scrollIntoView({block:'center',behavior:'instant'})`);
    await wait(`Array.from(document.querySelectorAll('.ear noscript img')).every(i=>i.complete&&i.naturalWidth>0)`);
    const fallback=await evaluate(`({views:Array.from(document.querySelectorAll('.ear noscript img'),i=>({label:i.dataset.fallbackView,naturalWidth:i.naturalWidth,display:getComputedStyle(i).display,src:i.currentSrc||i.src})),hidden:Array.from(document.querySelectorAll('img[data-src]'),i=>getComputedStyle(i).display),controls:Array.from(document.querySelectorAll('video'),v=>v.controls),slider:document.querySelector('.split input').hidden})`);
    assert.deepEqual(fallback.views.map(i=>i.label),['看透光','看光泽']);assert.ok(fallback.views.every(i=>i.display!=='none'&&i.src.includes('/display/')));assert.ok(fallback.hidden.every(d=>d==='none'));assert.ok(fallback.controls.every(Boolean));assert.equal(fallback.slider,true);
    fallback.wide=await evaluate(`Array.from(document.querySelectorAll('.wide'),f=>({links:f.querySelectorAll('a').length,nested:f.querySelectorAll('a a').length,fallbackImages:f.querySelectorAll('a > noscript > img').length,fallbackLinks:f.querySelectorAll('noscript a').length,linkedOriginal:f.querySelector('a').getAttribute('href')===f.querySelector('noscript img').dataset.original}))`);
    assert.equal(fallback.wide.length,4);
    assert.ok(fallback.wide.every(f=>f.links===1&&f.nested===0&&f.fallbackImages===1&&f.fallbackLinks===0&&f.linkedOriginal),'one valid original link per no-JS comparison');
    report.cases.push({base:prefix||'/',noJSWidth,noJS:fallback});
    await shot(`${prefix? 'folds':'root'}-${noJSWidth}-nojs`);
    await send('Emulation.setScriptExecutionDisabled',{value:false});
    }
    await go('about:blank');server.closeAllConnections();await new Promise(r=>server.close(r));server=null;
  }
  assert.deepEqual(report.errors,[]);assert.deepEqual(report.responses,[]);assert.deepEqual(report.external,[]);
  report.status='passed';
} catch(error) {report.status='failed';report.failure=String(error.stack||error);process.exitCode=1;}
finally {
  await writeFile(join(out,'report.json'),JSON.stringify(report,null,2)+'\n');
  if(ws)ws.close();
  if(control)control.close();
  if(chrome){const ended=new Promise(r=>chrome.once('exit',r));chrome.kill('SIGTERM');await Promise.race([ended,pause(3000)]);if(chrome.exitCode===null){chrome.kill('SIGKILL');await ended;}}
  if(server){server.closeAllConnections();await new Promise(r=>server.close(r));}
  await rm(profile,{recursive:true,force:true});
}
console.log(JSON.stringify(report));
