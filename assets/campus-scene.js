(() => {
  'use strict';
  const seasons = {spring:'봄', summer:'여름', autumn:'가을', winter:'겨울'};
  const phases = {morning:'아침', day:'낮', evening:'저녁', night:'밤'};
  const conditions = {clear:'맑음', cloudy:'흐림', rain:'비', sleet:'비·눈', snow:'눈', unknown:'날씨 확인 중'};
  const left = document.querySelector('.mascot-left img');
  const right = document.querySelector('.mascot-right img');
  const summary = document.getElementById('weatherSummary');
  const headerMenus = [...document.querySelectorAll('.header-menu')];
  const settings = document.getElementById('sceneSettings');
  const resetSettings = document.getElementById('resetSceneSettings');
  const settingsStatus = document.getElementById('sceneSettingsStatus');
  const controls = [...settings.querySelectorAll('select')];
  const settingsKey = 'jeilbot-scene-settings';
  const winterPoses = ['greeting', 'playful', 'cocoa', 'aha'].map(pose => ({
    jekongi: `/assets/mascots/winter-poses/jekongi-${pose}.webp`,
    jeilkong: `/assets/mascots/winter-poses/jeilkong-${pose}.webp`,
  }));
  let baseScene, current, timer, requestRunning = false, generation = 0, settingsRevision = 0;
  let poseIndex = 0, posePending = false;
  const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
  let motion = true;
  let storedSettings;
  try {
    motion = localStorage.getItem('campus-motion') !== 'off';
    storedSettings = JSON.parse(localStorage.getItem(settingsKey));
  } catch (_) {
    // A blocked or invalid stored preference should not prevent the scene from loading.
  }
  const preferences = Object.fromEntries(controls.map(control => {
    const value = storedSettings?.[control.name];
    return [control.name, [...control.options].some(option => option.value === value) ? value : 'auto'];
  }));

  function koreaClock() {
    const parts = Object.fromEntries(new Intl.DateTimeFormat('en-GB', {timeZone:'Asia/Seoul', month:'numeric', hour:'numeric', hourCycle:'h23'}).formatToParts(new Date()).map(p => [p.type,p.value]));
    const month = Number(parts.month), hour = Number(parts.hour);
    return {season: month >= 3 && month <= 5 ? 'spring' : month <= 8 && month >= 6 ? 'summer' : month >= 9 && month <= 11 ? 'autumn' : 'winter',
      phase: hour < 6 || hour >= 20 ? 'night' : hour < 11 ? 'morning' : hour < 17 ? 'day' : 'evening'};
  }
  function localScene(season, phase, condition='unknown', outfit=season) {
    const umbrella = ['rain','sleet','snow'].includes(condition);
    const weather = ['rain','sleet'].includes(condition) ? 'rain' : ['cloudy','snow'].includes(condition) ? 'cloudy' : 'clear';
    return {season,phase,condition,umbrella,weather_status:'unavailable',precipitation:condition==='snow'?'snow':umbrella?'rain':'none',
      background:`/assets/scenes/${season}-${phase}-${weather}.webp`,
      mascots:Object.fromEntries(['jekongi','jeilkong'].map(n=>[n,`/assets/mascots/${n}-${outfit}-${umbrella?'umbrella':'normal'}.webp`]))};
  }
  function allowedScene(s) {
    return s && Object.hasOwn(seasons,s.season) && Object.hasOwn(phases,s.phase) && Object.hasOwn(conditions,s.condition)
      && /^\/assets\/scenes\/[a-z-]+\.webp$/.test(s.background)
      && ['jekongi','jeilkong'].every(n=>new RegExp(`^/assets/mascots/${n}-(spring|summer|autumn|winter)-(normal|umbrella)\\.webp$`).test(s.mascots?.[n]));
  }
  const assetCache = new Map();
  function loadAsset(url) {
    if (assetCache.has(url)) return assetCache.get(url);
    const task = new Promise((resolve,reject)=>{
      const img=new Image(),timeout=setTimeout(()=>reject(new Error('image_timeout')),15000);
      img.onload=async()=>{try{await img.decode();clearTimeout(timeout);resolve(img);}catch(e){clearTimeout(timeout);reject(e);}};
      img.onerror=()=>{clearTimeout(timeout);reject(new Error('image_failed'));};img.src=url;
    });
    assetCache.set(url,task);
    task.catch(()=>assetCache.delete(url));
    // Only a small handful of scenes are used during a visit.
    if (assetCache.size>12) assetCache.delete(assetCache.keys().next().value);
    return task;
  }

  function showsWinterPoses(scene) {
    return scene?.season === 'winter' && !scene.umbrella && !scene.manualScene;
  }

  function showMascots(mascots) {
    left.src = mascots.jekongi;
    right.src = mascots.jeilkong;
  }

  function loadMascots(mascots) {
    return Promise.all([loadAsset(mascots.jekongi), loadAsset(mascots.jeilkong)]);
  }

  async function advanceWinterPose() {
    if (document.hidden || posePending || !showsWinterPoses(current)) return;
    const scene = current;
    const revision = generation;
    const nextIndex = (poseIndex + 1) % winterPoses.length;
    const mascots = winterPoses[nextIndex];
    posePending = true;
    try {
      await loadMascots(mascots);
      if (document.hidden || current !== scene || generation !== revision) return;
      showMascots(mascots);
      poseIndex = nextIndex;
    } catch (_) {
      // Keep the current pair visible if a pose image cannot load.
    } finally {
      posePending = false;
    }
  }

  async function applyScene(s) {
    if (!allowedScene(s)) return;
    const revision = ++generation;
    const changed = !current || current.background!==s.background
      || current.mascots.jeilkong!==s.mascots.jeilkong || showsWinterPoses(current)!==showsWinterPoses(s);
    if(changed) {
      const useWinterPoses = showsWinterPoses(s);
      let mascots = useWinterPoses ? winterPoses[poseIndex] : s.mascots;
      const mascotReady = loadMascots(mascots).catch(error => {
        if (!useWinterPoses) throw error;
        mascots = s.mascots;
        return loadMascots(mascots);
      });
      try { await Promise.all([loadAsset(s.background), mascotReady]); }
      catch (_) { return false; }
      if(revision!==generation) return;
      document.body.style.setProperty('--campus-background',`url("${s.background}")`);
      showMascots(mascots);
      document.body.classList.toggle('has-umbrella',s.umbrella);
      document.body.dataset.phase=s.phase;
    }
    current=s;
    document.body.dataset.condition=s.condition;
    const temp=Number.isFinite(s.temperature)?` · ${Math.round(s.temperature)}°`:'';
    const shownWeather = s.manualScene && s.condition !== 'unknown' ? ` · ${conditions[s.condition]}` : '';
    summary.textContent=`${seasons[s.season]} · ${phases[s.phase]}${shownWeather}${temp}`;
    summary.title = s.manualScene ? '직접 설정한 장면' : s.weather_status === 'unavailable'
      ? '마산제일고 기준 계절과 시간'
      : `마산제일고 인근 · ${conditions[s.condition]} · 기상청`;
    rain.setWeather(s.precipitation);
    requestAnimationFrame(()=>rain.measure());
    return true;
  }

  function renderScene() {
    if (!baseScene) return;
    const customBackdrop = ['season', 'phase', 'condition'].some(key => preferences[key] !== 'auto');
    const manualScene = customBackdrop || preferences.outfit !== 'auto';
    if (!manualScene) return applyScene(baseScene);
    const season = preferences.season === 'auto' ? baseScene.season : preferences.season;
    const phase = preferences.phase === 'auto' ? baseScene.phase : preferences.phase;
    const condition = preferences.condition === 'auto' ? baseScene.condition : preferences.condition;
    const outfit = preferences.outfit === 'auto' ? season : preferences.outfit;
    return applyScene({
      ...baseScene, ...localScene(season, phase, condition, outfit), manualScene,
      temperature: customBackdrop ? null : baseScene.temperature,
    });
  }

  function acceptScene(scene) {
    if (!allowedScene(scene)) return;
    baseScene = scene;
    return renderScene();
  }

  function syncSettings() {
    for (const control of controls) control.value = preferences[control.name];
    resetSettings.disabled = Object.values(preferences).every(value => value === 'auto');
  }

  async function updateSettings() {
    const revision = ++settingsRevision;
    syncSettings();
    try { localStorage.setItem(settingsKey, JSON.stringify(preferences)); }
    catch (_) { /* The selected scene still works for this visit. */ }
    settingsStatus.textContent = '장면을 불러오고 있어요…';
    const result = await renderScene();
    if (revision === settingsRevision) {
      settingsStatus.textContent = result === false ? '장면을 불러오지 못했어요. 다시 골라 주세요.' : '';
    }
  }

  settings.addEventListener('change', event => {
    if (!controls.includes(event.target)) return;
    preferences[event.target.name] = event.target.value;
    void updateSettings();
  });
  resetSettings.addEventListener('click', () => {
    for (const control of controls) preferences[control.name] = 'auto';
    void updateSettings();
  });
  document.addEventListener('pointerdown', event => {
    for (const menu of headerMenus) {
      if (menu.open && !menu.contains(event.target)) menu.open = false;
    }
  });
  for (const menu of headerMenus) {
    menu.addEventListener('keydown', event => {
      if (event.key === 'Escape' && menu.open) {
        menu.open = false;
        menu.querySelector('summary').focus();
      }
    });
  }
  syncSettings();

  class RainScene {
    constructor() {
      this.back=document.getElementById('weatherRain');this.front=document.getElementById('weatherWater');
      this.ctx=this.back.getContext('2d');this.water=this.front.getContext('2d');
      this.kind='none';this.drops=[];this.splashes=[];this.trails=[];this.runoff=[];this.objects=[];this.frame=0;this.last=0;
      this.maskCache=new Map();this.resize();
      window.addEventListener('resize',()=>this.resize());
      if(window.visualViewport)window.visualViewport.addEventListener('resize',()=>this.resize());
      const observer=new ResizeObserver(()=>this.measure());
      document.querySelectorAll('.mascot,.chat-panel').forEach(el=>observer.observe(el));
      [left,right].forEach(img=>img.addEventListener('load',()=>this.measure()));
      document.addEventListener('visibilitychange',()=>this.sync());
      reducedMotion.addEventListener('change',()=>this.sync());
    }
    enabled(){return motion&&!reducedMotion.matches&&!document.hidden&&this.kind!=='none';}
    setWeather(kind){if(this.kind!==kind){this.kind=kind;this.drops=[];this.splashes=[];this.trails=[];this.runoff=[];}this.sync();}
    sync(){
      if(!this.enabled()){cancelAnimationFrame(this.frame);this.frame=0;this.last=0;this.ctx.clearRect(0,0,this.width,this.height);this.water.clearRect(0,0,this.width,this.height);return;}
      if(!this.frame)this.frame=requestAnimationFrame(t=>this.draw(t));
    }
    resize(){
      this.width=window.innerWidth;this.height=window.innerHeight;
      const dpr=Math.min(devicePixelRatio||1,1.5);
      [this.back,this.front].forEach(c=>{c.width=Math.round(this.width*dpr);c.height=Math.round(this.height*dpr);c.getContext('2d').setTransform(dpr,0,0,dpr,0,0);});
      this.measure();
    }
    mask(img){
      if(this.maskCache.has(img.currentSrc))return this.maskCache.get(img.currentSrc);
      if(!img.complete||!img.naturalWidth)return null;
      const canvas=document.createElement('canvas');canvas.width=160;canvas.height=240;
      const ctx=canvas.getContext('2d',{willReadFrequently:true});ctx.drawImage(img,0,0,160,240);
      const data=ctx.getImageData(0,0,160,240).data,top=new Array(160).fill(-1);
      for(let x=0;x<160;x++)for(let y=0;y<240;y++)if(data[(y*160+x)*4+3]>175){top[x]=y/240;break;}
      this.maskCache.set(img.currentSrc,top);
      if(this.maskCache.size>8)this.maskCache.delete(this.maskCache.keys().next().value);
      return top;
    }
    measure(){
      if(!this.ctx)return;
      const panel=document.querySelector('.chat-panel').getBoundingClientRect();
      this.objects=[{type:'panel',x:panel.x,y:panel.y,w:panel.width,h:panel.height}];
      for(const img of [left,right]){
        const rect=img.getBoundingClientRect(),clip=img.parentElement.getBoundingClientRect(),mask=this.mask(img);
        if(!mask||!rect.height||!clip.height)continue;
        const scale=Math.min(rect.width/img.naturalWidth,rect.height/img.naturalHeight);
        const w=img.naturalWidth*scale,h=img.naturalHeight*scale;
        const y=getComputedStyle(img).objectPosition.includes('top')?rect.top:rect.bottom-h;
        this.objects.push({type:'mascot',x:rect.left+(rect.width-w)/2,y,w,h,mask,clip});
      }
    }
    surface(x){
      let hit={y:this.height-3,type:'ground'};
      for(const o of this.objects){
        if(x<o.x||x>=o.x+o.w)continue;
        let y=o.y;
        if(o.type==='mascot'){
          if(x<o.clip.left||x>o.clip.right)continue;
          const column=o.mask[Math.min(159,Math.floor((x-o.x)/o.w*160))];
          if(column<0)continue;
          y+=column*o.h;
          if(y<o.clip.top||y>o.clip.bottom)continue;
        }else{
          // Rounded upper corners of the glass panel.
          const radius=Math.min(26,o.w/2),edge=Math.min(x-o.x,o.x+o.w-x);
          if(edge<radius)y+=radius-Math.sqrt(radius*radius-(radius-edge)**2);
        }
        if(y<hit.y)hit={y,type:o.type,object:o};
      }
      return hit;
    }
    impact(x,hit){
      if(hit.type==='mascot'){
        // Rain sheds from the canopy edge, never splashes on its surface.
        if(this.kind==='rain'&&Math.random()<.06&&this.runoff.length<16){
          const o=hit.object,columns=o.mask.map((y,i)=>y>=0?i:-1).filter(i=>i>=0);
          if(columns.length){
            const side=Math.random()<.5?-1:1,index=side<0?columns[0]:columns[columns.length-1];
            const x=o.x+(index+.5)/160*o.w,y=o.y+o.mask[index]*o.h;
            if(x>=o.clip.left&&x<=o.clip.right&&y>=o.clip.top&&y<=o.clip.bottom)
              this.runoff.push({x:x+side*3,y:y+4,vx:side*7,vy:25,life:.65});
          }
        }
        return;
      }
      if(this.kind==='snow')return;
      const count=hit.type==='panel'?3:2;
      if(this.splashes.length<90)for(let k=0;k<count;k++)this.splashes.push({x,y:hit.y,vx:(Math.random()-.5)*40,vy:-12-Math.random()*23,life:.23});
      if(hit.type==='panel'&&Math.random()<.2&&this.trails.length<12){
        const p=hit.object,side=Math.random()<.5?p.x+5:p.x+p.w-5;
        this.trails.push({x:side,y:p.y+18,bottom:p.y+p.h-14,life:3});
      }
    }
    draw(now){
      this.frame=0;if(!this.enabled())return;
      const dt=Math.min((now-(this.last||now))/1000,.035);this.last=now;
      const ctx=this.ctx,water=this.water;ctx.clearRect(0,0,this.width,this.height);water.clearRect(0,0,this.width,this.height);
      const mobile=this.width<=760,limit=this.kind==='snow'?(mobile?45:75):(mobile?80:160);
      for(let i=0;i<Math.min(5,limit-this.drops.length);i++)this.drops.push({x:Math.random()*this.width,y:-Math.random()*60-10,speed:this.kind==='snow'?25+Math.random()*30:380+Math.random()*240,len:7+Math.random()*9,alpha:.16+Math.random()*.18});
      this.drops=this.drops.filter(d=>{
        const hit=this.surface(d.x),next=d.y+d.speed*dt;
        if(next>=hit.y){this.impact(d.x,hit);return false;}
        d.y=next;
        ctx.strokeStyle=`rgba(228,235,255,${d.alpha})`;ctx.fillStyle=ctx.strokeStyle;ctx.lineWidth=.9;
        if(this.kind==='snow'){ctx.beginPath();ctx.arc(d.x+Math.sin(now/900+d.x)*3,d.y,1.5,0,Math.PI*2);ctx.fill();}
        else{ctx.beginPath();ctx.moveTo(d.x,d.y);ctx.lineTo(d.x,d.y-Math.min(d.len,d.y+30));ctx.stroke();}
        return d.y<this.height+30;
      });
      this.splashes=this.splashes.filter(p=>{p.life-=dt;p.x+=p.vx*dt;p.y+=p.vy*dt;p.vy+=140*dt;water.fillStyle=`rgba(220,229,255,${Math.max(0,p.life)*1.4})`;water.beginPath();water.arc(p.x,p.y,1,0,Math.PI*2);water.fill();return p.life>0;});
      this.trails=this.trails.filter(p=>{p.life-=dt;p.y+=27*dt;water.strokeStyle='rgba(133,163,221,.35)';water.lineWidth=1.2;water.beginPath();water.moveTo(p.x,p.y-9);water.lineTo(p.x,p.y);water.stroke();return p.life>0&&p.y<p.bottom;});
      this.runoff=this.runoff.filter(p=>{p.life-=dt;p.x+=p.vx*dt;p.y+=p.vy*dt;p.vy+=100*dt;water.strokeStyle='rgba(204,219,251,.38)';water.lineWidth=1;water.beginPath();water.moveTo(p.x,p.y-4);water.lineTo(p.x,p.y);water.stroke();return p.life>0;});
      this.frame=requestAnimationFrame(t=>this.draw(t));
    }
  }
  const rain=new RainScene();
  // URL previews are only for local development; the panel stores its own preferences.
  const preview=['localhost','127.0.0.1'].includes(location.hostname)?new URLSearchParams(location.search).get('scene-preview'):null;

  async function refresh(){
    if(requestRunning||document.hidden)return;requestRunning=true;
    const abort=new AbortController(),deadline=setTimeout(()=>abort.abort(),12000);
    try{const response=await fetch(window.jeilApi('/api/campus-scene'),{signal:abort.signal,cache:'no-store'});if(response.ok)return await acceptScene(await response.json());}
    catch(_){if(!baseScene||baseScene.condition==='unknown'||!baseScene.fetched_at||Date.now()-Date.parse(baseScene.fetched_at)>7200000){const c=koreaClock();return await acceptScene(localScene(c.season,c.phase));}}
    finally{clearTimeout(deadline);requestRunning=false;clearTimeout(timer);timer=setTimeout(refresh,300000);}
  }
  document.addEventListener('visibilitychange',()=>{if(!document.hidden&&!document.body.classList.contains('is-loading'))refresh();});
  window.addEventListener('campus-weather-checked', event => { void acceptScene(event.detail); });
  async function start(){
    try{
      await window.jeilBoot.serverReady;
      document.getElementById('bootStatus').textContent='풍경과 두 친구를 준비하고 있어요';
      if(preview){
        const [s,p,c]=preview.split(',');
        if(Object.hasOwn(seasons,s)&&Object.hasOwn(phases,p)&&Object.hasOwn(conditions,c))await acceptScene({...localScene(s,p,c),weather_status:'current',temperature:12});
      }else await refresh();
      if(!current){const c=koreaClock();await acceptScene(localScene(c.season,c.phase));}
      if(!current){
        // An individual seasonal asset failure can still use the bundled originals.
        await Promise.all(['/assets/campus-spring.webp','/assets/jekongi-cutout.webp','/assets/jeilkong-cutout.webp'].map(loadAsset));
        document.body.style.setProperty('--campus-background','url("/assets/campus-spring.webp")');
        left.src='/assets/jekongi-cutout.webp';right.src='/assets/jeilkong-cutout.webp';
      }
      await Promise.all([left.decode(),right.decode()]);
      window.jeilBoot.sceneResolve();
      if (showsWinterPoses(current)) {
        void Promise.allSettled(winterPoses.map(loadMascots));
      }
      setInterval(advanceWinterPose, 7000);
    }catch(e){window.jeilBoot.sceneReject(e);}
  }
  start();
})();
