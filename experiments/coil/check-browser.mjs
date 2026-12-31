/** Node22+ / installed Chromium. Checks real GPU uploads against sealed display. */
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
await mkdir(out,{recursive:true});const profile=await mkdtemp(join(out,'.chrome-'));
const browser=arg('--browser')||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const report={schema:'folds.coil.browser/1',checks:[],errors:[],externalRequests:[]};
report.source_sha256=Object.fromEntries(await Promise.all(['experiments/coil/viewer.html','experiments/coil/data/v1/display.json','experiments/coil/check-browser.mjs'].map(async p=>[p,createHash('sha256').update(await readFile(join(root,p))).digest('hex')])));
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
 await send('Page.addScriptToEvaluateOnNewDocument',{source:`window.uploadCount=0;window.lastUploads=[];const original=WebGLRenderingContext.prototype.bufferData;WebGLRenderingContext.prototype.bufferData=function(...args){window.uploadCount++;window.lastUploads.push(Array.from(args[1]));window.lastUploads=window.lastUploads.slice(-2);return original.apply(this,args);};`});
 await send('Emulation.setDeviceMetricsOverride',{width:1200,height:950,deviceScaleFactor:1,mobile:false});
 await send('Page.navigate',{url:origin+'/experiments/coil/viewer.html'});
 for(let i=0;i<100;i++){if(await evaluate(`typeof data!=='undefined'&&Boolean(data)`))break;await new Promise(r=>setTimeout(r,50));}
 const disk=JSON.parse(await readFile(join(root,'experiments/coil/data/v1/display.json'),'utf8'));
 assert.deepEqual(await evaluate('Object.keys(data.cases)'),Object.keys(disk.cases));
 const checkProjection=async()=>{const bound=await evaluate(`(()=>{const r=gl.getUniform(program,gl.getUniformLocation(program,'rotation')),c=gl.getUniform(program,gl.getUniformLocation(program,'center')),s=gl.getUniform(program,gl.getUniformLocation(program,'scale')),v=window.lastUploads[0];let bound=0;for(let i=0;i<v.length;i+=6){const p=[v[i]-c[0],v[i+1]-c[1],v[i+2]-c[2]];bound=Math.max(bound,Math.abs(s[0]*(r[0]*p[0]+r[3]*p[1]+r[6]*p[2])),Math.abs(s[1]*(r[1]*p[0]+r[4]*p[1]+r[7]*p[2])),Math.abs(.5*(r[2]*p[0]+r[5]*p[1]+r[8]*p[2])));}return bound;})()`);assert.ok(bound<1,`GPU vertex outside default camera: ${bound}`);};
 for(const [name,c]of Object.entries(disk.cases))for(let index=0;index<c.frames.length;index++){
  const camera=await evaluate('[yaw,pitch,zoom]');
  await evaluate(`choice.value=${JSON.stringify(name)};choice.onchange();`);
  const before=await evaluate('window.uploadCount');
  await evaluate(`slider.value=${index};render();`);
  assert.deepEqual(await evaluate('[yaw,pitch,zoom]'),camera);
  const frame=c.frames[index];const status=await evaluate('status.textContent');assert.ok(status.includes(`state=${frame.state}`));
  if(frame.xyz){const uploaded=await evaluate('window.lastUploads');const expected=c.F.flatMap(f=>f.flatMap(j=>frame.xyz[j].map(Math.fround)));
   assert.deepEqual(uploaded[0].filter((_,i)=>i%6<3),expected);assert.equal(await evaluate('gl.getError()'),0);await checkProjection();
  }else{assert.ok(status.includes('不展示失败几何'));assert.equal(await evaluate('window.uploadCount'),before);}
 }
 report.checks.push('Desktop default camera contains every GPU vertex of every converged frame');
 report.checks.push('Every case/frame: real WebGL triangle XYZ equal original float32-converted sealed coordinates; failed frames upload no geometry; switching preserves camera');
 await evaluate(`choice.value='skew';choice.onchange();slider.value=13;render();`);
 const before=await evaluate('[yaw,pitch]');const box=await evaluate(`(()=>{const r=canvas.getBoundingClientRect();return{x:r.x+150,y:r.y+90};})()`);
 await send('Input.dispatchMouseEvent',{type:'mousePressed',...box,button:'left',clickCount:1});
 await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:box.x+80,y:box.y+30,button:'left',buttons:1});
 await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:box.x+80,y:box.y+30,button:'left',clickCount:1});
 assert.notDeepEqual(await evaluate('[yaw,pitch]'),before);report.checks.push('Real pointer drag changes camera, not coordinates');
 await evaluate(`document.querySelector('#reset').click();`);
 const shot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});await writeFile(join(out,'desktop.png'),Buffer.from(shot.data,'base64'));
 await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});await evaluate('render()');
 assert.equal(await evaluate('document.documentElement.scrollWidth'),390);report.checks.push('390px mobile viewport has no horizontal overflow');
 await evaluate(`choice.value='aligned';choice.onchange();slider.value=0;document.querySelector('#reset').click();`);
 const clip=await evaluate(`(()=>{const r=gl.getUniform(program,gl.getUniformLocation(program,'rotation')),c=gl.getUniform(program,gl.getUniformLocation(program,'center')),s=gl.getUniform(program,gl.getUniformLocation(program,'scale'));return Math.max(...frame.xyz.flatMap(p=>[Math.abs(s[0]*(r[0]*(p[0]-c[0])+r[3]*(p[1]-c[1])+r[6]*(p[2]-c[2]))),Math.abs(s[1]*(r[1]*(p[0]-c[0])+r[4]*(p[1]-c[1])+r[7]*(p[2]-c[2])))]));})()`);assert.ok(clip<1);report.checks.push('Default mobile camera contains the whole original flat sheet');
 for(const [name,c]of Object.entries(disk.cases))for(let i=0;i<c.frames.length;i++){if(!c.frames[i].xyz)continue;await evaluate(`choice.value=${JSON.stringify(name)};choice.onchange();slider.value=${i};render();`);await checkProjection();}
 report.checks.push('Mobile default camera contains every GPU vertex of every converged frame');
 await evaluate(`choice.value='skew';choice.onchange();slider.value=13;render();`);
 const phone=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true});await writeFile(join(out,'phone.png'),Buffer.from(phone.data,'base64'));
 assert.deepEqual(report.errors,[]);assert.deepEqual(report.externalRequests,[]);report.checks.push('No runtime exceptions / external requests');
 await writeFile(join(out,'browser.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify(report));
}finally{
 if(ws)ws.close();
 if(chrome){const done=once(chrome,'exit');chrome.kill();await done;}
 server.closeAllConnections();await new Promise(r=>server.close(r));await rm(profile,{recursive:true,force:true});
}
