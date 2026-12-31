/** Real Chromium replay/interaction checks, no npm packages. Node >=22. */
import {spawn} from 'node:child_process';
import {access,mkdtemp,mkdir,readFile,writeFile,rm} from 'node:fs/promises';
import {join,resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
const repo=resolve(dirname(fileURLToPath(import.meta.url)),'../..');
const arg=name=>{const i=process.argv.indexOf(name);return i<0?undefined:process.argv[i+1];};
const out=resolve(arg('--out')||join(repo,'experiments/edge/data/v1/browser'));
let browser=arg('--browser')||process.env.BROWSER;
if(!browser)for(const p of ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome','/Applications/Chromium.app/Contents/MacOS/Chromium','/usr/bin/chromium','/usr/bin/google-chrome'])try{await access(p);browser=p;break;}catch{}
if(!browser)throw Error('Use --browser to specify installed Chrome/Chromium');
await mkdir(out,{recursive:true});const profile=await mkdtemp(join(out,'.profile-'));
let server,chrome,ws;
const report={schema:'edge.ui-check/1',checks:[],externalRequests:[],errors:[],screenshots:[]};
const waitOutput=(stream,regex)=>new Promise((resolve,reject)=>{let all='';const timer=setTimeout(()=>reject(Error('Startup timed out')),20000);stream.on('data',d=>{all+=d;const m=all.match(regex);if(m){clearTimeout(timer);resolve(m);}});stream.on('error',reject);});
const sha=b=>createHash('sha256').update(b).digest('hex');
const tracked=['experiments/edge/index.html','experiments/edge/viewer.mjs','experiments/edge/browser.mjs','experiments/edge/check-ui.mjs','experiments/ring/browser.mjs','experiments/edge/data/v1/index.json','experiments/edge/data/v1/geometry.bin'];
report.sourceSHA256=Object.fromEntries(await Promise.all(tracked.map(async n=>[n,sha(await readFile(join(repo,n)))])));
try{
 server=spawn('python3',['-u','-m','http.server','0','--bind','127.0.0.1','--directory',repo],{stdio:['ignore','pipe','ignore']});
 const port=(await waitOutput(server.stdout,/port (\d+)/))[1],origin=`http://127.0.0.1:${port}`;
 chrome=spawn(browser,['--headless=new','--no-sandbox','--no-first-run','--no-default-browser-check',`--user-data-dir=${profile}`,'--remote-debugging-port=0','about:blank'],{stdio:['ignore','ignore','pipe']});
 const endpoint=(await waitOutput(chrome.stderr,/DevTools listening on (ws:\/\/[^\s]+)/))[1];
 const pages=await(await fetch(`http://127.0.0.1:${new URL(endpoint).port}/json/list`)).json();
 ws=new WebSocket(pages.find(p=>p.type==='page').webSocketDebuggerUrl);await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});
 let seq=0;const pending=new Map();
 const send=(method,params={})=>new Promise((resolve,reject)=>{const id=++seq;pending.set(id,{resolve,reject});ws.send(JSON.stringify({id,method,params}));});
 ws.onmessage=e=>{const m=JSON.parse(e.data);if(m.id){const p=pending.get(m.id);pending.delete(m.id);m.error?p.reject(Error(JSON.stringify(m.error))):p.resolve(m.result);}
 else if(m.method==='Runtime.exceptionThrown')report.errors.push(m.params.exceptionDetails.text);
 else if(m.method==='Network.requestWillBeSent'){const u=m.params.request.url;if(/^https?:/.test(u)&&!u.startsWith(origin+'/'))report.externalRequests.push(u);}
 else if(m.method==='Fetch.requestPaused'){const u=m.params.request.url,allowed=u.startsWith(origin+'/')||u.startsWith('data:');send(allowed?'Fetch.continueRequest':'Fetch.failRequest',{requestId:m.params.requestId,...(!allowed?{errorReason:'BlockedByClient'}:{})});}};
 const evaluate=async expression=>{const r=await send('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;};
 const wait=async expression=>{for(let i=0;i<120;i++){if(await evaluate(expression))return;await new Promise(r=>setTimeout(r,50));}throw Error(`Wait failed: ${expression}`);};
 await send('Page.enable');await send('Runtime.enable');await send('Network.enable');await send('Fetch.enable',{patterns:[{urlPattern:'*'}]});
 await send('Emulation.setDeviceMetricsOverride',{width:1440,height:1000,deviceScaleFactor:1,mobile:false});
 await send('Page.navigate',{url:origin+'/experiments/edge/'});await wait('Boolean(window.edgeViewer)');
 const audit=await evaluate(`(()=>{const {map,panels}=window.edgeViewer;let count=0;for(const run of map.index.runs){const p=panels[0];p.select.value=run.id;p.select.dispatchEvent(new Event('change'));for(const s of run.frames){p.slider.value=s.frame;p.slider.dispatchEvent(new Event('input'));if(+p.root.dataset.frame!==s.frame||p.root.dataset.run!==run.id)throw Error('Frame identity');const read=JSON.parse(p.pre.textContent);if(read.frame!==s.frame||read.id!==run.id)throw Error('Readback identity');if(!p.stats.textContent.includes('g='+Number(s.g).toPrecision(6)))throw Error('Displayed load');if(!s.usable_equilibrium&&!p.status.classList.contains('bad'))throw Error('Missing invalid status');if(s.visible_k===null&&s.usable_equilibrium&&!p.status.textContent.includes('隐藏'))throw Error('Low amplitude claim');for(let j=0;j<read.outer_vertex_ids.length;j++){const id=read.outer_vertex_ids[j];for(let d=0;d<3;d++)if(read.outer_xyz[j][d]!==p.frame.positions[3*id+d])throw Error('Coordinate readback');}count++;}}return count;})()`);
 const index=JSON.parse(await readFile(join(repo,'experiments/edge/data/v1/index.json'),'utf8'));
 assert.equal(audit,index.runs.reduce((n,r)=>n+r.frames.length,0));report.checks.push(`All ${audit} actual frames: controls, load, status, material IDs and xyz readback`);
 await evaluate(`(()=>{const {panels,map}=window.edgeViewer;panels.forEach((p,i)=>{p.select.value=map.index.runs[i].id;p.select.dispatchEvent(new Event('change'));});})()`);
 const before=await evaluate(`Array.from(window.edgeViewer.panels[0].frame.positions)`);
 const rect=await evaluate(`(()=>{const r=document.querySelector('.surface').getBoundingClientRect();return{x:r.x+100,y:r.y+100};})()`);
 const canvasBefore=await evaluate(`Array.from(document.querySelectorAll('.surface'),c=>c.toDataURL())`);
 await send('Input.dispatchMouseEvent',{type:'mousePressed',x:rect.x,y:rect.y,button:'left',clickCount:1});await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:rect.x+70,y:rect.y+30,button:'left',buttons:1});await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:rect.x+70,y:rect.y+30,button:'left',clickCount:1});
 assert.deepEqual(await evaluate(`Array.from(window.edgeViewer.panels[0].frame.positions)`),before);
 const canvasAfter=await evaluate(`Array.from(document.querySelectorAll('.surface'),c=>c.toDataURL())`);for(let i=0;i<2;i++)assert.notEqual(canvasBefore[i],canvasAfter[i]);
 report.checks.push('Native drag rotates both rendered surfaces and preserves actual positions');
 await evaluate(`window.edgeViewer.panels[0].play.click()`);await wait(`window.edgeViewer.panels[0].root.dataset.frame!=='2'`);await evaluate(`window.edgeViewer.panels[0].play.click()`);
 const paused=await evaluate(`window.edgeViewer.panels[0].root.dataset.frame`);await new Promise(r=>setTimeout(r,800));assert.equal(await evaluate(`window.edgeViewer.panels[0].root.dataset.frame`),paused);
 report.checks.push('Playback visits saved frames; pause holds actual frame');
 for(const [name,width,height] of [['desktop',1440,1000],['phone',390,844]]){
  await send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:false});
  await evaluate(`dispatchEvent(new Event('resize'))`);
  assert.equal(await evaluate('document.documentElement.scrollWidth'),width);
  const shot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
  await writeFile(join(out,name+'.png'),Buffer.from(shot.data,'base64'));report.screenshots.push(name+'.png');
  report.checks.push(name+': no horizontal page overflow');
 }
 const links=await evaluate(`Array.from(document.querySelectorAll('a[href]'),a=>a.href)`);for(const link of links)assert.equal((await fetch(link)).status,200,link);
 report.checks.push('All visible documentation and selected archive links return HTTP 200');
 assert.deepEqual(report.errors,[]);assert.deepEqual(report.externalRequests,[]);
 report.checks.push('No uncaught browser errors or external HTTP requests');
 for(const n of tracked)assert.equal(sha(await readFile(join(repo,n))),report.sourceSHA256[n]);
 report.screenshotSHA256=Object.fromEntries(await Promise.all(report.screenshots.map(async n=>[n,sha(await readFile(join(out,n)))])));
 report.status='passed';report.browser=(await send('Browser.getVersion')).product;
 await writeFile(join(out,'report.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report,null,2));
}finally{
 ws?.close();
 for(const child of [chrome,server])if(child&&child.exitCode===null){const done=new Promise(r=>child.once('exit',r));child.kill('SIGTERM');const timer=setTimeout(()=>child.kill('SIGKILL'),3000);await done;clearTimeout(timer);}
 await rm(profile,{recursive:true,force:true,maxRetries:10,retryDelay:100});
}
