/** Bounded publication smoke. --grow-only limits it to first-screen regressions.
 * No npm; owns its HTTP servers and Chrome only. */
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {createServer} from 'node:http';
import {access,mkdir,mkdtemp,readFile,rm,stat,writeFile} from 'node:fs/promises';
import {join,resolve,sep} from 'node:path';

const arg=n=>{const i=process.argv.indexOf(n);return i<0?null:process.argv[i+1];};
assert.ok(arg('--site')&&arg('--out'),'Supply --site and --out (evidence directory).');
const site=resolve(arg('--site')),out=resolve(arg('--out'));
await mkdir(out,{recursive:true});
let browser=arg('--browser');
for(const p of ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome','/usr/bin/chromium','/usr/bin/google-chrome']) {
  if(browser)break;try{await access(p);browser=p;}catch{}
}
assert.ok(browser,'Supply an installed Chrome with --browser.');
const profile=await mkdtemp(join(out,'.chrome-'));
const report={scope:'bounded static publication smoke; no numerical or full GPU audit',bases:[],errors:[],external:[],badResponses:[],browserDefaultIcons:[]};
let chrome,ws,server,origin,basePrefix='',seq=0;
const pending=new Map();
const send=(method,params={})=>new Promise((ok,fail)=>{const id=++seq;pending.set(id,{ok,fail});ws.send(JSON.stringify({id,method,params}));});
const evaluate=async expression=>{const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;};
const pause=ms=>new Promise(r=>setTimeout(r,ms));
async function wait(expression){const until=Date.now()+20000;do{if(await evaluate(expression))return;await pause(80);}while(Date.now()<until);throw Error('Timed out: '+expression);}
async function go(url,ready){
  const before=await evaluate('({href:location.href,time:performance.timeOrigin})'),target=new URL(url);
  const reload=new URL(before.href).origin!==target.origin||new URL(before.href).pathname!==target.pathname||new URL(before.href).search!==target.search;
  await send('Page.navigate',{url});
  await wait(`location.pathname===${JSON.stringify(target.pathname)}&&location.search===${JSON.stringify(target.search)}&&${reload?`performance.timeOrigin!==${before.time}&&`:''}document.readyState==='complete'&&(${ready})`);
}
async function screenshot(name){const r=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});await writeFile(join(out,name+'.png'),Buffer.from(r.data,'base64'));}
async function localLinks(){
  const links=await evaluate(`Array.from(document.querySelectorAll('a[href]:not([hidden])'),a=>a.href).filter(u=>u.startsWith(location.origin+'/'))`);
  for(const link of new Set(links)){
    const url=new URL(link);assert.ok(url.pathname.startsWith(basePrefix+'/'),link);
    assert.equal((await fetch(link.split('#')[0],{method:'HEAD'})).status,200,link);
  }
  return new Set(links).size;
}
// Bounded regression for the navigation row that previously pushed coil play
// below 844px. Keep the full scientific/GPU suite separate.
async function growFirstScreen(base, record) {
  record.firstScreen = [];
  async function measure(width, scene, pair, arm, compare, from, {current=false,extraLine=false}={}) {
    await send('Emulation.setDeviceMetricsOverride',{width,height:844,deviceScaleFactor:1,mobile:width<=540});
    await send('Emulation.setTouchEmulationEnabled',{enabled:width<=540,maxTouchPoints:5});
    const frame=scene==='coil'?13:scene==='fork'?5:7;
    const query=from?'?from=wonderloom':'';
    if(!current)await go(base+`web/grow/${query}#scene=${scene}&pair=${pair}&arm=${arm}&frame=${frame}&compare=${compare}`,`window.grow?.snapshot().ready`);
    await evaluate('document.fonts.ready');
    const layout=await evaluate(`(()=>{
      const s=window.grow.snapshot(),box=e=>{const r=e.getBoundingClientRect();return {x:r.x,y:r.y,w:r.width,h:r.height,b:r.bottom,disabled:e.disabled||false,hit:e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))};};
      const text=e=>{const r=document.createRange();r.selectNodeContents(e);return {...box(e),text:e.textContent,font:getComputedStyle(e).font,lineHeight:getComputedStyle(e).lineHeight,lines:new Set(Array.from(r.getClientRects(),r=>r.y)).size};};
      const gl=document.querySelector('canvas').getContext('webgl'),program=gl.getParameter(gl.CURRENT_PROGRAM);
      const uniform=name=>Array.from(gl.getUniform(program,gl.getUniformLocation(program,name)));
      const gpu=program?{view:uniform('view'),center:uniform('center'),extent:uniform('extent'),viewport:Array.from(gl.getParameter(gl.VIEWPORT))}:null;
      if(gpu)gpu.normalizedBounds=s.frames.filter(f=>!f.missing).map(f=>[0,1].map(axis=>{let max=0;for(let j=0;j<f.positions.length;j+=3){let x=0;for(let k=0;k<3;k++)x+=gpu.view[3*k+axis]*(f.positions[j+k]-gpu.center[k]);max=Math.max(max,Math.abs(x/gpu.extent[axis]));}return max;}));
      return {width:innerWidth,scroll:document.documentElement.scrollWidth,scrollY,state:s.state,missing:s.frames.map(f=>Boolean(f.missing)),uploads:s.uploads,
        boxes:Object.fromEntries(['play','load','load-label','restart','previous','next','input',s.state.scene!=='coil'&&innerWidth<=540?'detail-view':'frame-view','reset','zoom-in','zoom-out','condition','compare',...(!document.querySelector('#pair-label').hidden?['pair']:[]),...(!document.querySelector('#trace-label').hidden?['trace-label']:[]),...(!document.querySelector('#contact-label').hidden?['contact-label']:[])].map(id=>[id,box(document.getElementById(id))])),
        links:Array.from(document.querySelectorAll('.site-context a:not([hidden])'),a=>({text:a.textContent,href:a.href,...box(a)})),
        header:box(document.querySelector('.shell')),nav:Array.from(document.querySelectorAll('.shell a,.shell button'),box),
        title:text(document.querySelector('#question')),premise:text(document.querySelector('#premise')),
        css:{conditions:getComputedStyle(document.querySelector('.conditions')).display,viewRows:getComputedStyle(document.querySelector('.view-tools')).gridTemplateRows,playbackRows:getComputedStyle(document.querySelector('.playback')).gridTemplateRows},
        stage:box(document.querySelector('#stage')),labels:Array.from(document.querySelectorAll('#stage-labels>div:not([hidden])'),e=>e.textContent),gpu};
    })()`);
    record.firstScreen.push({width,scene,pair,arm,compare,from,current,extraLine,...layout});
    assert.equal(layout.scroll,width,'grow first-screen horizontal overflow');
    assert.equal(layout.scrollY,0,'first-screen checks never scroll controls into view');
    assert.equal(layout.header.h,48,'48px scene navigation');
    for(const b of layout.nav)assert.ok(b.hit&&b.y>=0&&b.b<=48&&b.x>=0&&b.x+b.w<=width+.1,'whole scene navigation in one row');
    assert.deepEqual([layout.state.scene,layout.state.pair,layout.state.variant,layout.state.step,layout.state.compare],[scene,pair,arm,frame,Boolean(compare)]);
    for(const [id,b] of Object.entries(layout.boxes)){
      assert.ok(b.w>0&&b.h>0&&b.x>=0&&b.x+b.w<=width+.1&&b.y>=0&&b.b<=844,`first screen ${width} ${scene}/${pair} ${id}: ${JSON.stringify(b)}`);
      assert.ok(b.hit,`unobscured ${id}`);
      if(width<=540&&id!=='load'&&id!=='load-label')assert.ok(b.h>=44,`phone touch height ${id}`);
    }
    if(width<=540)assert.equal(layout.boxes.load.h,24,'unchanged native range touch height');
    // Every visible control and readout owns its rectangle, including disabled
    // end-frame buttons. A center-only hit test can miss partial overlap.
    const entries=Object.entries(layout.boxes);
    for(let i=0;i<entries.length;i++)for(let j=i+1;j<entries.length;j++){
      const [a,r]=entries[i],[b,s]=entries[j];
      assert.ok(Math.min(r.x+r.w,s.x+s.w)-Math.max(r.x,s.x)<=.1||Math.min(r.b,s.b)-Math.max(r.y,s.y)<=.1,`no overlap: ${a}/${b}`);
    }
    if(scene==='coil')assert.equal(layout.boxes['frame-view'].disabled,layout.missing.every(Boolean),'missing-only local fit stays unavailable');
    assert.equal(layout.links.length,from?3:2);
    for(const link of layout.links)assert.ok(link.hit&&link.y>=0&&link.b<=844&&link.x>=0&&link.x+link.w<=width+.1,'reading/back link visible and reachable');
    assert.ok(layout.links.some(l=>decodeURI(l.href).includes(scene==='coil'?'folds-3/#2-隔着一条缝':scene==='fork'?'folds-2/#4-花边有多宽':'folds-3/#4-找一条折痕')));
    if(from)assert.ok(layout.links.some(l=>l.href==='https://wonderloom.space/projects/folds/'));
    if(layout.gpu){
      const {view:m,extent:e,viewport:v}=layout.gpu;
      const scaleX=Math.hypot(m[0],m[3],m[6])*v[2]/e[0],scaleY=Math.hypot(m[1],m[4],m[7])*v[3]/e[1];
      assert.ok(Math.abs(scaleX/scaleY-1)<1e-6,'actual GPU XYZ isotropic scale');
      if(!current){
        assert.equal(layout.state.camera.focus,undefined,'cold layout checks use the default full frame');
        assert.ok(layout.gpu.normalizedBounds.flat().every(x=>x<=1.00001),'complete default geometry framing');
      }
    }
    if(layout.uploads.length===2){assert.deepEqual(layout.uploads[0].halfHeight,layout.uploads[1].halfHeight);assert.equal(layout.uploads[0].rect.w,layout.uploads[1].rect.w);assert.equal(layout.uploads[0].rect.h,layout.uploads[1].rect.h);}
    return layout;
  }
  async function touch(id, fraction=.5) {
    const b=await evaluate(`(()=>{const r=document.getElementById(${JSON.stringify(id)}).getBoundingClientRect();return {x:r.x+r.width*${fraction},y:r.y+r.height/2};})()`);
    assert.ok(b.x>=0&&b.y>=0&&b.x<=await evaluate('innerWidth')&&b.y<=844,`touch ${id} in viewport`);
    await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{id:1,...b}]});
    await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
    return {id,...b};
  }
  // Reproduce checkResolution's real path, rather than a cold comparison URL
  // with the default camera. The closeup, B arm and two actual uploads survive
  // through the measurement. Exercise the native range and primary controls.
  record.resolutionInteractions=[];
  for(const width of [390,360,320])for(const from of [false,true]){
    await measure(width,'overfold','resolution','a',0,from);
    const clicks=[await touch('detail-view')];
    await wait('window.grow.snapshot().ready&&Boolean(window.grow.snapshot().state.camera.focus)');
    const camera=await evaluate('window.grow.snapshot().state.camera');
    await evaluate(`const e=document.querySelector('#condition');e.value='b';e.dispatchEvent(new Event('change',{bubbles:true}));`);
    await wait(`window.grow.snapshot().ready&&window.grow.snapshot().state.variant==='b'`);
    clicks.push(await touch('compare'));
    await wait('window.grow.snapshot().ready&&window.grow.snapshot().state.compare');
    const name=(basePrefix?'project':'root')+`-resolution-${width}-${from?'from':'direct'}-pair-close`;
    await screenshot(name);
    const layout=await measure(width,'overfold','resolution','b',1,from,{current:true});
    assert.deepEqual(layout.state.camera,camera,'same closeup after arm/comparison changes');
    assert.deepEqual(layout.uploads.map(u=>[u.case,u.frame]),[['narrow',7],['refined',7]],'two actual mesh uploads at frame7');
    assert.ok(layout.uploads[1].count>layout.uploads[0].count,'refined mesh actually uploaded');
    assert.ok(layout.uploads[0].rect.y+layout.uploads[0].rect.h<=layout.uploads[1].rect.y,'phone panes stacked without overlap');
    if(width>=360){
      // Force a real additional heading line as a fallback-font stress probe.
      // Leave fonts, copy, canvas, camera and control dimensions unchanged.
      await evaluate(`document.querySelector('#question').style.maxWidth=${JSON.stringify(layout.title.w)}*.65+'px'`);
      await screenshot(name+'-extra-title-line');
      const wrapped=await measure(width,'overfold','resolution','b',1,from,{current:true,extraLine:true});
      assert.ok(wrapped.title.lines>layout.title.lines,'stress probe really wraps heading');
      assert.ok(wrapped.boxes.load.b<=836,'extra title line retains at least 8px first-screen margin');
      assert.deepEqual([wrapped.stage.w,wrapped.stage.h],[layout.stage.w,layout.stage.h],'heading wrap preserves canvas dimensions');
      assert.deepEqual(wrapped.state.camera,camera,'heading wrap preserves closeup');
      await evaluate(`document.querySelector('#question').style.maxWidth=''`);
    }
    clicks.push(await touch('load',.45));
    await wait('window.grow.snapshot().ready&&window.grow.snapshot().state.step>0&&window.grow.snapshot().state.step<7');
    const scrub=await evaluate(`({step:window.grow.snapshot().state.step,value:document.querySelector('#load').value,label:document.querySelector('#load-label').textContent,aria:document.querySelector('#load').getAttribute('aria-valuetext')})`);
    assert.equal(Number(scrub.value),scrub.step);assert.equal(scrub.label,scrub.aria);
    clicks.push(await touch('play'));
    await wait('window.grow.snapshot().ready&&window.grow.snapshot().playing');
    clicks.push(await touch('play'));
    await wait('window.grow.snapshot().ready&&!window.grow.snapshot().playing');
    assert.deepEqual(await evaluate('window.grow.snapshot().state.camera'),camera,'range and playback preserve closeup');
    clicks.push(await touch('reset'));
    await wait('window.grow.snapshot().ready&&!window.grow.snapshot().state.camera.focus');
    record.resolutionInteractions.push({width,from,clicks,camera,scrub,reset:true});
  }
  for(const pair of ['direction','mesh'])for(const arm of ['a','b'])for(const compare of [0,1])for(const from of [false,true]){
    const layout=await measure(390,'coil',pair,arm,compare,from);
    if(pair==='mesh'&&arm==='b'&&!compare&&!from)await screenshot((basePrefix?'project':'root')+'-coil-mesh-single-first-screen');
    if(arm==='b'&&compare&&from)await screenshot((basePrefix?'project':'root')+`-coil-${pair}-first-screen`);
    // Exercise the first-screen primary button with browser input, then select
    // material, local fit and reset on a saved frame. No scrolling into view.
    const b=layout.boxes.play,x=b.x+b.w/2,y=b.y+b.h/2;
    await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{id:1,x,y}]});
    await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
    await wait('window.grow.snapshot().playing&&window.grow.snapshot().ready&&window.grow.snapshot().state.step<13');
    await evaluate(`document.querySelector('#play').click();const e=document.querySelector('#input');e.value='material';e.dispatchEvent(new Event('change',{bubbles:true}));`);
    await wait(`window.grow.snapshot().ready&&window.grow.snapshot().state.input==='material'`);
    await evaluate(`document.querySelector('#frame-view').click()`);
    await wait('window.grow.snapshot().ready&&Boolean(window.grow.snapshot().state.camera.focus)');
    await evaluate(`document.querySelector('#reset').click()`);
    await wait('window.grow.snapshot().ready&&!window.grow.snapshot().state.camera.focus');
  }
  for(const width of [320,360,1440]){
    for(const scene of ['coil','overfold','fork']){
      await measure(width,scene,scene==='coil'?'mesh':scene==='overfold'?'resolution':'direction','b',1,true);
      await screenshot((basePrefix?'project':'root')+`-${scene}-${width}-first-screen`);
    }
  }
}
const mime={'.html':'text/html; charset=utf-8','.mjs':'text/javascript','.css':'text/css','.json':'application/json','.svg':'image/svg+xml','.webp':'image/webp','.mp4':'video/mp4','.md':'text/plain; charset=utf-8'};
async function serve(prefix){
  basePrefix=prefix;
  server=createServer(async(req,res)=>{try{
    const path=decodeURIComponent(new URL(req.url,'http://localhost').pathname);
    if(!path.startsWith(prefix+'/')){res.writeHead(404).end();return;}
    let file=resolve(site,'.'+path.slice(prefix.length));
    if(!file.startsWith(site+sep)&&file!==site){res.writeHead(403).end();return;}
    let info=await stat(file);
    if(info.isDirectory()){
      if(!path.endsWith('/')){res.writeHead(301,{Location:path+'/'}).end();return;}
      file=join(file,'index.html');info=await stat(file);
    }
    const ext=file.slice(file.lastIndexOf('.'));
    res.writeHead(200,{'Content-Type':mime[ext]||'application/octet-stream','Content-Length':info.size});
    res.end(req.method==='HEAD'?undefined:await readFile(file));
  }catch{res.writeHead(404).end();}});
  await new Promise(r=>server.listen(0,'127.0.0.1',r));origin=`http://127.0.0.1:${server.address().port}`;
  return origin+prefix+'/';
}
try{
  chrome=spawn(browser,['--headless=new','--no-sandbox','--use-angle=swiftshader','--enable-unsafe-swiftshader','--no-first-run','--no-default-browser-check',`--user-data-dir=${profile}`,'--remote-debugging-port=0','about:blank'],{stdio:['ignore','ignore','pipe']});
  let log='';
  const endpoint=await new Promise((ok,fail)=>{const timeout=setTimeout(()=>fail(Error('Chrome startup timeout')),15000);chrome.stderr.on('data',b=>{log+=b;const m=log.match(/DevTools listening on (ws:\/\/\S+)/);if(m){clearTimeout(timeout);ok(m[1]);}});chrome.once('error',fail);});
  const pages=await(await fetch(`http://127.0.0.1:${new URL(endpoint).port}/json/list`)).json();
  ws=new WebSocket(pages.find(p=>p.type==='page').webSocketDebuggerUrl);
  await new Promise((ok,fail)=>{ws.onopen=ok;ws.onerror=fail;});
  ws.onmessage=event=>{const m=JSON.parse(event.data);if(m.id){const p=pending.get(m.id);pending.delete(m.id);m.error?p?.fail(Error(JSON.stringify(m.error))):p?.ok(m.result);return;}
    if(m.method==='Runtime.exceptionThrown')report.errors.push(m.params.exceptionDetails.text);
    if(m.method==='Network.requestWillBeSent'&&/^https?:/.test(m.params.request.url)){
      const u=new URL(m.params.request.url);
      if(u.pathname==='/favicon.ico')report.browserDefaultIcons.push(u.href);
      else if(u.origin!==origin)report.external.push(u.href);
      else if(!u.pathname.startsWith(basePrefix+'/'))report.errors.push('request outside mount: '+u.pathname);
    }
    if(m.method==='Network.responseReceived'&&m.params.response.status>=400&&new URL(m.params.response.url).pathname!=='/favicon.ico')report.badResponses.push({url:m.params.response.url,status:m.params.response.status});
  };
  await send('Page.enable');await send('Runtime.enable');await send('Network.enable');
  await send('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:'reduce'}]});
  for(const prefix of ['','/folds']){
    await send('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
    const base=await serve(prefix),record={base:prefix||'/',states:[],localLinks:0};report.bases.push(record);
    if(process.argv.includes('--grow-only')){
      await growFirstScreen(base,record);
      await send('Page.navigate',{url:'about:blank'});await pause(150);
      await new Promise(r=>server.close(r));server=null;
      continue;
    }
    await send('Page.navigate',{url:base+'?from=wonderloom&probe=a%2Bb#free'});
    await wait(`location.pathname===${JSON.stringify(prefix+'/web/story/')}&&document.readyState==='complete'&&location.search==='?from=wonderloom&probe=a%2Bb'&&location.hash==='#free'`);
    assert.equal(await evaluate(`document.querySelector('[data-wonderloom-return]').hidden`),false);
    assert.equal(await evaluate(`document.querySelector('[data-wonderloom-return]').href`),'https://wonderloom.space/projects/folds/');
    const sources=await evaluate(`Array.from(document.querySelectorAll('img[src],video[src]'),e=>e.src)`);
    for(const url of new Set(sources))assert.equal((await fetch(url,{method:'HEAD'})).status,200,url);
    record.media=new Set(sources).size;
    const articleLinks=await evaluate(`Array.from(document.querySelectorAll('a[href*="/writing/articles/folds-"]'),a=>decodeURI(a.href))`);
    assert.deepEqual([...new Set(articleLinks.map(u=>u.match(/folds-(\d)/)[1]))].sort(),['1','2','3','4']);
    record.articleLinks=articleLinks;
    await evaluate(`document.querySelectorAll('iframe').forEach(f=>f.loading='eager')`);
    await wait(`Array.from(document.querySelectorAll('iframe')).every(f=>f.contentWindow?.toy?.snapshot())`);
    const frames=await evaluate(`Array.from(document.querySelectorAll('iframe'),f=>({url:f.src,kind:f.contentWindow.toy.snapshot().kind,embed:f.contentDocument.documentElement.classList.contains('embed')}))`);
    assert.deepEqual(frames.map(f=>f.kind),['growth','cortex']);
    for(const f of frames){assert.ok(f.embed);assert.equal(new URL(f.url).searchParams.get('embed'),'1');assert.equal(new URL(f.url).searchParams.get('from'),'wonderloom');}
    record.frames=frames;record.localLinks+=await localLinks();
    await screenshot((prefix?'project':'root')+'-story-wide');
    await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:false});
    await evaluate('scrollTo(0,0)');
    assert.equal(await evaluate('document.documentElement.scrollWidth>innerWidth'),false,'story narrow overflow');
    await screenshot((prefix?'project':'root')+'-story-narrow');
    for(const [path,kind,expected,chapter] of [
      ['web/?from=wonderloom#view=ring&scenario=flat&beta=0.0002&g=0.03','folds',{view:'ring',scenario:'flat',beta:.0002,g:.03},'folds-2/#3-数波浪'],
      ['web/?from=wonderloom#view=ring&scenario=seeds&beta=0.00005&seed=19&g=0.18','folds',{view:'ring',scenario:'seeds',beta:.00005,seed:19,g:.18},'folds-2/#3-数波浪'],
      ['web/grow/?from=wonderloom#scene=fork&compare=1&frame=5&trace=1','grow',{scene:'fork',step:5,compare:true,trace:true},'folds-2/#4-花边有多宽'],
      ['web/grow/?from=wonderloom#scene=overfold&pair=resolution&compare=1&frame=7','grow',{scene:'overfold',pair:'resolution',step:7,compare:true},'folds-3/#4-找一条折痕'],
      ['web/toys/growth.html?from=wonderloom','toy',{kind:'growth'},'folds-3/#3-拍木耳'],
      ['web/toys/cortex.html?from=wonderloom','toy',{kind:'cortex'},'folds-2/#5-再开一条脑沟'],
    ]){
      const ready=kind==='folds'?`window.folds?.snapshot().navigation.status==='ready'`:kind==='grow'?`window.grow?.snapshot().ready`:`!!window.toy?.snapshot()`;
      await go(base+path,ready);
      await wait(`(()=>{const s=window.${kind}.snapshot()${kind==='toy'?'':'.state'};return Object.entries(${JSON.stringify(expected)}).every(([k,v])=>s[k]===v);})()`);
      assert.ok((await evaluate(`decodeURI(document.querySelector('[data-article-context]').href)`)).endsWith(chapter));
      assert.equal(await evaluate('document.documentElement.scrollWidth>innerWidth'),false,path+' narrow overflow');
      record.localLinks+=await localLinks();record.states.push({path,expected,chapter});
      if(kind==='grow')await screenshot((prefix?'project':'root')+'-'+expected.scene+'-narrow');
    }
    // A real cross-page click retains the visitor marker and leaves the hash intact.
    await go(base+'web/?from=wonderloom#view=ring',`window.folds?.snapshot().navigation.status==='ready'`);
    await evaluate(`document.querySelector('#grow-entry').click()`);
    await wait(`location.pathname===${JSON.stringify(prefix+'/web/grow/')}&&new URLSearchParams(location.search).get('from')==='wonderloom'&&window.grow?.snapshot().ready`);
    await evaluate(`document.querySelector('#fork-nav').click()`);
    await wait(`window.grow?.snapshot().ready&&window.grow.snapshot().state.scene==='fork'&&decodeURI(document.querySelector('[data-article-context]').href).endsWith('folds-2/#4-花边有多宽')`);
    await growFirstScreen(base,record);
    await go(base+'web/toys/cortex.html',`!!window.toy?.snapshot()`);
    assert.equal(await evaluate(`document.querySelector('[data-wonderloom-return]').hidden`),true);
    await go(base+'experiments/overfold/viewer.html',`document.querySelector('#status')?.textContent==='已核对完整回放凭据与原始数据摘要'`);
    assert.equal(await evaluate(`document.querySelectorAll('#panels canvas').length`),3);
    record.archivedViewer='manifest, config and replay source hashes accepted; three original surfaces loaded';
    await send('Page.navigate',{url:'about:blank'});await pause(150);
    await new Promise(r=>server.close(r));server=null;
  }
  assert.deepEqual(report.errors,[]);assert.deepEqual(report.external,[]);assert.deepEqual(report.badResponses,[]);
  report.browser=(await send('Browser.getVersion')).product;report.status='passed';
}catch(error){report.status='failed';report.failure=String(error.stack||error);throw error;
}finally{
  ws?.close();if(server)await new Promise(r=>server.close(r));
  if(chrome&&chrome.exitCode===null){const stopped=new Promise(r=>chrome.once('exit',r));chrome.kill('SIGTERM');const timer=setTimeout(()=>chrome.kill('SIGKILL'),3000);await stopped;clearTimeout(timer);}
  await rm(profile,{recursive:true,force:true,maxRetries:10,retryDelay:100});
  await writeFile(join(out,'report.json'),JSON.stringify(report,null,2)+'\n');
}
console.log(JSON.stringify({status:report.status,bases:report.bases.length,states:report.bases.reduce((s,b)=>s+b.states.length,0)}));
