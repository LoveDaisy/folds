/** Node22+ / local Chromium. Actual frame controls, coordinates and canvas draws. */
import {spawn} from 'node:child_process';
import {readFile,writeFile,mkdir,mkdtemp,rm} from 'node:fs/promises';
import {resolve,dirname,join,sep,extname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createServer} from 'node:http';
import {once} from 'node:events';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
const root=resolve(dirname(fileURLToPath(import.meta.url)),'../..');
const arg=name=>{const i=process.argv.indexOf(name);return i<0?undefined:process.argv[i+1];};
const out=arg('--out');if(!out)throw Error('--out required (use Goal ledger artifacts for temporary checks)');
const scratch=arg('--scratch')||out;await mkdir(out,{recursive:true});await mkdir(scratch,{recursive:true});const profile=await mkdtemp(join(scratch,'.chrome-'));
const browser=arg('--browser')||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const report={schema:'folds.overfold.browser/1',checks:[],errors:[],externalRequests:[]};
report.source_sha256=Object.fromEntries(await Promise.all(['experiments/overfold/viewer.html','experiments/overfold/data/v3/display.json','experiments/overfold/check-browser.mjs'].map(async p=>[p,createHash('sha256').update(await readFile(join(root,p))).digest('hex')])));
let corrupt='';
const server=createServer(async(req,res)=>{try{const p=resolve(root,'.'+new URL(req.url,'http://localhost').pathname);if(!p.startsWith(root+sep))throw Error('path');let data=await readFile(p);if(corrupt && p.endsWith(corrupt))data=Buffer.concat([data,Buffer.from(' ')]);res.setHeader('Content-Type',extname(p)==='.html'?'text/html':extname(p)==='.json'?'application/json':'application/octet-stream');res.end(data);}catch{res.statusCode=404;res.end('missing');}});
server.listen(0,'127.0.0.1');await once(server,'listening');const origin=`http://127.0.0.1:${server.address().port}`;
let chrome,ws;
try{
 chrome=spawn(browser,['--headless=new','--no-sandbox','--use-angle=swiftshader','--enable-unsafe-swiftshader','--no-first-run',`--user-data-dir=${profile}`,'--remote-debugging-port=0','about:blank'],{stdio:['ignore','ignore','pipe']});
 const endpoint=await new Promise((yes,no)=>{let s='';const timer=setTimeout(()=>no(Error('Chrome startup timeout')),20000);chrome.stderr.on('data',d=>{s+=d;const m=s.match(/DevTools listening on (ws:\/\/\S+)/);if(m){clearTimeout(timer);yes(m[1]);}});chrome.on('error',no);});
 const port=new URL(endpoint).port;const pages=await(await fetch(`http://127.0.0.1:${port}/json/list`)).json();
 ws=new WebSocket(pages.find(p=>p.type==='page').webSocketDebuggerUrl);await once(ws,'open');
 let seq=0;const pending=new Map();
 const send=(method,params={})=>new Promise((yes,no)=>{const id=++seq;pending.set(id,{yes,no});ws.send(JSON.stringify({id,method,params}));});
 ws.onmessage=e=>{const m=JSON.parse(e.data);if(m.id){const p=pending.get(m.id);pending.delete(m.id);m.error?p.no(Error(JSON.stringify(m.error))):p.yes(m.result);}else if(m.method==='Runtime.exceptionThrown')report.errors.push(m.params.exceptionDetails);else if(m.method==='Network.requestWillBeSent'&&/^https?:/.test(m.params.request.url)&&!m.params.request.url.startsWith(origin))report.externalRequests.push(m.params.request.url);};
 const evaluate=async expression=>{const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;};
 await send('Page.enable');await send('Runtime.enable');await send('Network.enable');

 await send('Page.addScriptToEvaluateOnNewDocument',{source:`window.paints={};const original=CanvasRenderingContext2D.prototype.fill;CanvasRenderingContext2D.prototype.fill=function(...a){window.paints[this.canvas.id]=(window.paints[this.canvas.id]||0)+1;return original.apply(this,a);};`});
 await send('Emulation.setDeviceMetricsOverride',{width:1500,height:1050,deviceScaleFactor:1,mobile:false});
 const open=async()=>{await evaluate(`document.getElementById('status')?.replaceChildren()`);await send('Page.navigate',{url:origin+'/experiments/overfold/viewer.html'});for(let i=0;i<400;i++){const ready=await evaluate(`document.getElementById('status')?.textContent||''`);if(ready.includes('已核对')||ready.includes('不展示'))return ready;await new Promise(r=>setTimeout(r,50));}throw Error('viewer verification timed out');};
 assert.ok((await open()).includes('已核对'));
 const disk=JSON.parse(await readFile(join(root,'experiments/overfold/data/v3/display.json'),'utf8'));
 const qs=[...new Set(disk.runs.flatMap(r=>r.frames.map(f=>f.q)))].sort((a,b)=>a-b);
 assert.deepEqual(await evaluate(`[...document.querySelector('#load').options].map(o=>Number(o.value))`),qs);
 for(const q of qs){const before=await evaluate('({...window.paints})');
  await evaluate(`(()=>{const e=document.getElementById('load');e.value=${JSON.stringify(String(q))};e.dispatchEvent(new Event('change'));})()`);
  const after=await evaluate('({...window.paints})');
  for(const run of disk.runs){const frame=run.frames.find(f=>f.q===q);assert.equal((after[run.id]||0)-(before[run.id]||0),frame?.candidate?run.F.length:0);}
  const labels=await evaluate(`[...document.querySelectorAll('small')].map(e=>e.textContent)`);assert.ok(labels.every(s=>s.includes('q='+Number(q).toFixed(2))));
 }
 report.checks.push('All 24 actual frames: actual Canvas fill count equals original F; exact q options and per-panel load labels. No interpolation.');
 const box=await evaluate(`(()=>{const r=document.querySelector('canvas').getBoundingClientRect();return{x:r.x+180,y:r.y+180};})()`);
 const before=await send('Page.captureScreenshot',{format:'png'});
 await send('Input.dispatchMouseEvent',{type:'mousePressed',...box,button:'left',clickCount:1});
 await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:box.x+75,y:box.y+25,button:'left',buttons:1});
 await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:box.x+75,y:box.y+25,button:'left',clickCount:1});
 const after=await send('Page.captureScreenshot',{format:'png'});assert.notEqual(before.data,after.data);
 report.checks.push('Actual pointer drag changes rendered pixels for the shared camera');
 await evaluate(`document.getElementById('reset').click()`);
 const shot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});await writeFile(join(out,'desktop.png'),Buffer.from(shot.data,'base64'));
 await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});await evaluate(`window.dispatchEvent(new Event('resize'))`);
 assert.equal(await evaluate('document.documentElement.scrollWidth'),390);
 const phone=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});await writeFile(join(out,'phone.png'),Buffer.from(phone.data,'base64'));
 report.checks.push('390px viewport without horizontal overflow');
 for(const fault of ['display.json','narrow/replay.json','guard.c','src/folds/stability.py']){corrupt=fault;assert.ok((await open()).includes('不展示'));assert.equal(await evaluate('document.querySelectorAll("canvas").length'),0);assert.equal(await evaluate('Object.values(window.paints).reduce((a,b)=>a+b,0)'),0);}
 report.checks.push('Corrupt display, replay credential, guard or shared Hessian source: no surface painted, no canvas retained');
 assert.deepEqual(report.errors,[]);assert.deepEqual(report.externalRequests,[]);
 report.checks.push('No runtime exceptions or external requests');
 await writeFile(join(out,'browser.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));
}finally{
 if(ws)ws.close();
 if(chrome){const done=once(chrome,'exit');chrome.kill();await done;}
 server.closeAllConnections();await new Promise(r=>server.close(r));await rm(profile,{recursive:true,force:true});
}
