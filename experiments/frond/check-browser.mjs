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
const report={schema:'folds.frond.browser/1',checks:[],errors:[],externalRequests:[]};
report.source_sha256=Object.fromEntries(await Promise.all(['experiments/frond/viewer.html','experiments/frond/data/v1/display.json','experiments/frond/check-browser.mjs'].map(async p=>[p,createHash('sha256').update(await readFile(join(root,p))).digest('hex')])));
const server=createServer(async(req,res)=>{try{const p=resolve(root,'.'+new URL(req.url,'http://localhost').pathname);if(!p.startsWith(root+sep))throw Error('path');const data=await readFile(p);res.setHeader('Content-Type',extname(p)==='.html'?'text/html':extname(p)==='.json'?'application/json':'application/octet-stream');res.end(data);}catch{res.statusCode=404;res.end('missing');}});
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
 await send('Emulation.setDeviceMetricsOverride',{width:1250,height:1000,deviceScaleFactor:1,mobile:false});
 await send('Page.navigate',{url:origin+'/experiments/frond/viewer.html'});
 for(let i=0;i<200;i++){if(await evaluate(`Boolean(document.querySelector('#a').dataset.run)`))break;await new Promise(r=>setTimeout(r,50));}
 const disk=JSON.parse(await readFile(join(root,'experiments/frond/data/v1/display.json'),'utf8'));
 const set=async(id,value)=>evaluate(`(()=>{const e=document.getElementById(${JSON.stringify(id)});e.value=${JSON.stringify(String(value))};e.dispatchEvent(new Event('input'));})()`);
 let visited=0,withheld=0;
 for(const run of disk.runs){await set('left',run.id);await set('right','spread');
  for(let i=0;i<run.frames.length;i++){
   const before=await evaluate('window.paints.a||0');await set('frame',i);
   const actual=await evaluate(`({...document.getElementById('a').dataset})`);const f=run.frames[i];assert.equal(actual.run,run.id);assert.equal(Number(actual.frame),i);
   const after=await evaluate('window.paints.a||0');
   if(f.candidate){assert.equal(after-before,run.F.length+1);assert.deepEqual(JSON.parse(actual.xyz),f.P[Number(actual.vertex)]);visited++;}
   else{assert.equal(after,before);assert.equal(actual.xyz,undefined);withheld++;}
   const other=disk.runs.find(r=>r.id==='spread').frames.find(r=>Math.abs(r.q-f.q)<1e-10);
   const label=await evaluate(`document.getElementById('mb').textContent`);if(!other)assert.ok(label.includes('缺少实际帧'));
  }
 }
 report.checks.push(`${visited} candidate frames: actual canvas triangle fill count equals original F; displayed selected XYZ exactly matches exported original vertex. ${withheld} rejected frames: no geometry painted.`);
 for(const name of ['main','narrow-probe']){const r=disk.runs.find(r=>r.id===name);await set('left',name);await set('frame',0);
  for(const angle of [0,100]){await set('angle',angle);await set('radius',100);const id=Number(await evaluate(`document.getElementById('a').dataset.vertex`));assert.equal(id,angle===0?r.rim[0]:r.rim.at(-1));await set('radius',0);assert.ok(r.fixed.includes(Number(await evaluate(`document.getElementById('a').dataset.vertex`))));}
 }
 report.checks.push('Both skew domains: angular endpoints at 100% radius select exact original rim endpoints; 0% selects fixed base');await set('angle',50);await set('radius',100);
 await set('left','main');await set('right','spread');await set('frame',3);
 const original=await evaluate(`document.getElementById('a').dataset.xyz`),box=await evaluate(`(()=>{const r=document.getElementById('a').getBoundingClientRect();return{x:r.x+140,y:r.y+130};})()`);
 const before=await send('Page.captureScreenshot',{format:'png'});
 await send('Input.dispatchMouseEvent',{type:'mousePressed',...box,button:'left',clickCount:1});
 await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:box.x+75,y:box.y+25,button:'left',buttons:1});
 await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:box.x+75,y:box.y+25,button:'left',clickCount:1});
 const after=await send('Page.captureScreenshot',{format:'png'});assert.notEqual(before.data,after.data);assert.equal(await evaluate(`document.getElementById('a').dataset.xyz`),original);
 report.checks.push('Real pointer rotation changes pixels and preserves original XYZ');
 await evaluate(`document.getElementById('reset').click()`);
 const shot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});await writeFile(join(out,'desktop.png'),Buffer.from(shot.data,'base64'));
 await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});await evaluate(`window.dispatchEvent(new Event('resize'))`);
 assert.equal(await evaluate('document.documentElement.scrollWidth'),390);
 const phone=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});await writeFile(join(out,'phone.png'),Buffer.from(phone.data,'base64'));
 report.checks.push('390px viewport without horizontal overflow');
 assert.deepEqual(report.errors,[]);assert.deepEqual(report.externalRequests,[]);
 report.checks.push('No runtime exceptions or external requests');
 await writeFile(join(out,'browser.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));
}finally{
 if(ws)ws.close();
 if(chrome){const done=once(chrome,'exit');chrome.kill();await done;}
 server.closeAllConnections();await new Promise(r=>server.close(r));await rm(profile,{recursive:true,force:true});
}
