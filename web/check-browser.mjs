/** Repeatable real Chromium checks. Node >=22 and an installed Chrome; no npm install. */
import {spawn} from 'node:child_process';
import {mkdtemp,mkdir,readFile,writeFile,rm,access} from 'node:fs/promises';
import {join,resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
import {checkEntries} from './check-entry-browser.mjs';
import {checkScrollBoundaries} from './check-boundaries.mjs';
import {checkLocalIdentity,checkTouchAnchors,checkReviewContinuity,checkLifecycle} from './check-lifecycle.mjs';
import {checkTargetEquivalence,checkPendingLayout} from './check-target-browser.mjs';
import {checkNavigation,checkPlayback,checkFrameControls,checkIntentControls} from './check-navigation.mjs';
import {createHash} from 'node:crypto';
import {frameData} from '../experiments/ring/browser.mjs';
import {frameData as edgeFrameData} from '../experiments/edge/browser.mjs';

const root=resolve(dirname(fileURLToPath(import.meta.url)),'..');
const arg=name=>{const i=process.argv.indexOf(name);return i<0?undefined:process.argv[i+1];};
const out=resolve(arg('--out')||join(root,'outputs/browser'));
let browser=arg('--browser')||process.env.BROWSER;
if(!browser)for(const p of ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome','/Applications/Chromium.app/Contents/MacOS/Chromium','/usr/bin/chromium','/usr/bin/chromium-browser','/usr/bin/google-chrome']){try{await access(p);browser=p;break;}catch{}}
if(!browser)throw Error('请用 --browser 指定已安装 Chrome / Chromium 的可执行文件。');
await mkdir(out,{recursive:true});
const profile=await mkdtemp(join(out,'.profile-'));
const server=spawn(process.env.PYTHON||'python3',[join(root,'explore.py'),'--no-open','--port','0'],{cwd:root,stdio:['ignore','pipe','pipe']});
let chrome,ws,serverLog='';
server.stderr.on('data',data=>{serverLog+=data;});
const hashFile=async path=>createHash('sha256').update(await readFile(join(root,path))).digest('hex');
const sourcePaths=['web/check-entry-browser.mjs','web/grow/index.html','web/grow/style.css','web/check-boundaries.mjs','web/check-lifecycle.mjs','web/target.mjs','web/check-target.mjs','web/check-target-browser.mjs','web/check-navigation.mjs','web/evidence.mjs','experiments/edge/browser.mjs','experiments/edge/data/v1/index.json','experiments/edge/data/v1/geometry.bin','experiments/stability/data/v1/display.json','experiments/stability/data/v1/surfaces.bin','experiments/stability/data/v1/map-b200u-s7.json','experiments/stability/data/v1/sensitivity-halfstep.json','experiments/stability/data/v1/map-b50u-s7.json','experiments/stability/data/v1/map-b50u-s19.json','docs/NATURE.md','explore.py','web/index.html','web/style.css','web/app.mjs','web/model.mjs','web/render.mjs','web/check-browser.mjs','web/check-data.mjs','experiments/ring/data/v1/map.json','experiments/ring/data/v1/geometry.bin','experiments/ear/data/study.json','experiments/attachment/data/study.json','experiments/attachment/comparison.json'];
const sourceSHA256=Object.fromEntries(await Promise.all(sourcePaths.map(async path=>[path,await hashFile(path)])));
const report={schema:'folds.explorer.browser-check/1',testedAt:new Date().toISOString(),sourceSHA256,checks:[],screenshots:[],externalRequests:[],consoleErrors:[],networkFailures:[]};
const check=(name,fn)=>{fn();report.checks.push(name);};
function waitOutput(stream,regex){return new Promise((resolve,reject)=>{let all='';const timer=setTimeout(()=>reject(Error('启动超时')),20000);stream.on('data',data=>{all+=data;const m=all.match(regex);if(m){clearTimeout(timer);resolve(m);}});stream.on('error',reject);});}
try{
  const url=(await waitOutput(server.stdout,/研究浏览器：(http:\/\/127\.0\.0\.1:\d+\/web\/)\r?\n/))[1];
  assert.equal(new URL(url).pathname,'/web/');report.entryURL=url;
  chrome=spawn(browser,['--headless=new','--no-sandbox','--use-angle=swiftshader','--enable-unsafe-swiftshader','--no-first-run','--no-default-browser-check',`--user-data-dir=${profile}`,'--remote-debugging-port=0','about:blank'],{stdio:['ignore','ignore','pipe']});
  const endpoint=(await waitOutput(chrome.stderr,/DevTools listening on (ws:\/\/[^\s]+)/))[1];
  const port=new URL(endpoint).port;
  const pages=await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  ws=new WebSocket(pages.find(p=>p.type==='page').webSocketDebuggerUrl);
  await new Promise((resolve,reject)=>{ws.onopen=resolve;ws.onerror=reject;});
  let seq=0;const pending=new Map(),requestURLs=new Map();let requestHook=null;
  const send=(method,params={})=>new Promise((resolve,reject)=>{const id=++seq;pending.set(id,{resolve,reject});ws.send(JSON.stringify({id,method,params}));});
  ws.onmessage=event=>{const m=JSON.parse(event.data);if(m.id){const p=pending.get(m.id);pending.delete(m.id);if(m.error)p?.reject(Error(JSON.stringify(m.error)));else p?.resolve(m.result);}
    else if(m.method==='Runtime.exceptionThrown')report.consoleErrors.push(m.params.exceptionDetails.text);
    else if(m.method==='Network.loadingFailed')report.networkFailures.push({...m.params,url:requestURLs.get(m.params.requestId)});
    else if(m.method==='Network.requestWillBeSent'){const requested=m.params.request.url;requestURLs.set(m.params.requestId,requested);if(/^https?:/.test(requested)&&!requested.startsWith(new URL(url).origin))report.externalRequests.push(requested);}
    else if(m.method==='Fetch.requestPaused'){if(requestHook?.(m.params))return;const u=m.params.request.url;send(u.startsWith(new URL(url).origin)||u.startsWith('data:')?'Fetch.continueRequest':'Fetch.failRequest',{requestId:m.params.requestId,...(!u.startsWith(new URL(url).origin)&&!u.startsWith('data:')?{errorReason:'BlockedByClient'}:{})});}
  };
  await send('Page.enable');await send('Runtime.enable');await send('Network.enable');await send('Fetch.enable',{patterns:[{urlPattern:'*',requestStage:'Request'},{urlPattern:new URL(url).origin+'/experiments/*',requestStage:'Response'}]});
  const evaluate=async expression=>{const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;};
  const waitFor=async expression=>{for(let i=0;i<300;i++){if(await evaluate(expression))return;await new Promise(r=>setTimeout(r,50));}throw Error(`等待失败：${expression}\n${JSON.stringify(await evaluate("({hash:location.hash,navigation:window.folds?.snapshot().navigation,error:document.querySelector('#error')?.textContent})"))}`);};
  const viewport=async(w,h,touch=false)=>{await send('Emulation.setDeviceMetricsOverride',{width:w,height:h,deviceScaleFactor:1,mobile:touch});await send('Emulation.setTouchEmulationEnabled',{enabled:touch,maxTouchPoints:5});};
  const ready=`Boolean(window.folds)&&window.folds.snapshot().navigation.status==='ready'&&document.querySelector('#loading').hidden&&document.querySelector('#error').hidden`;
  const settled=async()=>{await waitFor(ready);await evaluate('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');};
  const go=async hash=>{
    const previous=await evaluate(`({href:location.href,origin:performance.timeOrigin,revision:window.folds?.snapshot().navigation.revision||0})`);
    const target=new URLSearchParams(hash.replace(/^#/,'')),view=target.get('view')||'ring';
    await send('Page.navigate',{url:url+hash});
    await waitFor(`${ready}&&window.folds.snapshot().state.view===${JSON.stringify(view)}&&(${JSON.stringify(previous.href===url+hash)}||performance.timeOrigin!==${previous.origin}||window.folds.snapshot().navigation.revision>${previous.revision})`);
    await settled();
    const current=await evaluate('window.folds.snapshot()');
    for(const key of ['scenario','stabilityID','earA','earB'])if(target.has(key))assert.equal(current.state[key],target.get(key),`Navigation target ${key}`);
  };
  const click=async selector=>{await evaluate(`document.querySelector(${JSON.stringify(selector)}).click()`);await settled();};
  const openEvidence=async()=>{if(!await evaluate(`document.querySelector('#evidence').open`))await click('#evidence summary');};
  const select=async(selector,value)=>{await evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(selector)});e.value=${JSON.stringify(String(value))};e.dispatchEvent(new Event('change',{bubbles:true}));})()`);await settled();};
  const range=async(selector,value)=>{await evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(selector)});e.value=${JSON.stringify(String(value))};e.dispatchEvent(new Event('input',{bubbles:true}));})()`);await settled();};
  const snap=()=>evaluate('window.folds.snapshot()');
  const screenshot=async(name,full=true)=>{await evaluate('document.fonts.ready');const layout=await send('Page.getLayoutMetrics');const height=Math.ceil(layout.cssContentSize.height);const width=Math.ceil(layout.cssContentSize.width);const shot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:full,...(full?{clip:{x:0,y:0,width,height,scale:1}}:{})});await writeFile(join(out,name),Buffer.from(shot.data,'base64'));report.screenshots.push(name);};
  const layout=()=>evaluate(`({width:innerWidth,scrollWidth:document.documentElement.scrollWidth,heading:document.querySelector('h2').getBoundingClientRect().height,errors:document.querySelector('#error').hidden})`);
  const m=JSON.parse(await readFile(join(root,'experiments/ring/data/v1/map.json'),'utf8')),bytes=await readFile(join(root,'experiments/ring/data/v1/geometry.bin'));
  const map={index:m,buffer:bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.byteLength)};
  const edgeIndex=JSON.parse(await readFile(join(root,'experiments/edge/data/v1/index.json'),'utf8'));
  const edgeBytes=await readFile(join(root,'experiments/edge/data/v1/geometry.bin'));
  const edgeMap={index:edgeIndex,buffer:edgeBytes.buffer.slice(edgeBytes.byteOffset,edgeBytes.byteOffset+edgeBytes.byteLength)};
  const stable=JSON.parse(await readFile(join(root,'experiments/stability/data/v1/display.json'),'utf8'));
  const stableBytes=await readFile(join(root,'experiments/stability/data/v1/surfaces.bin'));
  const archiveCache=new Map();
  const archivedFrame=async f=>{
    const key=`${f.kind}/${f.id}/${f.fi}`;if(archiveCache.has(key))return archiveCache.get(key);
    let d;
    if(f.stabilityStage){const meta=stable.surfaces.find(v=>v.id===f.id),original=frameData(map,f.stabilityID,f.fi);d={...original,positions:Array.from({length:meta.vertices*3},(_,i)=>stableBytes.readFloatLE(meta.offset_bytes+i*4))};}
    else if(f.kind==='edge')d=edgeFrameData(edgeMap,f.id,f.fi);
    else if(f.kind==='ear'||f.kind==='attachment'){
      const t=JSON.parse(await readFile(join(root,`experiments/${f.kind}/data`,f.id,'trajectory.json'),'utf8'));
      d={positions:t.P[f.fi].flat(),outer:t.rim,materialAngles:t.X.map(([x,y])=>Math.atan2(y/t.config.aspect,x)),ear:true};
    }else d=frameData(map,f.id,f.fi);
    archiveCache.set(key,d);return d;
  };
  const sourceCheck=async s=>{for(const f of s.frames.filter(Boolean)){
    const expected=Array.from((await archivedFrame(f)).positions);
    assert.deepEqual(f.positions,expected);assert.deepEqual(f.point.xyz,expected.slice(f.point.id*3,f.point.id*3+3));
  }};
  // Hit actual rendered path vertices. Never derive screen coordinates from chartScale.
  const hitPathVertex=async(selector,index)=>{
    const p=await evaluate(`(()=>{const path=document.querySelector(${JSON.stringify(selector)});const vertices=Array.from(path.getAttribute('d').matchAll(/[ML]([^ML]+)/g),m=>m[1].trim().split(/\\s+/).map(Number));const v=vertices[${index}];const p=new DOMPoint(v[0],v[1]).matrixTransform(path.getScreenCTM());return{x:p.x,y:p.y};})()`);
    await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:p.x,y:p.y});return snap();
  };
  const checkRenderedRim=async name=>{
    await evaluate(`scrollTo(0,document.querySelector('#rim-chart').getBoundingClientRect().top+scrollY-200)`);
    for(const [side,selector] of ['.line-a','.line-b'].entries()){
      const before=await snap(),f=before.frames[side],data=await archivedFrame(f),ear=data.ear;
      const expected=data.outer;
      for(let j=0;j<expected.length+(ear?0:1);j++){
        const hit=await hitPathVertex(selector,j);
        assert.equal(hit.frames[side].point.id,expected[j%expected.length],`${name} ${selector} vertex ${j}`);
        const targetAngle=data.materialAngles[expected[j%expected.length]];
        // Native pointer delivery may round screen pixels; no grid quantization is allowed.
        assert.ok(Math.abs(hit.requestedAngle-(j===expected.length?2*Math.PI:targetAngle))<.005,`${name} ${selector} vertex ${j}: requested ${hit.requestedAngle}, target ${targetAngle}`);
        for(const [i,other]of hit.frames.entries()){
          if(!other)continue;
          const otherData=await archivedFrame(other),angles=Array.from(otherData.outer,id=>otherData.materialAngles[id]);
          const distance=a=>{const d=Math.abs(a-hit.requestedAngle);return otherData.ear?d:Math.min(d,Math.abs(2*Math.PI-d));};
          assert.ok(distance(other.point.theta)<=Math.min(...angles.map(distance))+1e-12,'Each side independently selects nearest material angle');
          const upload=hit.uploads.find(u=>u.id===other.id);assert.deepEqual(upload.point,{id:other.point.id,theta:other.point.theta,xyz:other.point.xyz});
          const dot=await evaluate(`(()=>{const dot=document.querySelector('.dot-${i?'b':'a'}'),path=document.querySelector('.line-${i?'b':'a'}');const v=Array.from(path.getAttribute('d').matchAll(/[ML]([^ML]+)/g),m=>m[1].trim().split(/\\s+/).map(Number))[${other.point.index}];return {actual:[Number(dot.getAttribute('cx')),Number(dot.getAttribute('cy'))],expected:v};})()`);
          assert.deepEqual(dot.actual,dot.expected,'Graph dot is the same selected original vertex');
        }
        await sourceCheck(hit);
      }
    }
    report.checks.push(`${name}: all actual SVG vertices and closure hit exact material IDs on both paths`);
  };
  const audit=()=>evaluate(`(async()=>{const model=await import('./model.mjs'),study=await model.loadStudy();let n=0;for(const r of study.ring.index.runs)for(const f of r.frames){const v=model.getFrame(study,'ring',r.id,f.g);if(Math.abs(v.rim.rms-f.rim_rms)>1e-7)throw Error(r.id);n++;}for(const [id,t]of study.ear)for(const f of t.frames){const v=model.getFrame(study,'ear',id,f.area_excess);if(v.valid!==f.display_valid)throw Error(id);n++;}for(const [id,t]of study.attachment)for(const f of t.frames){const v=model.getFrame(study,'attachment',id,f.area_excess);if(v.valid!==f.display_valid)throw Error(id);n++;}for(const r of study.edge.index.runs)for(const f of r.frames){const v=model.getFrame(study,'edge',r.id,f.load);if(v.valid!==f.usable_equilibrium||Math.abs(v.rim.rms-f.rim_rms)>1e-7)throw Error(r.id);n++;}for(const id of study.stability.keys())for(const stage of ['source','final']){const v=model.stabilityFrame(study,id,stage);if(v.stabilityStage!==stage)throw Error(id);n++;}return n;})()`);
  if(process.argv.includes('--local-only')){
    await checkLocalIdentity({url,send,evaluate,waitFor,settled,viewport,report,setRequestHook:hook=>{requestHook=hook;}});
    report.result='passed';report.browser=(await send('Browser.getVersion')).product;await writeFile(join(out,'local.json'),JSON.stringify(report,null,2)+'\n');
  }else if(process.argv.includes('--boundaries-only')){
    await checkScrollBoundaries({url,send,evaluate,waitFor,settled,viewport,report,setRequestHook:hook=>{requestHook=hook;}});
    report.result='passed';report.browser=(await send('Browser.getVersion')).product;await writeFile(join(out,'boundaries.json'),JSON.stringify(report,null,2)+'\n');
  }else if(process.argv.includes('--anchors-only')){
    await checkTouchAnchors({url,send,evaluate,waitFor,settled,viewport,report,setRequestHook:hook=>{requestHook=hook;}});
    report.result='passed';report.browser=(await send('Browser.getVersion')).product;await writeFile(join(out,'anchors.json'),JSON.stringify(report,null,2)+'\n');
  }else if(process.argv.includes('--review-only')){
    await checkReviewContinuity({url,send,evaluate,waitFor,settled,viewport,report,setRequestHook:hook=>{requestHook=hook;}});
    report.result='passed';report.browser=(await send('Browser.getVersion')).product;await writeFile(join(out,'review.json'),JSON.stringify(report,null,2)+'\n');
  }else if(process.argv.includes('--lifecycle-only')){
    await checkLifecycle({url,send,evaluate,waitFor,settled,viewport,sourceCheck,report,screenshot,setRequestHook:hook=>{requestHook=hook;}});
    assert.deepEqual(report.externalRequests,[]);assert.deepEqual(report.consoleErrors,[]);
    for(const path of sourcePaths)assert.equal(await hashFile(path),sourceSHA256[path]);
    report.result='passed';report.browser=(await send('Browser.getVersion')).product;await writeFile(join(out,'lifecycle.json'),JSON.stringify(report,null,2)+'\n');
  }else if(process.argv.includes('--layout-only')){
    await checkPendingLayout({url,send,evaluate,waitFor,settled,viewport,sourceCheck,report,setRequestHook:hook=>{requestHook=hook;}});
    report.result='passed';await writeFile(join(out,'layout.json'),JSON.stringify(report,null,2)+'\n');
  }else if(process.argv.includes('--target-only')){
    await checkTargetEquivalence({url,send,evaluate,waitFor,settled,viewport,sourceCheck,report,setRequestHook:hook=>{requestHook=hook;}});
    assert.deepEqual(report.externalRequests,[]);assert.deepEqual(report.consoleErrors,[]);
    for(const path of sourcePaths)assert.equal(await hashFile(path),sourceSHA256[path]);
    report.result='passed';await writeFile(join(out,'target.json'),JSON.stringify(report,null,2)+'\n');
  }else if(process.argv.includes('--intent-only')){
    await checkIntentControls({url,send,evaluate,waitFor,settled,viewport,sourceCheck,report,setRequestHook:hook=>{requestHook=hook;}});
    for(const path of sourcePaths)assert.equal(await hashFile(path),sourceSHA256[path],`Source changed during verification: ${path}`);
    assert.deepEqual(report.externalRequests,[]);assert.deepEqual(report.consoleErrors,[]);
    report.result='passed';report.browser=(await send('Browser.getVersion')).product;
    await writeFile(join(out,'intent.json'),JSON.stringify(report,null,2)+'\n');
  }else if(process.argv.includes('--controls-only')){
    await checkFrameControls({url,send,evaluate,waitFor,settled,viewport,sourceCheck,report,setRequestHook:hook=>{requestHook=hook;}});
    report.result='passed';await writeFile(join(out,'controls.json'),JSON.stringify(report,null,2)+'\n');
  }else if(process.argv.includes('--playback-only')){
    await checkPlayback({url,send,evaluate,waitFor,settled,sourceCheck,report,setRequestHook:hook=>{requestHook=hook;}});
    for(const path of sourcePaths)assert.equal(await hashFile(path),sourceSHA256[path],`Source changed during verification: ${path}`);
    report.result='passed';report.browser=(await send('Browser.getVersion')).product;
    await writeFile(join(out,'playback.json'),JSON.stringify(report,null,2)+'\n');
  }else if(process.argv.includes('--audit-only')){
    await send('Network.setCacheDisabled',{cacheDisabled:true});await viewport(1366,850);await go('#view=nature');report.audits=[];
    for(let i=0;i<10;i++){const count=await audit();assert.equal(count,521);report.audits.push(count);}
    assert.deepEqual(report.externalRequests,[]);assert.deepEqual(report.consoleErrors,[]);
    for(const path of sourcePaths)assert.equal(await hashFile(path),sourceSHA256[path],`Source changed during verification: ${path}`);
    report.result='passed';report.browser=(await send('Browser.getVersion')).product;
    await writeFile(join(out,'audit.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({audits:report.audits,networkFailures:report.networkFailures}));
  }else{
  await checkEntries({url,send,evaluate,waitFor,viewport,report});
  await checkNavigation({url,send,evaluate,waitFor,settled,viewport,go,snap,sourceCheck,report,resourcesOnly:process.argv.includes('--resources-only'),setRequestHook:hook=>{requestHook=hook;}});
  if(process.argv.includes('--resources-only')){
    for(const path of sourcePaths)assert.equal(await hashFile(path),sourceSHA256[path],`Source changed during verification: ${path}`);
    report.result='passed';report.browser=(await send('Browser.getVersion')).product;
    await writeFile(join(out,'resources.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report.resources.map(({entries,...r})=>r),null,2));
  }else{
  await checkLifecycle({url,send,evaluate,waitFor,settled,viewport,sourceCheck,report,screenshot,setRequestHook:hook=>{requestHook=hook;}});
  await checkTargetEquivalence({url,send,evaluate,waitFor,settled,viewport,sourceCheck,report,setRequestHook:hook=>{requestHook=hook;}});
  await viewport(1440,900);await go('');let s=await snap();await sourceCheck(s);
  check('default actual four / three modes and equal camera scale',()=>{assert.deepEqual(s.frames.map(f=>f.visibleK),[4,3]);assert.ok(Math.abs(s.frames[0].rimRms-.140839191)<1e-8);assert.equal(s.uploads[0].halfWidth,s.uploads[1].halfWidth);assert.equal(s.webglError,0);});
  await screenshot('desktop.png');
  await go('#view=ring&el=-0.68&az=0.3');await sourceCheck(await snap());await screenshot('underside.png');report.checks.push('underside uses original geometry and double-sided light');
  await go('#view=ear&scenario=custom&earA=v1/narrow&earB=v1/broad-refined&g=0.4');
  await checkRenderedRim('41 versus 57 vertices');
  await go('#view=ear&scenario=custom&earA=v1/broad-refined&earB=v1/narrow&g=0.4');
  await checkRenderedRim('57 versus 41 vertices');
  const mixed=await snap();assert.equal(mixed.pointAngles.length,89);
  for(let i=0;i<mixed.pointAngles.length;i++){await range('#point',i);const u=await snap();assert.ok(Math.abs(u.requestedAngle-mixed.pointAngles[i])<1e-12);await sourceCheck(u);}
  report.checks.push('mixed-resolution slider visits complete 89-angle union without side quantization');
  await go('#view=ring');
  await range('#point',41);s=await snap();await sourceCheck(s);check('material ID and angle follow slider in both surfaces',()=>{assert.equal(s.frames[0].point.id,761);assert.equal(s.frames[1].point.id,761);assert.ok(Math.abs(s.frames[0].point.theta-41*Math.PI/40)<1e-12);});
  await checkRenderedRim('desktop native aspect ratio');
  await evaluate(`document.querySelector('#rim-chart').style.cssText='height:113px;transform:translateX(7px) scale(.91);transform-origin:0 0'`);
  await evaluate(`new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))`);
  await checkRenderedRim('desktop letterboxed and CSS transformed');
  await evaluate(`document.querySelector('#rim-chart').style.cssText=''`);
  await click('#growth');await click('#boundary');await click('#input');s=await snap();check('input, fixed boundary and growth layers remain independent',()=>{assert.ok(s.state.input&&s.state.growth&&s.state.boundary);assert.ok(s.uploads.every(u=>u.input));});
  await click('#input');await click('#growth');await click('#boundary');await evaluate('scrollTo(0,0)');
  const stage=await evaluate(`(()=>{const r=document.querySelector('#surface').getBoundingClientRect();return{x:r.x,y:r.y,w:r.width,h:r.height};})()`);
  const oldAz=(await snap()).state.az;
  await send('Input.dispatchMouseEvent',{type:'mousePressed',x:stage.x+100,y:stage.y+100,button:'left',clickCount:1});await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:stage.x+180,y:stage.y+140,button:'left',buttons:1});await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:stage.x+180,y:stage.y+140,button:'left',clickCount:1});
  s=await snap();check('drag turns shared camera without changing solved coordinates',()=>assert.ok(Math.abs(s.state.az-oldAz)>.5));await sourceCheck(s);
  await click('#reset');await click('#again');s=await snap();check('first repeat selects independent seed41, never left seed7',()=>{assert.equal(s.frames[1].id,'map-b50u-s41');assert.notEqual(s.frames[0].id,s.frames[1].id);});
  for(let i=0;i<4;i++){await click('#again');s=await snap();assert.notEqual(s.frames[0].id,s.frames[1].id);}report.checks.push('repeat cycles only seed19 / seed41');
  await select('#seed',7);assert.match(await evaluate(`document.querySelector('#finding').innerText`),/同一个保存样本/);report.checks.push('explicit identical sample states it is not an independent repeat');
  await select('#beta',.0008);s=await snap();check('bending cost selector changes actual run identity',()=>assert.equal(s.frames[0].id,'map-b800u-s7'));await select('#beta',.00005);
  await click('#play');await waitFor('window.folds.snapshot().state.g>0');await click('#play');const paused=(await snap()).state.g;await new Promise(r=>setTimeout(r,950));check('pause freezes actual saved load',()=>{});assert.equal((await snap()).state.g,paused);await click('#play');await waitFor(`window.folds.snapshot().state.g>${paused}`);await click('#play');
  report.checks.push('resume continues from paused load');
  await select('#scenario','step');await range('#load',12);s=await snap();await sourceCheck(s);check('same beta / seed, actual loading paths give five / three',()=>{assert.equal(s.state.g,.18);assert.deepEqual(s.frames.map(f=>f.visibleK),[5,3]);});
  await range('#load',1);s=await snap();check('missing coarse frame at g .015 stays absent',()=>{assert.equal(s.state.g,.015);assert.equal(s.frames[0],null);assert.ok(s.frames[1]);});
  await go('#view=ring');await select('#scenario','flat');s=await snap();check('flat dropdown opens documented stopping counterexample',()=>{assert.equal(s.state.beta,.0008);assert.equal(s.state.g,.06);assert.equal(s.frames[0].valid,false);assert.equal(s.frames[0].visibleK,null);});
  await select('#beta',.0002);await range('#load',0);s=await snap();check('flat controls retain later manual beta and load choices',()=>{assert.equal(s.state.beta,.0002);assert.equal(s.state.g,0);});
  await go('#view=ring&scenario=flat&beta=0.00005&g=0.18');s=await snap();check('explicit flat deep links retain their chosen conditions',()=>{assert.equal(s.state.beta,.00005);assert.equal(s.state.g,.18);});
  await go('#view=ring&scenario=flat&beta=0.0008&g=0.06');s=await snap();await sourceCheck(s);check('flat prototype failure is visibly diagnostic, not a visible fold count',()=>{assert.equal(s.frames[0].valid,false);assert.equal(s.frames[0].visibleK,null);assert.equal(s.frames[1].visibleK,3);});
  await openEvidence();assert.ok((await evaluate(`document.querySelector('#evidence-body').innerText`)).includes('−1.25678642e−4'));await screenshot('flat-diagnosis.png');
  await go('#view=ring&beta=0.00002&seed=19&g=0.18');s=await snap();check('unsampled beta / seed never borrows another run',()=>assert.equal(s.frames[1],null));
  await go('#view=ring&scenario=flat&beta=0.0002&g=0.03');
  assert.match(await evaluate(`document.querySelector('#specimen-a .metrics').innerText`),/e-5/);
  assert.doesNotMatch(await evaluate(`document.querySelector('#point-label').innerText`),/-0[.]0000/);
  report.checks.push('low nonzero RMS is scientific notation and selected z never rounds to negative zero');await screenshot('low-amplitude.png');
  await go('#view=ear&scenario=repeat&g=0.05');assert.doesNotMatch(await evaluate(`document.querySelector('#finding').innerText`),/到达相近候选/);
  await go('#view=ear&scenario=area&g=0');assert.match(await evaluate(`document.querySelector('#finding').innerText`),/初始平片/);
  report.checks.push('ear repeat and equal-area narratives follow current frame, including q0');assert.match(await evaluate(`document.querySelector('#question').textContent`),/总目标面积相同/);
  await go('#view=ear&scenario=area&g=0.4');s=await snap();await sourceCheck(s);const e0=JSON.parse(await readFile(join(root,'experiments/ear/data/v1/narrow/trajectory.json'),'utf8')),e1=JSON.parse(await readFile(join(root,'experiments/ear/data/v1/broad/trajectory.json'),'utf8'));
  check('narrow / broad have equal target natural area at actual q .4',()=>{assert.equal(e0.frames[5].target_area,e1.frames[5].target_area);assert.deepEqual(s.frames.map(f=>f.id),['v1/narrow','v1/broad']);});
  for(const scenario of ['attachment','mirror','repeat','failure','refined']){await select('#scenario',scenario);s=await snap();await sourceCheck(s);report.checks.push(`ear ${scenario}: original coordinates and source IDs`);}
  check('refined narrow has no valid frame substituted at q .4',()=>assert.equal(s.frames[1],null));
  await go('#view=ear&scenario=failure&g=0.05');s=await snap();check('failed original and bounded restart are separate',()=>{assert.equal(s.frames[0].valid,false);assert.equal(s.frames[1].valid,true);assert.notEqual(s.frames[0].id,s.frames[1].id);});
  for(const g of [.05,.10]){await go(`#view=ear&scenario=mirror&g=${g}`);check(`mirror q=${g} describes current saddle height reflection`,()=>{});assert.ok((await evaluate(`document.querySelector('#finding').textContent`)).includes('高度镜像，二次背景为鞍形'));}
  await go('#view=ear&scenario=mirror&g=0.4');s=await snap();await sourceCheck(s);for(let i=0;i<s.frames[0].positions.length;i++)assert.ok(Math.abs(s.frames[0].positions[i]-(i%3===2?-1:1)*s.frames[1].positions[i])<1e-10);report.checks.push('independently solved mirror agrees pointwise');assert.ok((await evaluate(`document.querySelector('#finding').textContent`)).includes('当前帧为独立求解的同向背景候选'));await openEvidence();assert.ok((await evaluate(`document.querySelector('#evidence-body').innerText`)).includes('重启来源'));await screenshot('ear-mirror.png');
  await select('#scenario','custom');assert.doesNotMatch(await evaluate(`document.querySelector('#question').textContent`),/目标面积相同/);await select('#ear-a','v1/broad-diagonal');s=await snap();check('all archived ear histories are reachable by custom selector',()=>assert.equal(s.frames[0].id,'v1/broad-diagonal'));
  const attachmentChecks=async name=>{
    await go('#view=attachment');s=await snap();await sourceCheck(s);
    assert.deepEqual(s.attachmentFrames.map(f=>f.shape),['鞍形','同向背景候选','鞍形','同向背景候选']);
    assert.equal(s.attachmentFrames[2].id,'restarts-v1/F10-G05');
    assert.equal(new Set(s.attachmentUploads.map(u=>u.halfWidth)).size,1);
    assert.equal((await layout()).width,(await layout()).scrollWidth);
    const inputs=await evaluate(`Array.from(document.querySelectorAll('#attachment-inputs article'),a=>({id:a.dataset.inputId,polygons:a.querySelectorAll('polygon').length,fixed:a.querySelector('.fixed-segment').getAttribute('d'),excluded:a.querySelector('.growth-excluded').getAttribute('d'),lambda:Array.from(a.querySelectorAll('polygon'),p=>Number(p.dataset.lambda))}))`);
    for(const input of inputs){const t=JSON.parse(await readFile(join(root,'experiments/attachment/data',input.id,'trajectory.json'),'utf8'));assert.equal(input.polygons,t.F.length);assert.deepEqual(input.lambda,t.face_lambda_schedule[5]);assert.equal((input.fixed.match(/M/g)||[]).length,t.fixed_edges.length);assert.equal((input.excluded.match(/M/g)||[]).length,t.growth_excluded_edges.length);}
    await select('#fixed-range','10');s=await snap();assert.equal(s.frames[1].id,'v1/F10-G10');await sourceCheck(s);
    await select('#growth-region','05');s=await snap();assert.equal(s.frames[1].id,'restarts-v1/F10-G05');assert.equal(s.frames[1].provenance.source_frame,1);
    await openEvidence();assert.match(await evaluate(`document.querySelector('#evidence-body').innerText`),/v1\/F10-G05/);
    report.restartCommands ||= {};report.restartCommands.primary=await evaluate(`Array.from(document.querySelectorAll('#evidence-body pre'),p=>p.textContent).find(s=>s.includes('--resume-from'))`);assert.match(report.restartCommands.primary,/--matrix primary --case F10-G05 /);
    await select('#source','original');s=await snap();assert.equal(s.frames[1],null);assert.equal(s.attachmentFrames[2],null);
    assert.match(await evaluate(`document.querySelector('#attachment-finding').innerText`),/失败或缺失/);
    await range('#load',1);s=await snap();assert.equal(s.frames[1].valid,false);assert.match(await evaluate(`document.querySelector('#finding').innerText`),/失败现场/);
    await select('#source','selected');s=await snap();assert.equal(s.frames[1].valid,true);assert.equal(s.frames[1].g,.05);
    await range('#load',0);assert.match(await evaluate(`document.querySelector('#attachment-finding').innerText`),/尚未施加增长/);
    await range('#load',2);const currentInput=await evaluate(`Array.from(document.querySelector('#attachment-inputs article:nth-child(2)').querySelectorAll('polygon'),p=>Number(p.dataset.lambda))`);assert.deepEqual(currentInput,JSON.parse(await readFile(join(root,'experiments/attachment/data/restarts-v1/F10-G05/trajectory.json'),'utf8')).face_lambda_schedule[2]);assert.match(await evaluate(`document.querySelector('#attachment-finding').innerText`),/当前帧尚不能支持/);
    await range('#load',5);await select('#growth-region','10');
    await select('#diagonal','backward');s=await snap();assert.ok(s.attachmentFrames.every(f=>f.shape==='鞍形'));assert.ok(s.attachmentFrames.every(f=>f.id.startsWith('diagonal-v1/')));await sourceCheck(s);
    assert.ok(await evaluate(`document.querySelector('#control').disabled`));
    assert.match(await evaluate(`document.querySelector('#attachment-finding').innerText`),/从 alternating 的同向背景变为 backward 的鞍形/);
    for(const i of [1,2]){await range('#load',i);const text=await evaluate(`document.querySelector('#attachment-finding').innerText`);assert.match(text,/alternating 也未出现同向背景候选/);assert.doesNotMatch(text,/这些候选对连边敏感/);}
    await range('#load',5);await select('#source','original');const absent=await evaluate(`document.querySelector('#attachment-finding').innerText`);assert.match(absent,/alternating 四格包含失败或缺失/);assert.doesNotMatch(absent,/这些候选对连边敏感/);
    await select('#source','selected');
    await screenshot(`attachment-${name}-backward.png`);
    await select('#diagonal','alternating');
    for(const control of ['mirror','seed43']){await select('#control',control);s=await snap();assert.equal(s.attachmentFrames[1].shape,'同向背景候选');assert.equal(s.frames[1].g,.4);await sourceCheck(s);if(control==='mirror'){await select('#growth-region','05');await openEvidence();report.restartCommands.mirror=await evaluate(`Array.from(document.querySelectorAll('#evidence-body pre'),p=>p.textContent).find(s=>s.includes('--resume-from'))`);assert.match(report.restartCommands.mirror,/--matrix controls --case F10-G05-mirror /);await select('#growth-region','10');}}
    await select('#control','primary');await select('#fixed-range','05');await select('#growth-region','10');
    await checkRenderedRim(`${name} attachment actual rim`);
    await evaluate(`document.querySelector('#evidence').open=false;scrollTo(0,0)`);await screenshot(`attachment-${name}.png`);
    await click('#attachment-cells button[data-case="F10-G05"]');s=await snap();assert.equal(s.state.fixedRange,'10');assert.equal(s.state.growthRegion,'05');assert.equal(s.frames[1].id,'restarts-v1/F10-G05');await sourceCheck(s);
    const hash=await evaluate('location.hash');await go(hash);s=await snap();assert.equal(s.frames[1].id,'restarts-v1/F10-G05');assert.equal(s.state.g,.4);
    report.checks.push(`${name} attachment: four actual cells, independent F/G, lambda input, shared q, backward counterexample, matched controls, restart/failure/missing, rim point and deep link`);
  };
  await attachmentChecks('desktop');
  await go('#view=map');s=await snap();check('63 actual map cells with one scale',()=>{assert.equal(s.mapUploads.length,63);assert.equal(new Set(s.mapUploads.map(u=>u.halfWidth)).size,1);});await screenshot('map.png');
  await click('#map-cells button[data-beta="0.00005"][data-g="0.18"]');s=await snap();check('map selection opens exact run and frame',()=>{assert.equal(s.state.view,'ring');assert.equal(s.frames[0].id,'map-b50u-s7');assert.equal(s.frames[0].fi,6);});
  for(const [name,w,h,touch]of [['tablet',768,1024,true],['phone',390,844,true]]){
    await viewport(w,h,touch);await go('#view=ring');await new Promise(r=>setTimeout(r,100));const l=await layout();check(`${name}: no page overflow and no loading error`,()=>{assert.equal(l.width,l.scrollWidth);assert.ok(l.errors);});
    const controls=await evaluate(`(()=>{const es=['again','scenario','beta','seed'].map(id=>document.getElementById(id));return es.map(e=>{const r=e.getBoundingClientRect();return{id:e.id,hit:document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===e,overlaps:es.filter(o=>o!==e).filter(o=>{const b=o.getBoundingClientRect();return Math.min(b.right,r.right)>Math.max(b.left,r.left)&&Math.min(b.bottom,r.bottom)>Math.max(b.top,r.top)}).map(o=>o.id)}})})()`);
    for(const c of controls){assert.ok(c.hit,`${name} ${c.id} center is operable`);assert.deepEqual(c.overlaps,[],`${name} ${c.id} never covers another selector`);}
    assert.match(await evaluate("document.querySelector('#again').textContent"),/切换右侧已有样本/);
    report.checks.push(`${name}: visible repeat explanation and all scene selectors are hit-testable without overlap`);
    await checkRenderedRim(`${name} native aspect ratio`);await evaluate('scrollTo(0,0)');
    await go('#view=ear&scenario=custom&earA=v1/narrow&earB=v1/broad-refined&g=0.4');await checkRenderedRim(`${name} 41 versus 57 vertices`);await go('#view=ring');await evaluate('scrollTo(0,0)');
    await range('#point',20);s=await snap();await sourceCheck(s);
    const r=await evaluate(`(()=>{const r=document.querySelector('#surface').getBoundingClientRect();return{x:r.x+150,y:r.y+90};})()`);
    const before=s.state.az;await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:r.x,y:r.y}]});await send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:r.x+40,y:r.y+15}]});await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
    check(`${name}: real touch drag rotates both models`,()=>{});assert.notEqual((await snap()).state.az,before);await click('#reset');await evaluate(`document.querySelector('#evidence').open=false`);await screenshot(`${name}.png`);
  }
  await viewport(390,844,true);await attachmentChecks('phone');
  const settleMapScroll=async()=>{
    let last=-1,stable=0;
    for(let i=0;i<100;i++){
      const x=await evaluate("document.querySelector('.map-scroll').scrollLeft");
      stable=Math.abs(x-last)<.25?stable+1:0;if(stable>=4)return;last=x;
      await new Promise(resolve=>setTimeout(resolve,40));
    }
    throw Error('Map native scrolling did not settle');
  };
  report.mapTouch=[];
  for(const [name,w,h]of [['tablet',768,1024],['phone',390,844]])for(let repeat=0;repeat<3;repeat++){
    await viewport(w,h,true);await go('#view=map');
    assert.equal(await evaluate('scrollY'),0,'Changing view starts at the page heading');
    await evaluate("document.querySelector('.map-scroll').scrollLeft=0");await settleMapScroll();
    const lm=await layout();assert.equal(lm.width,lm.scrollWidth);
    const az=(await snap()).state.az;
    const selector='#map-cells button[data-beta="0.00005"][data-g="0.3"]';
    const target=()=>evaluate(`(()=>{const b=document.querySelector(${JSON.stringify(selector)}),r=b.getBoundingClientRect(),area=document.querySelector('.map-scroll').getBoundingClientRect();const x=r.x+r.width/2,y=r.y+r.height/2;return{x,y,visible:x>area.left+4&&x<area.right-4&&y>0&&y<innerHeight,hit:document.elementFromPoint(x,y)?.closest('button')===b,scrollLeft:document.querySelector('.map-scroll').scrollLeft};})()`);
    let swipes=0;
    do{
      const pan=await evaluate(`(()=>{const r=document.querySelector('.map-scroll').getBoundingClientRect();return{x:Math.min(innerWidth-32,r.right-24),y:Math.min(innerHeight-80,r.y+150)};})()`);
      await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[pan]});
      for(let i=1;i<=6;i++){await send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:pan.x-i*32,y:pan.y}]});await new Promise(resolve=>setTimeout(resolve,20));}
      await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await settleMapScroll();swipes++;
    }while(!(await target()).visible&&swipes<6);
    if(repeat===0)await screenshot(`map-${name}-touch.png`,false);
    const p=await target();assert.ok(p.scrollLeft>30);assert.ok(p.visible&&p.hit,`${name} target must be visible and hit-testable after native swipe`);
    assert.equal((await snap()).state.az,az);
    await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:p.x,y:p.y}]});
    await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
    await waitFor(`${ready}&&window.folds.snapshot().state.view==='ring'`);await settled();
    s=await snap();assert.equal(s.state.g,.3);assert.equal(s.frames[0].id,'map-b50u-s7');assert.equal(s.frames[0].fi,8);await sourceCheck(s);
    assert.equal((await layout()).width,(await layout()).scrollWidth);
    report.mapTouch.push({viewport:[w,h],repeat:repeat+1,swipes,scrollLeft:p.scrollLeft,run:s.frames[0].id,frame:s.frames[0].fi,g:s.frames[0].g});
    report.checks.push(`${name} map repeat ${repeat+1}: settled native swipe, real target hit, exact last-column run/frame and operable layout`);
  }
  await go('#view=about');check('Chinese rules and evidence links are readable',()=>{});assert.ok((await evaluate('document.body.innerText')).includes('自然物记录'));
  const links=await evaluate(`Array.from(document.querySelectorAll('#about-view a[href]:not([href^="#"])'),a=>a.href)`);
  for(const link of links)assert.equal((await fetch(link)).status,200,link);
  await go('#view=ring&beta=0.00005&seed=19&g=0.18&point=0.25&az=0.8&el=0.7&zoom=1.1');s=await snap();check('deep link restores conditions, camera, actual load and material point',()=>{assert.equal(s.state.az,.8);assert.equal(s.state.g,.18);assert.equal(s.state.point,.25);});await sourceCheck(s);
  // Every archived frame is checked in the actual browser consumer, not only Node.
  for(const [name,w,h,touch]of [['desktop',1440,1000,false],['tablet',768,1024,true],['phone',390,844,true]]){
    await viewport(w,h,touch);await go('#view=edge&scenario=mixed&g=.06');s=await snap();
    assert.deepEqual(s.frames.map(f=>f.id),['area-p3-b10','area-p16-b10']);assert.equal(s.frames[1].visibleK,9);
    for(const f of s.frames){assert.deepEqual(f.positions,Array.from(edgeFrameData(edgeMap,f.id,f.fi).positions));assert.deepEqual(f.point.xyz,f.positions.slice(f.point.id*3,f.point.id*3+3));}
    assert.equal((await layout()).scrollWidth,w);
    await checkRenderedRim(`${name} edge`);
    await evaluate('scrollTo(0,0)');await click('#input');await click('#growth');await click('#boundary');s=await snap();assert.ok(s.uploads.every(u=>u.input));
    assert.ok(s.frames.every(f=>f.lambda.some(v=>v>1)));await screenshot(`edge-${name}-input.png`,false);
    await click('#input');await click('#play');await waitFor('window.folds.snapshot().state.g>0');await click('#play');assert.equal((await snap()).playing,false);
    await go('#view=edge&scenario=mixed&g=.06');
    const r=await evaluate(`(()=>{const r=document.querySelector('#surface').getBoundingClientRect();return{x:r.x+r.width*.4,y:Math.min(innerHeight-30,r.y+100)};})()`),before=(await snap()).state.az;
    if(touch){await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[r]});await send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:r.x+42,y:r.y+12}]});await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});}
    else{await send('Input.dispatchMouseEvent',{type:'mousePressed',button:'left',clickCount:1,...r});await send('Input.dispatchMouseEvent',{type:'mouseMoved',button:'left',buttons:1,x:r.x+42,y:r.y+12});await send('Input.dispatchMouseEvent',{type:'mouseReleased',button:'left',clickCount:1,x:r.x+42,y:r.y+12});}
    assert.notEqual((await snap()).state.az,before);await click('#reset');await screenshot(`edge-${name}.png`);
    await select('#scenario','unknown');s=await snap();assert.equal(s.state.g,.06);assert.equal(s.frames[1].valid,false);assert.ok((await evaluate("document.querySelector('#finding').innerText")).includes('unknown'));
    if(name==='desktop'){const presets=(await import('./model.mjs')).EDGE_PRESETS;for(const [scenario,pair]of Object.entries(presets)){await select('#scenario',scenario);const v=await snap();assert.deepEqual(v.frames.filter(Boolean).map(f=>f.id),pair);await sourceCheck(v);}}
    await select('#scenario','mesh');s=await snap();assert.deepEqual(s.frames.map(f=>f.id),['low-smallperturb','low-refined']);await checkRenderedRim(`${name} edge unequal mesh`);
    await go('#view=ring&scenario=stability&stabilityID=map-b50u-s19&g=.18');assert.equal(await evaluate("document.querySelector('#play').hidden"),true);
    for(const c of stable.cases){
      await select('#stability-id',c.id);s=await snap();assert.deepEqual(s.frames.map(f=>f.stabilityStage),['source','final']);
      for(const f of s.frames){const meta=stable.surfaces.find(v=>v.id===f.id),expected=Array.from({length:meta.vertices*3},(_,i)=>stableBytes.readFloatLE(meta.offset_bytes+i*4));assert.deepEqual(f.positions,expected);assert.equal(f.gradient,meta.gradient_inf);}
      assert.ok((await evaluate("document.querySelector('#local-evidence').innerText")).includes(c.id));
    }
    await select('#stability-id','map-b50u-s19');await checkRenderedRim(`${name} stability source/final`);await evaluate('scrollTo(0,0)');await screenshot(`stability-${name}.png`);
    const evidenceY=await evaluate("document.querySelector('#local-evidence').getBoundingClientRect().top+scrollY");await evaluate(`scrollTo(0,${evidenceY})`);await screenshot(`stability-${name}-evidence.png`,false);
    await go('#view=ring&scenario=seeds&beta=.00005&seed=19&g=.15');assert.equal(await evaluate("document.querySelector('#local-evidence').hidden"),true,'No evidence leaks to adjacent frames');
    await go('#view=nature');assert.equal((await layout()).scrollWidth,w);await screenshot(`nature-${name}.png`);
    const localLinks=await evaluate(`Array.from(document.querySelectorAll('#nature-view a[href]:not([href^="#"])'),a=>a.href)`);for(const link of localLinks)assert.equal((await fetch(link)).status,200,link);
    report.checks.push(`${name}: edge source coordinates, actual playback, input field, rotation, unequal-grid material tracing, unknown, four source/final identities and offline natural evidence`);
  }
  const browserAudit=await audit();check('all 513 loading frames and eight stability surfaces read in real browser',()=>assert.equal(browserAudit,521));
  // Force the actual no-WebGL branch in fresh documents; source links must follow the scene.
  await send('Page.addScriptToEvaluateOnNewDocument',{source:'HTMLCanvasElement.prototype.getContext=()=>null;'});
  for(const [view,path]of [['ring','experiments/ring/data/v1/figures/seeds.png'],['ear','experiments/ear/figures/histories.png'],['attachment','experiments/attachment/figures/factorial.png'],['edge','experiments/edge/data/v1/figures/surfaces.png']]){
    await send('Page.navigate',{url:url+`?fallback=${view}#view=${view}`});await settled();await waitFor(`!document.querySelector('#canvas-fallback').hidden`);
    const href=await evaluate(`document.querySelector('#canvas-fallback a').href`);assert.ok(href.endsWith(path));assert.equal((await fetch(href)).status,200);
  }
  report.checks.push('no-WebGL fallback links to each scene actual archive figure');
  check('offline requests only and no uncaught browser errors',()=>{assert.deepEqual(report.externalRequests,[]);assert.deepEqual(report.consoleErrors,[]);});
  for(const path of sourcePaths)assert.equal(await hashFile(path),sourceSHA256[path],`Source changed during verification: ${path}`);
  report.screenshotSHA256=Object.fromEntries(await Promise.all(report.screenshots.map(async path=>[path,createHash('sha256').update(await readFile(join(out,path))).digest('hex')])));
  report.result='passed';report.browser=(await send('Browser.getVersion')).product;
  await writeFile(join(out,'report.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report,null,2));
  }
  }
}catch(error){
  report.result='failed';report.error=error.stack;await writeFile(join(out,'failure.json'),JSON.stringify(report,null,2)+'\n');throw error;
}finally{
  ws?.close();
  const terminate=async child=>{if(child&&child.exitCode===null){const ended=new Promise(r=>child.once('exit',r));child.kill('SIGTERM');const timeout=setTimeout(()=>child.kill('SIGKILL'),3000);await ended;clearTimeout(timeout);}};
  await terminate(chrome);await terminate(server);await writeFile(join(out,'server.log'),serverLog);await rm(profile,{recursive:true,force:true,maxRetries:10,retryDelay:100});
}
