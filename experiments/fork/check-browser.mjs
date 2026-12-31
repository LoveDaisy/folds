/** Real local Chromium checks, intercepted draw coordinates, screenshots. Node 22+. */
import {spawn} from 'node:child_process';
import {mkdtemp,mkdir,readFile,writeFile,rm,access} from 'node:fs/promises';
import {resolve,dirname,join} from 'node:path';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
const here=dirname(fileURLToPath(import.meta.url)),repo=resolve(here,'../..');
const arg=n=>{const i=process.argv.indexOf(n);return i<0?undefined:process.argv[i+1]};
const study=arg('--study')||'v1';assert.ok(['v1','dense-step'].includes(study));
const out=resolve(arg('--out')||join(here,`data/${study}/browser`));
let browser=arg('--browser');
if(!browser)for(const candidate of ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome','/usr/bin/chromium','/usr/bin/google-chrome']){try{await access(candidate);browser=candidate;break}catch{}}
if(!browser)throw Error('--browser must name an installed Chromium executable');
await mkdir(out,{recursive:true});const profile=await mkdtemp(join(out,'.profile-'));
const waitOutput=(stream,re)=>new Promise((yes,no)=>{let s='';const timer=setTimeout(()=>no(Error('startup timeout')),20000);stream.on('data',d=>{s+=d;const m=s.match(re);if(m){clearTimeout(timer);yes(m)}})});
let chrome,server,ws;const report={schema:'fork.browser/1',checks:[],errors:[],externalRequests:[]};
try{
 server=spawn('python3',['-u','-m','http.server','0','--bind','127.0.0.1'],{cwd:repo,stdio:['ignore','pipe','pipe']});
 const port=(await waitOutput(server.stdout,/port (\d+)/))[1],origin=`http://127.0.0.1:${port}`;
 chrome=spawn(browser,['--headless=new','--no-sandbox','--no-first-run',`--user-data-dir=${profile}`,'--remote-debugging-port=0','about:blank'],{stdio:['ignore','ignore','pipe']});
 const endpoint=(await waitOutput(chrome.stderr,/DevTools listening on (ws:\/\/\S+)/))[1];
 const pages=await (await fetch(`http://127.0.0.1:${new URL(endpoint).port}/json/list`)).json();
 ws=new WebSocket(pages.find(p=>p.type==='page').webSocketDebuggerUrl);await new Promise((yes,no)=>{ws.onopen=yes;ws.onerror=no});
 let seq=0;const pending=new Map();
 const send=(method,params={})=>new Promise((yes,no)=>{const id=++seq;pending.set(id,{yes,no});ws.send(JSON.stringify({id,method,params}))});
 ws.onmessage=e=>{const m=JSON.parse(e.data);if(m.id){const p=pending.get(m.id);pending.delete(m.id);m.error?p.no(Error(JSON.stringify(m.error))):p.yes(m.result)}else if(m.method==='Runtime.exceptionThrown')report.errors.push(m.params.exceptionDetails.text);else if(m.method==='Network.requestWillBeSent'){const u=m.params.request.url;if(/^https?:/.test(u)&&!u.startsWith(origin))report.externalRequests.push(u)}};
 const evaluate=async expression=>{const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value};
 await send('Runtime.enable');await send('Network.enable');await send('Page.enable');
 // Observe actual Canvas draw calls, independently of the renderer's dataset.
 await send('Page.addScriptToEvaluateOnNewDocument',{source:`(()=>{const p=CanvasRenderingContext2D.prototype;for(const method of ['clearRect','beginPath','moveTo','lineTo','stroke','fill']){const original=p[method];p[method]=function(...args){if(this.canvas.classList.contains('surface')){if(method==='clearRect'){this.canvas._rings=[];this.canvas._fills=0}else if(method==='fill')this.canvas._fills=(this.canvas._fills||0)+1;else if(method==='beginPath')this._path=[];else if(method==='moveTo'||method==='lineTo')(this._path??=[]).push(args);else if(method==='stroke'&&Math.abs(this.lineWidth-1.3)<1e-6){(this.canvas._rings??=[]).push(this._path);this.canvas._rings=this.canvas._rings.slice(-2)}}return original.apply(this,args)}}})()`});
 await send('Emulation.setDeviceMetricsOverride',{width:1280,height:1000,deviceScaleFactor:1,mobile:false});
 await send('Page.navigate',{url:origin+'/experiments/fork/viewer.html?study='+study});
 for(let tries=0;tries<160;tries++){if(await evaluate('Boolean(window.forkEvidence)'))break;if(tries===159)throw Error('viewer timeout');await new Promise(r=>setTimeout(r,100))}
 const index=JSON.parse(await readFile(join(here,`data/${study}/index.json`),'utf8')),bytes=await readFile(join(here,`data/${study}/geometry.bin`));
 const checkFrame=async i=>{
  await evaluate(`(()=>{const slider=document.querySelector('#frame');slider.value=${i};slider.dispatchEvent(new Event('input'))})()`);
  const drawn=await evaluate(`Array.from(document.querySelectorAll('.pane'),p=>{const c=p.querySelector('.surface');return{arm:p.dataset.arm,frame:c.dataset.frame,scale:Number(c.dataset.scale),camera:JSON.parse(c.dataset.camera),width:c.clientWidth,height:c.clientHeight,rings:c._rings,fills:c._fills,metrics:p.querySelector('.metrics').textContent}})`);
  assert.equal(drawn[0].scale,drawn[1].scale);assert.deepEqual(drawn[0].camera,drawn[1].camera);
  for(const pane of drawn){const entry=index.runs[pane.arm],f=entry.frames[i];if(!f.candidate){assert.equal(pane.fills,0,'excluded frame must draw no surface triangles');assert.deepEqual(pane.rings,[]);continue}assert.equal(pane.fills,entry.faces.length);assert.equal(Number(pane.frame),i);const [yaw,elev]=pane.camera;
   for(const [ri,row]of [f.inner_index,f.radial.length-1].entries()){
    const ids=f.radial[row].vertex_ids;assert.equal(pane.rings[ri].length,ids.length);
    for(const [j,id]of ids.entries()){
     const offset=(entry.offset_float64+i*entry.vertices*3+id*3)*8;
     const x=bytes.readDoubleLE(offset),y=bytes.readDoubleLE(offset+8),z=bytes.readDoubleLE(offset+16);
     // Explicit orthographic camera rows, independent of viewer code path.
     const right=-Math.sin(yaw)*x+Math.cos(yaw)*y;
     const up=-Math.sin(elev)*Math.cos(yaw)*x-Math.sin(elev)*Math.sin(yaw)*y+Math.cos(elev)*z;
     const expected=[pane.width/2+pane.scale*right,pane.height/2-pane.scale*up];
     assert.ok(Math.abs(pane.rings[ri][j][0]-expected[0])<1e-9&&Math.abs(pane.rings[ri][j][1]-expected[1])<1e-9,'drawn ring must use original xyz with equal xyz scale');
    }
   }
   assert.ok(pane.metrics.includes(String(f.radial.at(-1).local_maxima['0.005'].count)));
  }
  report.checks.push(`paired actual frame ${i}, q=${index.pairs[i].q}: both material circles / shared scale-camera`);
 };
 for(let i=0;i<index.pairs.length;i++)await checkFrame(i);
 await evaluate("document.querySelector('#toggle').click()");
 for(const arm of ['edge','broad']){
  await evaluate(`(()=>{const e=document.querySelector('#arm');e.value='${arm}';e.dispatchEvent(new Event('change'))})()`);
  assert.deepEqual(await evaluate("Array.from(document.querySelectorAll('.pane:not(.hide)'),p=>p.dataset.arm)"),[arm]);
 }
 report.checks.push('single-surface arm switching');
 const screenshot=async name=>{const {data}=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});await writeFile(join(out,name),Buffer.from(data,'base64'))};
 await evaluate("document.querySelector('#compare').click()");await screenshot('desktop.png');
 await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
 await evaluate('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
 assert.ok(await evaluate('document.documentElement.scrollWidth<=innerWidth'));await screenshot('mobile.png');
 report.checks.push('desktop/mobile layout and screenshots');assert.deepEqual(report.errors,[]);assert.deepEqual(report.externalRequests,[]);
 report.status='passed';report.source_sha256={};for(const file of ['viewer.html','check-browser.mjs',`data/${study}/index.json`,`data/${study}/geometry.bin`])report.source_sha256[file]=createHash('sha256').update(await readFile(join(here,file))).digest('hex');
 await writeFile(join(out,'report.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({status:'passed',checks:report.checks.length}));
}finally{ws?.close();for(const p of [chrome,server])if(p&&p.exitCode===null){p.kill('SIGTERM');await new Promise(r=>{p.once('exit',r);setTimeout(r,5000)})}await rm(profile,{recursive:true,force:true})}
