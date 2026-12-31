/** Shared real-page entry checks, run by both complete Chrome suites. */
import assert from 'node:assert/strict';

export async function checkEntries({url,send,evaluate,waitFor,viewport,report}){
  const origin=new URL(url).origin;
  const ready=kind=>kind==='grow'?"window.grow?.snapshot().ready":"window.folds?.snapshot().navigation.status==='ready'";
  const arrived=async(kind,previous)=>{
    const path=kind==='grow'?'/web/grow/':'/web/';
    await waitFor(`performance.timeOrigin!==${previous}&&location.pathname===${JSON.stringify(path)}&&(${ready(kind)})`);
    await evaluate('new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))');
    assert.equal(await evaluate(kind==='grow'?'Boolean(window.folds)':'Boolean(window.grow)'),false);
  };
  const navigate=async(target,kind)=>{
    const previous=await evaluate('performance.timeOrigin');
    await send('Page.navigate',{url:target});await arrived(kind,previous);
  };
  const follow=async(selector,kind)=>{
    const previous=await evaluate('performance.timeOrigin');
    const point=await evaluate(`(()=>{const a=document.querySelector(${JSON.stringify(selector)}),r=a.getBoundingClientRect();return{x:r.x+r.width/2,y:r.y+r.height/2,href:a.href,visible:r.top>=0&&r.bottom<=innerHeight,hit:document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)===a};})()`);
    assert.equal(point.href,origin+(kind==='grow'?'/web/grow/':'/web/'));
    assert.ok(point.visible&&point.hit,'cross-link is visible and directly clickable');
    await send('Input.dispatchMouseEvent',{type:'mousePressed',x:point.x,y:point.y,button:'left',clickCount:1});
    await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:point.x,y:point.y,button:'left',clickCount:1});
    await arrived(kind,previous);return point;
  };
  const resources=()=>evaluate(`(()=>{const n=performance.getEntriesByType('navigation')[0],r=performance.getEntriesByType('resource').filter(r=>!r.name.startsWith('data:'));return{requests:1+r.length,decodedBytes:n.decodedBodySize+r.reduce((s,r)=>s+r.decodedBodySize,0),resources:r.map(r=>({path:new URL(r.name).pathname,decodedBodySize:r.decodedBodySize}))};})()`);
  await send('Network.setCacheDisabled',{cacheDisabled:true});
  report.entries=[];
  for(const width of [1440,768,390]){
    await viewport(width,900);
    await navigate(origin+'/','grow');
    const state=await evaluate('window.grow.snapshot().state');
    assert.deepEqual([state.scene,state.variant,state.step,state.compare],['overfold','a',7,false]);
    const grow=await resources();
    assert.ok(grow.resources.every(r=>(r.path.startsWith('/web/grow/')||['/web/site.css','/web/site.mjs'].includes(r.path))));
    assert.equal(grow.resources.filter(r=>r.path.endsWith('.bin')&&!r.path.includes('/fit-')).length,1);
    const nav=await evaluate(`(()=>{const n=document.querySelector('nav'),r=n.getBoundingClientRect(),items=Array.from(n.children,e=>{const b=e.getBoundingClientRect();return{top:b.top,bottom:b.bottom,left:b.left,right:b.right}});return{height:r.height,items,overflow:document.documentElement.scrollWidth>innerWidth};})()`);
    assert.equal(nav.overflow,false,JSON.stringify({width,nav}));assert.ok(nav.height<=48,'single navigation row');
    assert.ok(nav.items.every(r=>r.left>=0&&r.right<=width));
    const toResearch=await follow('#research-entry','research'),research=await resources();
    assert.ok(research.resources.every(r=>!r.path.startsWith('/web/grow/')));
    assert.deepEqual(await evaluate('window.folds.snapshot().frames.map(f=>f.visibleK)'),[4,3]);
    const toGrow=await follow('#grow-entry','grow');
    assert.equal(await evaluate('document.documentElement.scrollWidth>innerWidth'),false);
    report.entries.push({width,rootFinalPath:'/web/grow/',grow,research,nav,toResearch,toGrow});
  }
  report.checks.push('root opens exact default overfold; real header links reach research four/three and return at 1440/768/390px; one grow nav row; cold loads stay in their own viewer');
}
