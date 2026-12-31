/** Real Chrome, no npm. Creates and closes only its own server/browser. */
import {spawn,execFileSync} from 'node:child_process';
import {mkdir,mkdtemp,readFile,writeFile,rm,access,readdir} from 'node:fs/promises';
import {resolve,dirname,join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import {checkEntries} from '../check-entry-browser.mjs';
import {isGrowColdResource} from './check-cold-resources.mjs';
const here=dirname(fileURLToPath(import.meta.url)),root=resolve(here,'../..');
const arg=n=>{const i=process.argv.indexOf(n);return i<0?null:process.argv[i+1];};
assert.ok(arg('--out'),'Supply --out for persistent screenshots/report (temporary profile is removed).');
const out=resolve(arg('--out'));await mkdir(out,{recursive:true});
let browser=arg('--browser');if(!browser)for(const p of ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome','/Applications/Chromium.app/Contents/MacOS/Chromium','/usr/bin/chromium','/usr/bin/google-chrome'])try{await access(p);browser=p;break;}catch{}
assert.ok(browser,'Supply an installed Chrome executable with --browser.');
const sha=b=>createHash('sha256').update(b).digest('hex');
const sources=Object.fromEntries(await Promise.all((await readdir(here)).filter(n=>/\.(mjs|css|html|py)$/.test(n)).map(async n=>[n,sha(await readFile(join(here,n)))])));
for(const path of ['explore.py','web/index.html','web/style.css','web/check-entry-browser.mjs'])sources['../../'+path]=sha(await readFile(join(root,path)));
const markerOnly=process.argv.includes('--marker-only');
// Independent expected geometry comes directly from NPZ, never the new derivative.
const oracle=JSON.parse(execFileSync('uv',['run','--locked','python','-c',String.raw`
import numpy as np,json,sys
marker_only=sys.argv[1]=='marker'
from scipy.signal import find_peaks
old=np.load('experiments/overfold/data/v3/narrow/history.npz');anchor=old['X'][old['F'][[4798,4799]]].mean(axis=(0,1))
out=[]
for scene,cases in [('frond',['main','spread']),('coil',['aligned','tilted_deep','skew','skew_backward'])]:
 if marker_only:continue
 for case in cases:
  p=f'experiments/{scene}/data/v1/{case}/';a=np.load(p+'history.npz');h=json.load(open(p+'history.json'));c=json.load(open(p+'config.json'))
  audit=json.load(open(p+'audit.json')) if scene=='coil' else None
  for fi,f in enumerate(h['frames']):
   if scene=='frond' and f['q'] not in [0,.04,.06,.09]:continue
   if not (f['candidate'] if scene=='frond' else f['force_converged']):continue
   out.append(dict(scene=scene,case=case,frame=fi,value=f['q'] if scene=='frond' else f['curvature'],state=fi if scene=='frond' else f['state'],P=(a['P'][fi] if scene=='frond' else a['states'][f['state']]).ravel().tolist(),X=np.c_[a['X'],np.zeros(len(a['X']))].ravel().tolist(),F=a['F'].ravel().tolist(),fixed=a['fixed'].tolist() if scene=='frond' else [0,c['sheet']['ny']+1,c['sheet']['ny']+2],lam=a['lam'][fi].tolist() if scene=='frond' else [1.]*len(a['F']),force=f['solver']['free_gradient_inf'] if scene=='frond' else f['free_gradient_inf'],geometry=f['geometry'] if scene=='frond' else audit['frames'][fi]['geometry'],contact=None if scene=='frond' else f['contact'],angle=None if scene=='frond' else c['sheet']['angle']))
for scene,cases in [('overfold',['narrow','spread','relinked','refined']),('fork',['edge','broad'])]:
 if marker_only and scene!='overfold':continue
 for case in cases:
  p='experiments/refinement/data/v1/narrow/' if case=='refined' else f'experiments/{scene}/data/'+('v3/'+case if scene=='overfold' else 'v1/runs/'+case)+'/'
  a=np.load(p+'history.npz');h=json.load(open(p+'history.json'));audit=json.load(open(p+'audit.json')) if scene=='overfold' else None
  for fi,f in enumerate(h['frames']):
   if marker_only and fi not in [0,3,7]:continue
   out.append(dict(scene=scene,case=case,frame=fi,value=f['q'] if scene=='overfold' else f['load'],state=f.get('state',fi),P=a['P'][fi].ravel().tolist(),X=np.c_[a['X'],np.zeros(len(a['X']))].ravel().tolist(),F=a['F'].ravel().tolist(),fixed=a['fixed'].tolist(),lam=a['lam' if scene=='overfold' else 'face_lambda'][fi].tolist(),force=f['solver']['free_gradient_inf'],geometry=audit['frames'][fi] if scene=='overfold' else f['geometry'],contact=None,angle=None,trace=(a['boundary_outer'][109:157].tolist() if scene=='fork' else []),peakVertices=(([len(a['X'])-192+i for i in ([133] if case=='broad' or fi==2 else {3:[119,129,140,154],4:[119,130,140,154],5:[119,130,141,154]}.get(fi,[]))]) if scene=='fork' and fi>=2 else [])))
   P=a['P'][fi];F=a['F']
   if scene=='overfold':
    if case in ['narrow','refined']:
     centers=a['X'][F].mean(1);marked=np.flatnonzero(np.linalg.norm(centers-anchor,axis=1)<.06).tolist();edges={};pairs=[]
     for face,t in enumerate(F):
      for u,v in zip(t,np.roll(t,-1)):
       edge=tuple(sorted((int(u),int(v))))
       if edge in edges:pairs.append((edges[edge],face))
       else:edges[edge]=face
     pairs=np.array([p for p in pairs if np.linalg.norm(centers[list(p)].mean(0)-anchor)<.06])
     N=np.cross(P[F[:,1]]-P[F[:,0]],P[F[:,2]]-P[F[:,0]]);N/=np.linalg.norm(N,axis=1)[:,None]
     local=float(np.degrees(np.arccos(np.clip((N[pairs[:,0]]*N[pairs[:,1]]).sum(1),-1,1))).max())
     ids=np.unique(F[marked+audit['frames'][-1]['max_angle_pair']]).tolist()
     out[-1].update(marked=marked,localMax=local,detailVertices=ids)
    out[-1]['downFaces']=int((np.cross(P[F[:,1]]-P[F[:,0]],P[F[:,2]]-P[F[:,0]])[:,2]<0).sum())
   else:
    outer=a['boundary_outer'];z=P[outer,2];n=len(z)
    peaks,_=find_peaks(np.tile(z,3),prominence=.005);peaks=peaks[(peaks>=n)&(peaks<2*n)]-n
    rms=float(np.std(z));threshold=h['config'].get('visibility_threshold',1e-3)
    out[-1].update(tracePeakCount=int(((peaks>=109)&(peaks<157)).sum()),rimRms=rms,visibleK=int(np.abs(np.fft.rfft(z-z.mean()))[1:].argmax()+1) if rms>=threshold else None,visibilityThreshold=threshold,focusVertices=np.flatnonzero(np.isin(a['material_angles'],a['material_angles'][outer[109:157]])&(np.linalg.norm(a['X'],axis=1)>.72)).tolist())
print(json.dumps(out))
`,markerOnly?'marker':'full'],{cwd:root,maxBuffer:128*1024*1024,env:{...process.env,OPENBLAS_NUM_THREADS:'1',OMP_NUM_THREADS:'1'}}).toString());
const report={schema:'folds.grow.browser/1',mode:markerOnly?'marker-probe':process.argv.includes('--resolution-only')?'resolution-probe':process.argv.includes('--growth-only')?'growth-probe':'full',testedAt:new Date().toISOString(),revision:arg('--revision'),environment:{node:process.version,platform:process.platform,arch:process.arch},sources,checks:[],screenshots:{},externalRequests:[],consoleErrors:[],cold:null};
const profile=await mkdtemp(join(out,'.chrome-'));
let server,chrome,ws,send,origin,held=[],failureMode=null,baselineRef=null;
const baselineAssets=new Map();
function waitOutput(stream,re){return new Promise((resolve,reject)=>{let text='';const timer=setTimeout(()=>reject(Error('startup timeout')),20000);stream.on('data',v=>{text+=v;const match=text.match(re);if(match){clearTimeout(timer);resolve(match);}});});}
const gpuProbe=String.raw`(()=>{
if(location.pathname!=='/web/grow/')return;
window.__gpu={draws:[],errors:[]};const p=WebGLRenderingContext.prototype,locations=new WeakMap(),named={};let buffer=null,uniforms={};
const oldloc=p.getUniformLocation;p.getUniformLocation=function(program,name){const loc=oldloc.call(this,program,name);if(loc){locations.set(loc,name);named[name]=loc;}return loc;};
for(const key of ['uniform1i','uniform1f','uniform2f','uniform3fv','uniformMatrix3fv']){const original=p[key];p[key]=function(loc,...values){uniforms[locations.get(loc)]=values.map(v=>ArrayBuffer.isView(v)?Array.from(v):v);return original.call(this,loc,...values);};}
const oldBuffer=p.bufferData;p.bufferData=function(target,data,usage){const result=oldBuffer.call(this,target,data,usage);if(target===this.ARRAY_BUFFER&&ArrayBuffer.isView(data))buffer=Array.from(data);return result;};
const oldClear=p.clear;p.clear=function(mask){if(mask&this.COLOR_BUFFER_BIT)window.__gpu.draws=[];return oldClear.call(this,mask);};
const oldDraw=p.drawArrays;p.drawArrays=function(mode,first,count){const result=oldDraw.call(this,mode,first,count);window.__gpu.draws.push({mode,first,count,data:buffer,uniforms:structuredClone(uniforms),viewport:Array.from(this.getParameter(this.VIEWPORT)),depthTest:this.isEnabled(this.DEPTH_TEST),projection:Object.fromEntries(['view','center','extent'].map(n=>[n,Array.from(this.getUniform(this.getParameter(this.CURRENT_PROGRAM),named[n]))]))});const e=this.getError();if(e)window.__gpu.errors.push(e);return result;};
})();`;
try{
  server=spawn('python3',[join(root,'explore.py'),'--no-open','--port','0'],{cwd:root,stdio:['ignore','pipe','ignore']});
  const url=(await waitOutput(server.stdout,/作品入口：(http:\/\/127\.0\.0\.1:\d+\/web\/grow\/)\r?\n/))[1];origin=new URL(url).origin;
  assert.equal(new URL(url).pathname,'/web/grow/');report.entryURL=url;
  chrome=spawn(browser,['--headless=new','--no-sandbox','--use-angle=swiftshader','--enable-unsafe-swiftshader','--no-first-run','--no-default-browser-check',`--user-data-dir=${profile}`,'--remote-debugging-port=0','about:blank'],{stdio:['ignore','ignore','pipe']});
  const endpoint=(await waitOutput(chrome.stderr,/DevTools listening on (ws:\/\/\S+)/))[1];
  const debugBase=`http://127.0.0.1:${new URL(endpoint).port}`;
  const attach=async wsURL=>{
ws=new WebSocket(wsURL);await new Promise((r,j)=>{ws.onopen=r;ws.onerror=j;});
  let seq=0;const pending=new Map();send=(method,params={})=>new Promise((r,j)=>{const id=++seq;const deadline=setTimeout(()=>{pending.delete(id);j(Error('CDP timeout: '+method));},30000);pending.set(id,{r:v=>{clearTimeout(deadline);r(v);},j:e=>{clearTimeout(deadline);j(e);}});ws.send(JSON.stringify({id,method,params}));});
  ws.onmessage=event=>{const m=JSON.parse(event.data);if(m.id){const p=pending.get(m.id);pending.delete(m.id);if(m.error)p?.j(Error(JSON.stringify(m.error)));else p?.r(m.result);return;}
    if(m.method==='Runtime.exceptionThrown')report.consoleErrors.push(m.params.exceptionDetails);
    if(m.method==='Network.requestWillBeSent'){const u=m.params.request.url;if(/^https?:/.test(u)&&!u.startsWith(origin+'/'))report.externalRequests.push(u);}
    if(m.method==='Fetch.requestPaused'){
      const p=m.params,u=p.request.url;
      if(!u.startsWith(origin+'/')&&!u.startsWith('data:')){send('Fetch.failRequest',{requestId:p.requestId,errorReason:'BlockedByClient'});return;}
      if(baselineRef&&new URL(u).pathname.startsWith('/web/grow/')){
        const path=new URL(u).pathname.replace('/web/grow/','')||'index.html',key=baselineRef+':web/grow/'+path;
        if(!baselineAssets.has(key))baselineAssets.set(key,execFileSync('git',['show',key],{cwd:root,maxBuffer:4*1024*1024}));
        const type=path.endsWith('.mjs')?'text/javascript':path.endsWith('.css')?'text/css':path.endsWith('.html')?'text/html':path.endsWith('.json')?'application/json':'application/octet-stream';
        send('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:200,responseHeaders:[{name:'Content-Type',value:type}],body:baselineAssets.get(key).toString('base64')});return;
      }
      if(failureMode==='hold'&&/(?:frond-main|overfold-narrow|overfold-refined|fork-edge)-f1\.bin$/.test(u)){held.push(p.requestId);return;}
      if(failureMode==='404'&&/(?:frond-main|overfold-narrow|overfold-refined|fork-edge)-f1\.bin$/.test(u)){send('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:404,body:''});return;}
      if(failureMode==='wrong'&&/(?:frond-main|overfold-narrow|overfold-refined|fork-edge)-f1\.bin$/.test(u)){readFile(join(here,'data/frond-main-f2.bin')).then(b=>send('Fetch.fulfillRequest',{requestId:p.requestId,responseCode:200,body:b.toString('base64')}));return;}
      send('Fetch.continueRequest',{requestId:p.requestId});
    }
  };
  await send('Page.enable');await send('Runtime.enable');await send('Network.enable');await send('Network.setCacheDisabled',{cacheDisabled:true});await send('Fetch.enable',{patterns:[{urlPattern:'*'}]});await send('Page.addScriptToEvaluateOnNewDocument',{source:gpuProbe});
    await send('Page.bringToFront');
  };
  const pages=await(await fetch(debugBase+'/json/list')).json();await attach(pages.find(p=>p.type==='page').webSocketDebuggerUrl);
  const freshTarget=async()=>{const old=(await send('Target.getTargetInfo')).targetInfo.targetId;const {targetId}=await send('Target.createTarget',{url:'about:blank'});ws.close();const list=await(await fetch(debugBase+'/json/list')).json();await attach(list.find(p=>p.id===targetId).webSocketDebuggerUrl);await send('Target.closeTarget',{targetId:old});};
  const evaluate=async expression=>{const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(JSON.stringify(r.exceptionDetails));return r.result.value;};
  const waitFor=async expression=>{for(let i=0;i<200;i++){if(await evaluate(expression))return;await new Promise(r=>setTimeout(r,40));}throw Error('timeout: '+expression);};
  const viewport=async(w,h,touch=false)=>{await send('Emulation.setTouchEmulationEnabled',{enabled:false});await send('Emulation.resetPageScaleFactor');await send('Emulation.setDeviceMetricsOverride',{width:w,height:h,deviceScaleFactor:1,mobile:touch});await send('Emulation.setTouchEmulationEnabled',{enabled:touch,maxTouchPoints:5});};
  const snap=()=>evaluate('window.grow.snapshot()');
  const ready=()=>waitFor('window.grow?.snapshot().ready');
  // Test-owned intent, never inferred from returned records or app snapshot.
  let expectedTarget;
  const expectHash=hash=>{const p=new URLSearchParams(hash),scene=p.get('scene')||(p.has('frame')||p.has('arm')?'frond':'overfold'),pair=p.get('pair')==='mesh'?'mesh':scene==='overfold'&&p.get('pair')==='resolution'?'resolution':'direction';return {scene,pair,arm:p.get('arm')==='b'?'b':'a',frame:Number(p.get('frame')??(scene==='frond'?3:scene==='overfold'?7:scene==='fork'?5:pair==='mesh'?13:9)),compare:p.get('compare')==='1',input:p.get('input')||'shape',contact:p.get('contact')!=='0',...(['overfold','fork'].includes(scene)?{trace:p.get('trace')==='1'}:{})};};
  let projectionLock=null;
  const beginProjectionSequence=()=>{projectionLock=new Map();};
  let navigation=0;const go=async hash=>{projectionLock=null;expectedTarget=expectHash(hash);await send('Page.navigate',{url:url+'?check='+(++navigation)+'#'+hash});await ready();};
  const click=async id=>{if(['reset','zoom-in','zoom-out','frame-view','detail-view'].includes(id))projectionLock=null;if(id==='trace')expectedTarget.trace=!expectedTarget.trace;if(id==='compare')expectedTarget.compare=!expectedTarget.compare;if(id==='contact'){expectedTarget.contact=!expectedTarget.contact;if(!expectedTarget.contact&&expectedTarget.input==='field')expectedTarget.input='shape';}await evaluate(`document.getElementById(${JSON.stringify(id)}).click()`);};
  const choose=async(id,value,event='change')=>{if(id==='load')expectedTarget.frame=Number(value);if(id==='condition')expectedTarget.arm=value;if(id==='pair'){expectedTarget.pair=value;expectedTarget.arm='a';expectedTarget.frame=expectedTarget.scene==='overfold'?7:value==='mesh'?13:9;}if(id==='input'){expectedTarget.input=value;if(expectedTarget.scene==='coil'&&value==='field')expectedTarget.contact=true;}await evaluate(`(()=>{const e=document.getElementById(${JSON.stringify(id)});e.value=${JSON.stringify(String(value))};e.dispatchEvent(new Event(${JSON.stringify(event)},{bubbles:true}));})()`);await ready();};
  const screenshot=async name=>{await evaluate('document.fonts.ready');const r=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});const b=Buffer.from(r.data,'base64');await writeFile(join(out,name),b);report.screenshots[name]=sha(b);};
  report.projections=[];
  const project=(d,p)=>{const {view:m,center:c,extent:e}=d.projection,v=d.viewport;return [0,1].map(axis=>v[axis]+v[axis+2]*(1+p.reduce((sum,x,k)=>sum+m[3*k+axis]*(Math.fround(x)-c[k]),0)/e[axis])/2);};
  const auditGPU=async want=>{
    assert.ok(want,'an external requested target is required');
    const s=await snap(),probe=await evaluate('window.__gpu');assert.ok(s.ready);
    assert.deepEqual([s.state.scene,s.state.pair,s.state.variant,s.state.step,s.state.compare,s.state.input,s.state.contact],[want.scene,want.pair,want.arm,want.frame,want.compare,want.input,want.contact],'requested controls');
    const key=JSON.stringify([want.scene,want.pair,want.arm,want.frame,want.compare,want.input,want.contact,...(['overfold','fork'].includes(want.scene)?[Boolean(want.trace)]:[])]);assert.equal(s.drawnKey,key);assert.equal(s.target,key);assert.deepEqual(probe.errors,[]);
    const all=want.scene==='overfold'?(want.pair==='resolution'?['narrow','refined']:want.pair==='mesh'?['narrow','relinked']:['narrow','spread']):want.scene==='fork'?['edge','broad']:want.scene==='frond'?['main','spread']:want.pair==='mesh'?['skew','skew_backward']:['aligned','tilted_deep'],selected=want.compare?all:[all[want.arm==='a'?0:1]],value=want.scene==='frond'?[0,.04,.06,.09][want.frame]:want.scene==='overfold'?[0,.04,.06,.09,.12,.16,.2,.24][want.frame]:want.scene==='fork'?[0,.04,.06,.08,.1,.12][want.frame]:want.frame;
    const expected=selected.map((c,slot)=>({slot,scene:want.scene,case:c,frame:want.frame,value,source:oracle.find(o=>o.scene===want.scene&&o.case===c&&o.value===value)}));
    const names={refined:'窄边 · 144×42',narrow:'集中到窄边',relinked:'窄边 · 换连边',edge:'集中到窄边',broad:'继续给宽带',main:'窄自由边',spread:'仍在宽带',aligned:'沿长轴',tilted_deep:'倾斜 +0.45',skew:'原连边',skew_backward:'反向连边'};
    const ui=await evaluate(`({labels:['label-a','label-b'].map(id=>{const e=document.getElementById(id);return {text:e.textContent,hidden:e.hidden};}),missing:['missing-a','missing-b'].map(id=>{const e=document.getElementById(id);return {text:e.textContent,hidden:e.hidden};}),load:document.getElementById('load-label').textContent,arm:document.getElementById('condition').value})`);
    assert.equal(ui.arm,want.arm);assert.equal(ui.load,want.scene!=='coil'?'目标面积 +'+Math.round(value*100)+'%':`曲率 κ = ${value}`);assert.equal(s.frames.length,expected.length);
    for(const e of expected){const f=s.frames[e.slot],missing=!e.source;assert.equal(Boolean(f.missing),missing,'requested availability');const r=missing?f:f.rec;assert.deepEqual([r.scene,r.case,r.value],[e.scene,e.case,e.value],'requested slot identity');if(!missing)assert.equal(r.frame,e.frame);assert.equal(ui.labels[e.slot].hidden,false);assert.equal(ui.labels[e.slot].text,(want.scene==='overfold'&&want.pair==='resolution'&&e.case==='narrow'?'窄边 · 96×28':names[e.case])+(want.compare?' · 同相机 / 同尺度':''));assert.equal(ui.missing[e.slot].hidden,!missing);if(missing)assert.ok(ui.missing[e.slot].text.includes(`κ = ${value} 未保存`));}
    if(!want.compare)assert.equal(ui.labels[1].hidden,true);
    const triangles=probe.draws.filter(d=>d.mode===4),visible=expected.filter(e=>e.source);assert.equal(triangles.length,visible.length);assert.equal(s.uploads.length,visible.length);
    for(let i=0;i<visible.length;i++){
      const e=visible[i],f=s.frames[e.slot],r=f.rec,o=e.source;assert.equal(r.value,o.value);assert.equal(r.state,o.state);assert.equal(r.force,o.force);assert.deepEqual(r.geometry,o.geometry);if(o.contact)assert.deepEqual(r.contact,o.contact);assert.deepEqual(f.positions,o.P);assert.deepEqual(f.faces,o.F);assert.deepEqual(f.flat,o.X);assert.deepEqual(f.lambda,o.lam);assert.deepEqual(f.fixed,o.fixed);
      assert.deepEqual(['slot','scene','case','frame','value'].map(k=>s.uploads[i][k]),['slot','scene','case','frame','value'].map(k=>e[k]),'requested draw receipt');
      const detail=want.scene==='overfold'&&want.pair==='resolution',draw=triangles[i],p=s.state.input==='material'?o.X:o.P,active=new Set(detail?o.marked:o.contact?o.geometry.active.flatMap(p=>p.face_pair):[]);assert.equal(draw.count,o.F.length,'requested GPU topology size');
      assert.equal(Number(draw.uniforms.detailFieldOn[0]),detail&&want.input!=='shape'?1:0);assert.equal(draw.depthTest,true);
      assert.equal(Number(draw.uniforms.fieldOn[0]),r.scene!=='coil'&&s.state.input!=='shape'?1:0);
      assert.equal(draw.uniforms.fieldMax[0],Math.max(...oracle.filter(o=>o.scene===(['overfold','fork'].includes(want.scene)?want.scene:'frond')).map(o=>Math.max(...o.lam))));
      if(s.state.camera.zoom<=1&&!s.state.camera.focus){const mat=draw.uniforms.view[1],center=draw.uniforms.center[0],ext=draw.uniforms.extent;for(let j=0;j<p.length;j+=3)for(let axis=0;axis<2;axis++){let v=0;for(let k=0;k<3;k++)v+=mat[3*k+axis]*(p[j+k]-center[k]);assert.ok(Math.abs(v/ext[axis])<=1.00001,'complete default framing');}}
      for(let j=0;j<o.F.length;j++){for(let c=0;c<3;c++)assert.equal(draw.data[j*8+c],Math.fround(p[3*o.F[j]+c]),`${r.case}/f${r.frame} GPU vertex ${j}/${c}`);assert.equal(draw.data[j*8+6],Math.fround(o.lam[Math.floor(j/3)]));assert.equal(draw.data[j*8+7],active.has(Math.floor(j/3))?1:0);}
      const fixedDraw=probe.draws.filter(d=>d.mode===0&&d.uniforms.mode?.[0]===3)[i];assert.equal(fixedDraw.count,o.fixed.length);for(let j=0;j<o.fixed.length;j++)assert.deepEqual(fixedDraw.data.slice(j*8,j*8+3),p.slice(o.fixed[j]*3,o.fixed[j]*3+3).map(Math.fround));
      if(o.contact&&s.state.input==='material'){
        const arrow=probe.draws.filter(d=>d.mode===1&&d.uniforms.mode?.[0]===2)[i];assert.ok(arrow);assert.equal(arrow.count,8);
        const xs=o.X.filter((_,j)=>j%3===0),ys=o.X.filter((_,j)=>j%3===1),box=[Math.min(...xs),Math.max(...xs),Math.min(...ys),Math.max(...ys)];
        for(let j=0;j<4;j++){
          const a=arrow.data.slice(j*16,j*16+3),b=arrow.data.slice(j*16+8,j*16+11);
          for(const p of [a,b]){assert.ok(p[0]>box[0]+1e-5&&p[0]<box[1]-1e-5&&p[1]>box[2]+1e-5&&p[1]<box[3]-1e-5,'direction endpoints strictly inside original material');assert.equal(p[2],0);}
          const angle=Math.atan2(b[1]-a[1],b[0]-a[0]);assert.ok(Math.abs(angle-o.angle)<1e-6,'actual material angle');assert.ok(Math.abs(Math.hypot(b[0]-a[0],b[1]-a[1])-.085)<1e-7);
        }
      }
      if(o.contact&&(s.state.contact||s.state.input==='field')&&s.state.input!=='material'){const witness=probe.draws.filter(d=>d.mode===0&&d.uniforms.mode?.[0]===4)[i];assert.ok(witness);assert.deepEqual(witness.data.filter((_,j)=>j%8<3),o.geometry.remote_minimum.xyz.flat().map(Math.fround));}
      const fixed=project(draw,o.X.slice(3*o.fixed[0],3*o.fixed[0]+3)),origin=project(draw,[0,0,0]),basis=[[1,0,0],[0,1,0],[0,0,1]].map(p=>project(draw,p)),unitScale=Math.hypot(...basis.map(p=>p[0]-origin[0]));
      assert.ok(Math.abs(unitScale/Math.hypot(...basis.map(p=>p[1]-origin[1]))-1)<1e-6,'GPU XYZ use one isotropic scale');
      const group=want.scene==='coil'?want.pair:want.scene,scope=e.slot;
      const projection={...draw.projection,viewport:draw.viewport,fixed,origin,basis,unitScale};
      if(projectionLock){if(projectionLock.has(scope))assert.deepEqual(projection,projectionLock.get(scope),'time/arm/input changed actual GPU projection or fixed point');else projectionLock.set(scope,projection);}
      report.projections.push({group,arm:e.case,frame:want.frame,input:want.input,compare:want.compare,slot:e.slot,...projection});
      assert.equal(Number(draw.uniforms.contactOn[0]),detail||(s.state.contact||s.state.input==='field')&&s.state.input!=='material'?1:0);
    }
    if(triangles.length===2){assert.deepEqual(triangles[0].uniforms.view,triangles[1].uniforms.view);assert.deepEqual(triangles[0].uniforms.center,triangles[1].uniforms.center);assert.deepEqual(triangles[0].uniforms.extent,triangles[1].uniforms.extent);assert.equal(s.uploads[0].halfHeight,s.uploads[1].halfHeight);assert.equal(s.uploads[0].rect.w,s.uploads[1].rect.w);}
    return s;
  };
  if(arg('--capture-before')){
    baselineRef=arg('--capture-before');
    for(const [w,h]of [[1440,900],[390,844],[360,844]]){await freshTarget();await viewport(w,h,w<540);await go('');await screenshot(`before-${w}-default.png`);await click('compare');await ready();await screenshot(`before-${w}-pair.png`);}
    baselineRef=null;await freshTarget();
  }
  if(!markerOnly&&!arg('--compare-baseline'))await checkEntries({url,send,evaluate,waitFor,viewport,report});
  if(arg('--compare-baseline')){
    // Separate old/new visual probe: replay real GPU projection plus rasterize a
    // fixed archive point and a .025-unit camera-right segment on a second GPU.
    const comparison={baseline:arg('--compare-baseline'),sources,testedAt:report.testedAt,screenshots:report.screenshots,records:[],rasters:[],result:'passed'};
    const raster=async(d,p)=>evaluate(`(()=>{
      const d=${JSON.stringify({projection:d.projection,viewport:d.viewport})},p=${JSON.stringify(p)},c=document.createElement('canvas');c.width=d.viewport[2];c.height=d.viewport[3];
      const g=c.getContext('webgl2',{antialias:false,preserveDrawingBuffer:true});if(!g)throw Error('raster probe requires WebGL2');
      const vs=g.createShader(g.VERTEX_SHADER);g.shaderSource(vs,'#version 300 es\\n in vec3 p;uniform mat3 view;uniform vec3 center;uniform vec2 extent;void main(){gl_Position=vec4((view*(p-center)).xy/extent,0.,1.);gl_PointSize=3.;}');g.compileShader(vs);
      const fs=g.createShader(g.FRAGMENT_SHADER);g.shaderSource(fs,'#version 300 es\\n precision highp float;uniform vec4 color;out vec4 outColor;void main(){outColor=color;}');g.compileShader(fs);
      const program=g.createProgram();g.attachShader(program,vs);g.attachShader(program,fs);g.linkProgram(program);if(!g.getProgramParameter(program,g.LINK_STATUS))throw Error(g.getProgramInfoLog(program));g.useProgram(program);
      for(const [n,v]of Object.entries(d.projection)){const loc=g.getUniformLocation(program,n);if(n==='view')g.uniformMatrix3fv(loc,false,v);if(n==='center')g.uniform3fv(loc,v);if(n==='extent')g.uniform2fv(loc,v);}
      const buffer=g.createBuffer();g.bindBuffer(g.ARRAY_BUFFER,buffer);const loc=g.getAttribLocation(program,'p');g.enableVertexAttribArray(loc);g.vertexAttribPointer(loc,3,g.FLOAT,false,0,0);g.viewport(0,0,c.width,c.height);g.clearColor(0,0,0,1);g.clear(g.COLOR_BUFFER_BIT);
      const m=d.projection.view,fixedX=p.reduce((sum,x,k)=>sum+m[3*k]*(x-d.projection.center[k]),0),sign=fixedX>0?-1:1,delta=[m[0],m[3],m[6]].map(v=>sign*v*.025),points=[p,p.map((x,k)=>x+delta[k])];
      points.forEach((p,i)=>{g.bufferData(g.ARRAY_BUFFER,new Float32Array(p),g.STATIC_DRAW);g.uniform4f(g.getUniformLocation(program,'color'),i===0?1:0,i===1?1:0,0,1);g.drawArrays(g.POINTS,0,1);});
      const pixels=new Uint8Array(c.width*c.height*4);g.readPixels(0,0,c.width,c.height,g.RGBA,g.UNSIGNED_BYTE,pixels);const result=[0,1].map(channel=>{let x=0,y=0,n=0;for(let j=0;j<pixels.length;j+=4)if(pixels[j+channel]>200){x+=(j/4)%c.width;y+=Math.floor(j/4/c.width);n++;}if(!n)throw Error('missing raster probe point');return [x/n,y/n];});g.getExtension('WEBGL_lose_context').loseContext();return result;
    })()`);
    for(const phase of ['baseline','current']){
      baselineRef=phase==='baseline'?arg('--compare-baseline'):null;
      for(const [w,h]of [[1440,900],[390,844]]){
        await freshTarget();await viewport(w,h,w===390);
        for(const [scene,pair,max]of [['frond','direction',3],['coil','direction',13],['coil','mesh',13],['overfold','direction',7],['overfold','mesh',7],['fork','direction',5]])for(const compare of [0,1]){
          await go(`scene=${scene}&pair=${pair}&frame=0&compare=${compare}`);
          for(const frame of [0,Math.floor(max/2),max]){
            await choose('load',frame,'input');const draws=(await evaluate('window.__gpu.draws')).filter(d=>d.mode===4),s=await snap();
            for(let i=0;i<draws.length;i++){
              const d=draws[i],rec=s.frames.filter(f=>!f.missing)[i].rec,slot=s.frames.findIndex(f=>f.rec?.case===rec.case),o=oracle.find(o=>o.scene===scene&&o.case===rec.case&&o.frame===frame),origin=project(d,[0,0,0]),basis=[[1,0,0],[0,1,0],[0,0,1]].map(p=>project(d,p)),fixed=project(d,o.X.slice(3*o.fixed[0],3*o.fixed[0]+3));
              const vertices=Array.from({length:o.P.length/3},(_,j)=>project(d,o.P.slice(j*3,j*3+3))),bounds=[0,1].map(k=>[Math.min(...vertices.map(p=>p[k])),Math.max(...vertices.map(p=>p[k]))]);
              comparison.records.push({phase,w,scene,pair,compare,frame,arm:rec.case,slot,unitScale:Math.hypot(...basis.map(p=>p[0]-origin[0])),center:d.projection.center,origin,fixed,viewport:d.viewport,bounds});
              const points=await raster(d,o.X.slice(3*o.fixed[0],3*o.fixed[0]+3));comparison.rasters.push({phase,w,scene,pair,compare,frame,arm:rec.case,slot,points});
            }
            await screenshot(`${phase}-${w}-${scene}-${pair}-${compare?'pair':'single'}-f${frame}.png`);
          }
        }
      }
    }
    for(const first of comparison.records.filter(r=>r.phase==='current'))for(const other of comparison.records.filter(r=>r.phase==='current'&&r.w===first.w&&r.scene===first.scene&&r.pair===first.pair&&r.compare===first.compare&&r.slot===first.slot))for(const key of ['unitScale','center','origin','fixed','viewport'])assert.deepEqual(other[key],first[key],key+' drift');
    for(const first of comparison.rasters.filter(r=>r.phase==='current'))for(const other of comparison.rasters.filter(r=>r.phase==='current'&&r.w===first.w&&r.scene===first.scene&&r.pair===first.pair&&r.compare===first.compare&&r.slot===first.slot))assert.deepEqual(other.points,first.points,'actual GPU raster fixed-point drift');
    assert.ok(comparison.records.some(r=>r.phase==='baseline'&&comparison.records.some(o=>o.phase==='baseline'&&o.w===r.w&&o.scene===r.scene&&o.pair===r.pair&&o.compare===r.compare&&o.slot===r.slot&&Math.abs(o.unitScale-r.unitScale)>10)),'old baseline must reproduce scale drift');
    for(const [name,digest]of Object.entries(sources))assert.equal(sha(await readFile(join(here,name))),digest,'source changed during framing check');assert.deepEqual(report.externalRequests,[]);assert.deepEqual(report.consoleErrors,[]);comparison.browser=(await send('Browser.getVersion')).product;await writeFile(join(out,'framing.json'),JSON.stringify(comparison,null,2)+'\n');console.log(JSON.stringify({result:comparison.result,records:comparison.records.length,rasters:comparison.rasters.length}));
  }else{
  if(!markerOnly&&!process.argv.includes('--growth-only')&&!process.argv.includes('--resolution-only')){
  await viewport(1440,900);await go('scene=frond');await auditGPU(expectedTarget);
  report.cold=await evaluate(`(()=>{const n=performance.getEntriesByType('navigation')[0],r=performance.getEntriesByType('resource').filter(r=>!r.name.startsWith('data:'));return {requests:1+r.length,decodedBytes:n.decodedBodySize+r.reduce((s,r)=>s+r.decodedBodySize,0),resources:r.map(r=>({url:r.name,file:new URL(r.name).pathname,decodedBytes:r.decodedBodySize}))};})()`);
  assert.equal(report.cold.resources.filter(r=>r.file.endsWith('.bin')&&!r.file.includes('/fit-')).length,1);assert.ok(report.cold.resources.every(r=>isGrowColdResource(r.url,origin)));assert.ok(report.cold.decodedBytes<600000);report.cold.baseline={requests:68,decodedBytes:19794359};report.checks.push('cold open: current main f3 only; current common camera hull only; no display.json, external code or speculative prefetch');
  await screenshot('desktop-frond.png');
  await click('play');await waitFor('window.grow.snapshot().ready&&window.grow.snapshot().state.step===0');assert.equal((await snap()).frames[0].rec.value,0);await waitFor('window.grow.snapshot().ready&&window.grow.snapshot().state.step===1');await click('play');const paused=(await snap()).state.step;await new Promise(r=>setTimeout(r,1300));assert.equal((await snap()).state.step,paused);await click('play');await waitFor(`window.grow.snapshot().ready&&window.grow.snapshot().state.step>${paused}`);await click('play');await ready();await click('previous');await ready();await click('next');await ready();report.checks.push('primary replay begins at exact flat frame; pause freezes, resume advances, previous/next select true frames');
  await choose('load',3,'input');await choose('condition','b');assert.equal((await snap()).frames[0].rec.case,'spread');await choose('condition','a');await click('compare');await ready();await auditGPU(expectedTarget);await screenshot('desktop-frond-compare.png');await choose('input','field');await auditGPU(expectedTarget);await screenshot('desktop-growth-field.png');await choose('input','material');await auditGPU(expectedTarget);await screenshot('desktop-material-input.png');await choose('input','shape');
  // Every delivered surface goes through the actual visible app and actual GPU draw.
  for(const o of oracle){const pair=o.case==='refined'?'resolution':o.case.startsWith('skew')||o.case==='relinked'?'mesh':'direction',arm=['spread','tilted_deep','skew_backward','relinked','broad','refined'].includes(o.case)?'b':'a',step=o.frame;await go(`scene=${o.scene}&pair=${pair}&arm=${arm}&frame=${step}`);await auditGPU({scene:o.scene,pair,arm,frame:step,compare:false,input:'shape',contact:true});}
  console.log('archive/GPU: all '+oracle.length+' actual frames passed');
  report.checks.push(`all ${oracle.length} display frames: raw NPZ XYZ, topology, material coords, fixture, lambda/response positions, both gaps, force, identity -> actual bufferData / drawArrays; no GL errors`);
  await go('scene=coil&frame=9&compare=1');let s=await auditGPU(expectedTarget);assert.deepEqual(s.frames.map(f=>f.rec.contact.active_pairs),[4,0]);await screenshot('desktop-direction-k9.png');await choose('load',11,'input');s=await auditGPU(expectedTarget);assert.ok(s.frames[0].missing);assert.ok(s.frames[1].rec.contact.active_pairs>0);assert.equal(s.uploads.length,1);await screenshot('desktop-direction-k11-missing.png');
  await choose('pair','mesh');s=await auditGPU(expectedTarget);assert.deepEqual(s.frames.map(f=>f.rec.contact.active_pairs),[12,3]);await screenshot('desktop-mesh-k13.png');await click('contact');await ready();await auditGPU(expectedTarget);await choose('input','field');assert.equal((await snap()).state.contact,true);await click('contact');await ready();assert.equal((await snap()).state.contact,false);assert.equal((await snap()).state.input,'shape');await auditGPU(expectedTarget);await choose('input','material');await auditGPU(expectedTarget);await screenshot('desktop-curvature-input.png');report.checks.push('k9 direction 4/0; k11 tilted meets and aligned stays empty; k13 topology 12/3; material directions and contact toggle');
  // Every direction, in both preference states, must have strictly interior segments.
  for(const [pair,arm] of [['direction','a'],['direction','b'],['mesh','a'],['mesh','b']])for(const contact of [0,1]){
    await go(`scene=coil&pair=${pair}&arm=${arm}&frame=0&input=material&contact=${contact}`);await auditGPU(expectedTarget);
    assert.equal(await evaluate(`document.querySelector('#contact-label').hidden&&document.querySelector('#contact').disabled`),true);
    await choose('input','shape');assert.equal((await snap()).state.contact,Boolean(contact));assert.equal(await evaluate(`document.querySelector('#contact-label').hidden||document.querySelector('#contact').disabled`),false);await auditGPU(expectedTarget);
  }
  report.checks.push('all four curvature segments strictly inside original material at actual alpha; flat mode hides/disables contact control and preserves both preferences on return and direct links');
  // Direct-link restoration includes visual inputs and orbit/zoom.
  const link='scene=frond&frame=3&arm=b&compare=1&input=field&contact=0&az=.85&el=.45&zoom=1.2';await go(link);s=await auditGPU(expectedTarget);assert.equal(s.state.variant,'b');assert.equal(s.state.camera.zoom,1.2);assert.equal(s.state.input,'field');await send('Page.reload');await ready();assert.deepEqual((await snap()).state,s.state);report.checks.push('reload restores all conditions, actual frame, comparison, input, camera and zoom');
  // Do not replace a live select, or move the controls when asynchronous text arrives.
  await go('scene=frond&frame=0');await evaluate(`window.controlRef=document.querySelector('#condition');window.controlY=controlRef.getBoundingClientRect().y;`);await choose('load',3,'input');assert.equal(await evaluate(`controlRef===document.querySelector('#condition')&&controlY===controlRef.getBoundingClientRect().y`),true);report.checks.push('live controls retain DOM identity and screen position across frame changes');
  // A held request completes after a different target; it must never become visible.
  failureMode='hold';await go('scene=frond&frame=0');expectedTarget.frame=1;await evaluate(`(()=>{const e=document.querySelector('#load');e.value=1;e.dispatchEvent(new Event('input'));})()`);await waitFor('!window.grow.snapshot().ready');await waitFor('document.querySelector("#stage").getAttribute("aria-busy")==="true"');for(let n=0;n<100&&held.length===0;n++)await new Promise(r=>setTimeout(r,20));assert.equal(held.length,1,'probe intercepted actual uncached request');assert.deepEqual((await snap()).uploads,[]);await choose('condition','b');assert.equal((await snap()).frames[0].rec.case,'spread');await choose('load',3,'input');assert.equal((await snap()).frames[0].rec.value,.09);for(const id of held)await send('Fetch.continueRequest',{requestId:id});held=[];failureMode=null;await new Promise(r=>setTimeout(r,250));assert.equal((await snap()).frames[0].rec.value,.09);assert.equal((await snap()).frames[0].rec.case,'spread');await auditGPU(expectedTarget);report.checks.push('late response after fast condition switch and scrub never replaces current spread f3; loading clears old GPU receipt');
  for(const mode of ['wrong','404']){
    failureMode=mode;await go('scene=frond&frame=0');expectedTarget.frame=1;await evaluate(`(()=>{const e=document.querySelector('#load');e.value=1;e.dispatchEvent(new Event('input'));})()`);await waitFor('Boolean(window.grow.snapshot().error)');s=await snap();assert.equal(s.ready,false);assert.deepEqual(s.uploads,[]);assert.deepEqual(s.frames,[]);if(mode==='wrong')await screenshot('packet-error.png');failureMode=null;await click('retry');await ready();assert.equal((await snap()).frames[0].rec.frame,1);await auditGPU(expectedTarget);
  }report.checks.push('wrong same-size frame packet and 404 both fail closed, retry recovers the requested frame');
  // Same-load dispatch faults bypass packet hashes. Reject before publishing ready.
  const identityFaults=[
    {name:'same-load wrong arm',hash:'scene=coil&arm=b&frame=5',inject:`return original.call(this,scene,'aligned',v);`},
    {name:'reversed comparison arms',hash:'scene=coil&frame=5&compare=1',inject:`return original.call(this,scene,c==='aligned'?'tilted_deep':'aligned',v);`},
    {name:'false missing frame',hash:'scene=coil&arm=b&frame=5',inject:`return {missing:true,scene,case:c,value:v,reason:'probe'};`},
    {name:'filled absent slot',hash:'scene=coil&frame=9&compare=1',inject:`if(c==='aligned')return original.call(this,scene,'tilted_deep',v);return original.call(this,scene,c,v);`}
  ];
  report.identityFaults=[];
  for(const fault of identityFaults){
    await go(fault.hash);
    await evaluate(`(async()=>{const {Library}=await import('./data.mjs');window.restoreFrame=Library.prototype.frame;const original=restoreFrame;Library.prototype.frame=function(scene,c,v){${fault.inject}};})()`);
    await click('next');expectedTarget.frame++;
    await waitFor('Boolean(window.grow.snapshot().error)');s=await snap();assert.equal(s.ready,false,fault.name);assert.deepEqual(s.frames,[]);assert.deepEqual(s.uploads,[]);assert.equal(s.drawnKey,null);assert.equal(await evaluate(`getComputedStyle(document.querySelector('canvas')).visibility`),'hidden');
    report.identityFaults.push({name:fault.name,requested:{...expectedTarget},error:s.error,ready:s.ready,uploads:s.uploads.length});
    await evaluate(`(async()=>{const {Library}=await import('./data.mjs');Library.prototype.frame=restoreFrame;})()`);await click('retry');await ready();await auditGPU(expectedTarget);
  }
  // A genuine draw with a misrouted receipt also fails the intent-to-draw gate.
  await go('scene=coil&arm=b&frame=5');await evaluate(`(async()=>{const {Renderer}=await import('./render.mjs');const original=Renderer.prototype.draw;Renderer.prototype.draw=function(...args){Renderer.prototype.draw=original;original.apply(this,args);this.uploads.at(-1).case='aligned';};})()`);await click('next');expectedTarget.frame=6;await waitFor('Boolean(window.grow.snapshot().error)');assert.equal((await snap()).ready,false);assert.deepEqual((await snap()).uploads,[]);await click('retry');await ready();await auditGPU(expectedTarget);
  // Cover all accepted absences, including the single empty viewport.
  for(let frame=10;frame<=13;frame++)for(const compare of [0,1]){await go(`scene=coil&frame=${frame}&compare=${compare}`);await auditGPU(expectedTarget);}
  // Simulate a broken app claiming B is ready while it actually rendered A.
  // Forged controls, labels and target receipts must not select the oracle.
  await go('scene=coil&arm=a&frame=6');
  await evaluate(`(()=>{const original=window.grow.snapshot;window.grow.snapshot=()=>{const s=original();s.state.variant='b';s.target=s.drawnKey=JSON.stringify(['coil','direction','b',6,false,'shape',true]);return s;};document.querySelector('#condition').value='b';document.querySelector('#label-a').textContent='倾斜 +0.45';})()`);
  await assert.rejects(()=>auditGPU({...expectedTarget,arm:'b'}),/requested slot identity/);
  report.oracleNegative={claimed:'coil/tilted_deep/6',rendered:'coil/aligned/6',rejectedAt:'requested slot identity'};
  report.checks.push('same-load wrong arm, reversed comparison, false missing, filled absent slot and wrong draw receipt fail closed; retries recover; all aligned k10-13 absences stay empty; forged ready/controls/labels cannot fool external requested-arm oracle');
  // Open evidence must belong to the new scene during delay, failure and retry.
  const panel=()=>evaluate(`({open:document.querySelector('#evidence').open,assumptions:document.querySelector('#assumptions').textContent,recompute:document.querySelector('#recompute').textContent,frame:document.querySelector('#frame-evidence').textContent})`);
  const checkSceneEvidence=async(scene,hasFrame)=>{const p=await panel();assert.equal(p.open,true);assert.ok(p.assumptions.includes(scene==='frond'?'指定的，与长出来的':'局部偏好，与材料相遇'));assert.ok(p.recompute.includes(`experiments.${scene}.`));assert.ok(!p.recompute.includes(`experiments.${scene==='frond'?'coil':'frond'}.`));assert.equal(Boolean(p.frame),hasFrame);};
  report.evidenceTransitions=[];
  for(const mode of ['hold','404']){
    await go('scene=coil&frame=9');await evaluate(`document.querySelector('#evidence').open=true`);await checkSceneEvidence('coil',true);
    failureMode=mode;expectedTarget=expectHash('scene=frond&frame=1');await evaluate(`location.hash='scene=frond&frame=1'`);
    if(mode==='hold'){await waitFor('!window.grow.snapshot().ready&&document.querySelector("#stage").getAttribute("aria-busy")==="true"');for(let n=0;n<100&&held.length===0;n++)await new Promise(r=>setTimeout(r,20));assert.equal(held.length,1);await checkSceneEvidence('frond',false);report.evidenceTransitions.push({phase:mode,...await panel()});failureMode=null;for(const id of held)await send('Fetch.continueRequest',{requestId:id});held=[];}
    else{await waitFor('Boolean(window.grow.snapshot().error)');await checkSceneEvidence('frond',false);report.evidenceTransitions.push({phase:mode,...await panel()});assert.deepEqual((await snap()).frames,[]);failureMode=null;await click('retry');}
    await ready();await checkSceneEvidence('frond',true);await auditGPU(expectedTarget);
    // Reverse navigation keeps the panel open and replaces all scene text too.
    expectedTarget=expectHash('scene=coil&frame=9');await evaluate(`location.hash='scene=coil&frame=9'`);await waitFor('window.grow.snapshot().state.scene==="coil"&&window.grow.snapshot().ready');await checkSceneEvidence('coil',true);await auditGPU(expectedTarget);
  }
  report.checks.push('expanded evidence on cross-scene hash navigation immediately replaces assumptions and recompute commands; delayed load, 404, retry and reverse navigation keep frame evidence current');
  // Many orbits must restore the same projection, without clipping az to +/-20.
  const view=()=>evaluate('window.__gpu.draws.find(d=>d.mode===4).uniforms.view[1]');
  const restoresView=async()=>{await ready();const before=await view(),camera=(await snap()).state.camera;assert.ok(camera.az>=-Math.PI&&camera.az<Math.PI);await send('Page.reload');await ready();const after=await view();for(let i=0;i<before.length;i++)assert.ok(Math.abs(before[i]-after[i])<.00002,'orbit projection restored');await auditGPU(expectedTarget);};
  await go('scene=frond&frame=3&az=19.9');await evaluate(`(()=>{const c=document.querySelector('canvas');c.focus();for(let i=0;i<140;i++)c.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true}));})()`);await restoresView();
  const dragBox=await evaluate(`(()=>{const r=document.querySelector('canvas').getBoundingClientRect();return {x:r.x+20,y:r.y+r.height/2,w:r.width-40};})()`);
  for(let i=0;i<4;i++){await send('Input.dispatchMouseEvent',{type:'mousePressed',x:dragBox.x,y:dragBox.y,button:'left',clickCount:1});await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:dragBox.x+dragBox.w,y:dragBox.y,buttons:1});await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:dragBox.x+dragBox.w,y:dragBox.y,button:'left',clickCount:1});}
  await restoresView();report.checks.push('multi-turn keyboard and real mouse orbit normalize azimuth and preserve GPU view matrix after reload');
  // Reproduce the review's 240-event burst, then immediately change conditions.
  await go('scene=coil&frame=9');
  await evaluate(`(()=>{window.hashWrites=[];const original=history.replaceState.bind(history);history.replaceState=(...args)=>{hashWrites.push(performance.now());return original(...args);};const c=document.querySelector('canvas');for(let i=0;i<240;i++)c.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true}));document.querySelector('#compare').click();})()`);expectedTarget.compare=true;
  await ready();await auditGPU(expectedTarget);
  const hashResult=await evaluate(`({hash:location.hash,state:window.grow.snapshot().state,writes:hashWrites})`);
  const saved=new URLSearchParams(hashResult.hash.slice(1));assert.equal(saved.get('compare'),'1');assert.equal(saved.get('az'),hashResult.state.camera.az.toFixed(5));
  for(let i=1;i<hashResult.writes.length;i++)assert.ok(hashResult.writes[i]-hashResult.writes[i-1]>=490,'history writer rate bounded');
  await restoresView();report.historyBurst=hashResult;
  // Queue camera work, then navigate before it can run: the incoming URL wins.
  await evaluate(`(()=>{let pending;const original=setTimeout;window.setTimeout=(fn,...args)=>{pending=fn;return original(fn,...args);};const c=document.querySelector('canvas');for(let i=0;i<30;i++)c.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}));window.setTimeout=original;location.hash='scene=frond&frame=2&arm=b&az=.4';if(!pending)throw Error('no pending write intercepted');pending();})()`);expectedTarget=expectHash('scene=frond&frame=2&arm=b&az=.4');
  await waitFor('window.grow.snapshot().state.scene==="frond"&&window.grow.snapshot().ready');await new Promise(r=>setTimeout(r,650));await auditGPU(expectedTarget);assert.equal(new URLSearchParams((await evaluate('location.hash')).slice(1)).get('az'),'0.40000');await restoresView();
  report.checks.push('240 rapid orbit events then immediate comparison: bounded history writes, latest complete URL and reloaded GPU view agree; hash navigation cancels pending camera writes');
  // Explicit local framing is captured once; it is a link-restorable camera input.
  await go('scene=coil&pair=mesh&frame=13&compare=1');await click('frame-view');await ready();s=await auditGPU(expectedTarget);assert.ok(s.state.camera.focus);
  const local=(await evaluate('window.__gpu.draws')).filter(d=>d.mode===4).map(d=>d.projection);
  await send('Page.reload');await ready();assert.deepEqual((await snap()).state,s.state);assert.deepEqual((await evaluate('window.__gpu.draws')).filter(d=>d.mode===4).map(d=>d.projection),local);
  await choose('load',6,'input');await auditGPU(expectedTarget);assert.deepEqual((await evaluate('window.__gpu.draws')).filter(d=>d.mode===4).map(d=>d.projection),local,'explicit local framing must stay fixed on scrub');
  await click('reset');await ready();assert.equal((await snap()).state.camera.focus,undefined);await auditGPU(expectedTarget);
  await go('scene=coil&frame=11');assert.equal(await evaluate(`document.querySelector('#frame-view').disabled`),true);
  report.checks.push('explicit local frame box restores complete GPU projection from URL, stays fixed while scrubbing and resets to full-journey fit; missing-only slot cannot request local fit');
  // True mouse and touch input at actual canvas coordinates, not JS handler calls.
  for(const [w,h,touch,label]of [[1440,900,false,'desktop'],[768,900,true,'tablet'],[390,844,true,'phone']]){
    await freshTarget();await viewport(w,h,touch);await go('scene=frond&frame=3');await auditGPU(expectedTarget);const layout=await evaluate(`(()=>{const ids=['surface','play','condition','compare'];return {scroll:document.documentElement.scrollWidth,width:innerWidth,nav:document.querySelector('.shell').getBoundingClientRect().height,boxes:Object.fromEntries(ids.map(id=>{const r=document.getElementById(id).getBoundingClientRect();return[id,{x:r.x,y:r.y,w:r.width,h:r.height,b:r.bottom}];}))};})()`);assert.equal(layout.scroll,w);assert.equal(layout.nav,48);for(const [id,b]of Object.entries(layout.boxes)){assert.ok(b.x>=0&&b.x+b.w<=w+.1,`${label} ${id} horizontal`);assert.ok(b.b<=h,`${label} ${id} first screen`);}report[label+'Layout']=layout;await screenshot(`${label}-single.png`);
    const b=layout.boxes.surface,x=b.x+b.w*.5,y=b.y+b.h*.5,camera=(await snap()).state.camera;
    if(touch){await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{id:1,x,y}]});await send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{id:1,x:x+35,y:y+18}]});await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await waitFor(`window.grow.snapshot().state.camera.az!==${camera.az}`);await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{id:1,x:x-30,y},{id:2,x:x+30,y}]});await send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{id:1,x:x-40,y},{id:2,x:x+40,y}]});await send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{id:1,x:x-55,y},{id:2,x:x+55,y}]});await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await waitFor('window.grow.snapshot().state.camera.zoom>1');
    }else{await send('Input.dispatchMouseEvent',{type:'mousePressed',x,y,button:'left',clickCount:1});await send('Input.dispatchMouseEvent',{type:'mouseMoved',x:x+45,y:y+20,buttons:1});await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:x+45,y:y+20,button:'left',clickCount:1});await waitFor(`window.grow.snapshot().state.camera.az!==${camera.az}`);await send('Input.dispatchMouseEvent',{type:'mouseWheel',x,y,deltaY:-150,deltaX:0});await waitFor('window.grow.snapshot().state.camera.zoom>1');}
    await click('reset');assert.equal((await snap()).state.camera.zoom,1);await click('zoom-in');assert.ok((await snap()).state.camera.zoom>1);await click('reset');await click('compare');await ready();await auditGPU(expectedTarget);await screenshot(`${label}-compare.png`);await choose('input','field');await auditGPU(expectedTarget);await screenshot(`${label}-field.png`);await go('scene=coil&pair=mesh&frame=13&compare=1');await auditGPU(expectedTarget);await screenshot(`${label}-coil.png`);await choose('input','material');await auditGPU(expectedTarget);await screenshot(`${label}-coil-material.png`);await choose('input','shape');await click('frame-view');await ready();await auditGPU(expectedTarget);await screenshot(`${label}-coil-local.png`);await click('reset');await ready();await auditGPU(expectedTarget);console.log(label+': gestures, layout and local fit passed');report.checks.push(`${label}: first-screen form/play/shape, single-line 48px nav; ${touch?'touch orbit/pinch':'mouse orbit/wheel'}, zoom/reset and same-scale comparison`);
  }
  // Same live document, held direction/layout: first/middle/last and missing frames.
  // GPU uniforms are read back from WebGL; project fixed archive points and unit bases.
  for(const [w,h]of [[1440,900],[390,844]]){
    await freshTarget();await viewport(w,h,w===390);
    for(const [scene,pair,max]of [['frond','direction',3],['coil','direction',13],['coil','mesh',13],['overfold','direction',7],['overfold','mesh',7],['fork','direction',5]])for(const compare of [0,1]){
      await go(`scene=${scene}&pair=${pair}&frame=0&compare=${compare}`);beginProjectionSequence();await auditGPU(expectedTarget);
      for(let frame=0;frame<=max;frame++){await choose('load',frame,'input');await auditGPU(expectedTarget);}
      await choose('condition','b');await auditGPU(expectedTarget);await choose('load',0,'input');await auditGPU(expectedTarget);
      await choose('input','material');await auditGPU(expectedTarget);await choose('input','shape');await auditGPU(expectedTarget);
      // Real playback traverses the same fixed fit and stops at the last frame.
      await click('play');await waitFor('window.grow.snapshot().ready&&window.grow.snapshot().state.step===0');
      await waitFor('window.grow.snapshot().ready&&window.grow.snapshot().state.step===1');await click('play');expectedTarget.frame=1;await auditGPU(expectedTarget);
      await choose('load',max,'input');await auditGPU(expectedTarget);
      if(compare){
        const boxes=await evaluate(`(()=>{const ids=['surface','play','input','frame-view','reset','label-a','label-b','missing-a','missing-b'];return Object.fromEntries(ids.map(id=>{const e=document.getElementById(id),r=e.getBoundingClientRect();return [id,{x:r.x,y:r.y,w:r.width,h:r.height,b:r.bottom,hidden:e.hidden}];}));})()`);
        assert.ok(boxes.play.b<=h,'pair primary action visible');assert.ok(boxes.input.b<=h,'pair input visible');assert.ok(boxes['frame-view'].b<=h&&boxes.reset.b<=h,'pair view tools visible');
        const ds=(await evaluate('window.__gpu.draws')).filter(d=>d.mode===4);if(ds.length===2){assert.equal(ds[0].viewport[2],ds[1].viewport[2]);assert.equal(ds[0].viewport[3],ds[1].viewport[3]);if(w===390){assert.equal(ds[0].viewport[0],ds[1].viewport[0]);assert.ok(ds[0].viewport[1]>ds[1].viewport[1]);}}
        await screenshot(`${w===390?'phone':'desktop'}-${scene}-${pair}-stable-last.png`);await choose('load',0,'input');await auditGPU(expectedTarget);await screenshot(`${w===390?'phone':'desktop'}-${scene}-${pair}-stable-flat.png`);
      }
    }
  }
  report.checks.push('desktop/390px all groups single/pair: actual GPU projection, origin, center, unit basis and fixed archive point unchanged over every scrubbed frame, replay/pause, arm/input changes and last frame; stacked phone viewports equal, primary action visible');
  for(const [scene,pair,max]of [['frond','direction',3],['coil','direction',13],['coil','mesh',13]]){
    await go(`scene=${scene}&pair=${pair}&frame=0&compare=1&az=.8&el=.9`);beginProjectionSequence();await auditGPU(expectedTarget);
    await choose('load',1,'input');await auditGPU(expectedTarget);await choose('load',max,'input');await auditGPU(expectedTarget);
  }
  report.checks.push('rotated phone pairs also fit first/middle/last without clipping or time-dependent projection');
  for(const deviceScaleFactor of [1.25,2]){
    await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor,mobile:true});
    await go('scene=coil&pair=mesh&frame=0&compare=1');beginProjectionSequence();await auditGPU(expectedTarget);await choose('load',13,'input');await auditGPU(expectedTarget);
  }
  report.checks.push('GPU isotropic projection and fixed fit also verified at fractional and 2x device pixel ratios');
  // Phone missing-slot overlay must never cover the failure/retry panel.
  await viewport(390,844,true);await go('scene=coil&frame=11');
  await evaluate(`window.emptyLose=document.querySelector('canvas').getContext('webgl').getExtension('WEBGL_lose_context');emptyLose.loseContext();`);await waitFor('Boolean(window.grow.snapshot().error)');
  const retryHit=await evaluate(`(()=>{const b=document.querySelector('#retry'),r=b.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2,hit:document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)?.id,hidden:['missing-a','missing-b','label-a','label-b'].every(id=>document.getElementById(id).hidden)};})()`);assert.equal(retryHit.hit,'retry');assert.equal(retryHit.hidden,true);
  await evaluate(`window.retryClicks=0;document.querySelector('#retry').addEventListener('click',()=>retryClicks++);`);
  await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{id:1,x:retryHit.x,y:retryHit.y}]});await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});await waitFor('window.retryClicks===1');
  await new Promise(r=>setTimeout(r,150));await evaluate('emptyLose.restoreContext()');await ready();await auditGPU(expectedTarget);report.emptyRetry=retryHit;report.checks.push('phone empty aligned slot context loss hides stale overlays; real touch reaches retry; context restoration recovers empty slot');
  await go('scene=frond&frame=3');await evaluate(`window.loseExtension=document.querySelector('canvas').getContext('webgl').getExtension('WEBGL_lose_context');loseExtension.loseContext();`);await waitFor('Boolean(window.grow.snapshot().error)');assert.equal((await snap()).ready,false);assert.deepEqual((await snap()).uploads,[]);await new Promise(r=>setTimeout(r,150));await evaluate('loseExtension.restoreContext()');await ready();await auditGPU(expectedTarget);report.checks.push('WebGL context loss removes readiness and upload receipt; restoration redraws current target');
  await evaluate(`(()=>{const p=WebGLRenderingContext.prototype,original=p.bufferData;p.bufferData=function(...args){p.bufferData=original;throw Error('draw-probe');};})()`);await click('zoom-in');await waitFor('Boolean(window.grow.snapshot().error)');assert.equal((await snap()).ready,false);assert.deepEqual((await snap()).uploads,[]);assert.equal(await evaluate(`getComputedStyle(document.querySelector('canvas')).visibility`),'hidden');await click('retry');await ready();await auditGPU(expectedTarget);report.checks.push('camera redraw exception hides canvas and invalidates readiness; retry redraws requested data');
  }
  const {checkGrowth}=await import('./check-growth-browser.mjs');
  if(!markerOnly&&!process.argv.includes('--resolution-only'))await checkGrowth({go,ready,snap,evaluate,send:(...args)=>send(...args),viewport,freshTarget,choose,click,auditGPU,screenshot,waitFor,report,oracle,beginProjectionSequence,getExpected:()=>expectedTarget,setFailure:v=>failureMode=v,releaseHeld:async()=>{for(let n=0;n<100&&held.length===0;n++)await new Promise(r=>setTimeout(r,20));assert.ok(held.length);for(const id of held)await send('Fetch.continueRequest',{requestId:id});held=[];}});
  const {checkResolution,checkResolutionMarkers}=await import('./check-resolution-browser.mjs');
  await (markerOnly?checkResolutionMarkers:checkResolution)({go,ready,snap,evaluate,send:(...args)=>send(...args),viewport,freshTarget,choose,click,audit:()=>auditGPU(expectedTarget),screenshot,waitFor,report,oracle,beginProjectionSequence,getExpected:()=>expectedTarget,setFailure:v=>failureMode=v,releaseHeld:async()=>{for(let n=0;n<100&&held.length===0;n++)await new Promise(r=>setTimeout(r,20));assert.ok(held.length);for(const id of held)await send('Fetch.continueRequest',{requestId:id});held=[];}});
  // Offline link targets all exist; anchor back to the untouched research viewer.
  const links=await evaluate(`Array.from(document.querySelectorAll('a[href]'),a=>a.href)`);for(const link of links.filter(u=>new URL(u).origin===origin))assert.equal((await fetch(link.split('#')[0])).status,200,link);assert.ok(links.some(u=>u.endsWith('/web/#view=ring')));
  assert.deepEqual(report.externalRequests,[]);assert.deepEqual(report.consoleErrors,[]);
  for(const [name,digest]of Object.entries(sources))assert.equal(sha(await readFile(join(here,name))),digest,'source changed during check');
  report.browser=(await send('Browser.getVersion')).product;report.result='passed';await writeFile(join(out,'report.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({result:report.result,frames:oracle.length,cold:report.cold,checks:report.checks.length,screenshots:Object.keys(report.screenshots).length}));
  }
}finally{
  ws?.close();const terminate=async child=>{if(child&&child.exitCode===null){const done=new Promise(r=>child.once('exit',r));child.kill('SIGTERM');const timer=setTimeout(()=>child.kill('SIGKILL'),3000);await done;clearTimeout(timer);}};await terminate(chrome);await terminate(server);await rm(profile,{recursive:true,force:true,maxRetries:10,retryDelay:100});
  await writeFile(join(out,'resources.json'),JSON.stringify({profile,profileRemoved:true,chrome:{pid:chrome?.pid,exitCode:chrome?.exitCode,signal:chrome?.signalCode},server:{pid:server?.pid,exitCode:server?.exitCode,signal:server?.signalCode}},null,2)+'\n');
}
