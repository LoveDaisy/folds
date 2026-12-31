export const $=id=>document.getElementById(id);
export function setupPage() {
  if(new URLSearchParams(location.search).get('embed')==='1')document.documentElement.classList.add('embed');
  // Keep in-frame toy navigation compact as well.
  if(document.documentElement.classList.contains('embed'))for(const a of document.querySelectorAll('a[href$=".html"]'))a.href+='?embed=1';
}
export function fail(error) {const box=$('error');box.hidden=false;box.textContent=error.message||String(error);$('state').textContent='模拟已暂停';}
// Fixed upper substep count AND wall-time budget: never accumulate elapsed wall time.
// Hidden/offscreen pages do no work; re-entry cannot trigger a catch-up storm.
export function animate({advance,render,paused,maxSteps,budget=8,onStats}) {
  let visible=true,last=0,frames=0,stamp=performance.now(),fps=0,lastCost=0,failed=false;
  const observer=new IntersectionObserver(entries=>{visible=entries[0].isIntersecting;});observer.observe($('canvas'));
  function frame(now) {
    if(failed)return;
    try {
      if(!document.hidden&&visible) {
        const start=performance.now();let n=0;
        if(!paused())do {advance();n++;}while(n<maxSteps&&performance.now()-start<budget);
        lastCost=performance.now()-start;render();frames++;
        if(now-stamp>600){fps=frames*1000/(now-stamp);stamp=now;frames=0;}
        if(now-last>250){onStats({fps,cost:lastCost});last=now;}
      }
      requestAnimationFrame(frame);
    }catch(e){failed=true;fail(e);console.error(e);}
  }
  requestAnimationFrame(frame);
  return {stop(){failed=true;observer.disconnect();}};
}
