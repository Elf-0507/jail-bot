(() => {
  'use strict';
  const status = document.getElementById('bootStatus');
  const retry = document.getElementById('bootRetry');
  const stage = document.querySelector('.stage');
  let sceneResolve, sceneReject;
  const sceneReady = new Promise((resolve, reject) => { sceneResolve=resolve; sceneReject=reject; });
  const pause = ms => new Promise(resolve => setTimeout(resolve,ms));
  async function connect() {
    const end = Date.now()+90000;
    while(Date.now()<end) {
      const controller=new AbortController();
      const timeout=setTimeout(()=>controller.abort(),Math.min(10000,end-Date.now()));
      try {
        const response=await fetch(window.jeilApi('/api/ready'),{cache:'no-store',signal:controller.signal});
        if(response.ok && (await response.json()).ready===true) return;
      } catch (_) { /* Render may still be waking up. */ }
      finally { clearTimeout(timeout); }
      status.textContent='서버를 깨우고 있어요. 잠시만 기다려 주세요';
      await pause(Math.min(2500,Math.max(0,end-Date.now())));
    }
    throw new Error('server_unavailable');
  }
  window.jeilBoot={serverReady:connect(),sceneResolve,sceneReject};
  retry.addEventListener('click',()=>location.reload());
  Promise.all([window.jeilBoot.serverReady,sceneReady]).then(async()=>{
    status.textContent='준비가 끝났어요';
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
    stage.inert=false;
    stage.removeAttribute('aria-hidden');
    document.getElementById('bootScreen').setAttribute('aria-busy','false');
    document.body.classList.remove('is-loading');
    document.getElementById('bootScreen').hidden=true;
    window.dispatchEvent(new Event('resize'));
  }).catch(()=>{
    status.textContent='준비를 마치지 못했어요. 잠시 후 다시 시도해 주세요';
    document.getElementById('bootScreen').classList.add('boot-failed');
    document.getElementById('bootScreen').setAttribute('aria-busy','false');
    retry.hidden=false;
  });
})();
