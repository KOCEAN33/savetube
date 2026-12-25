// Worst-case, empty, error and loading API answers for the UI review, swapped in
// at page.route. Paste into the function body of a `pw run-code` script, then:
//   await install(page, "worst", "/videos"); await page.goto(base + "/videos")
// Modes: demo (no change), worst, empty, error, loading.
const J='【#歌枠】クリスマスイブ耐久カラオケ 100曲歌うまで終われません！ Christmas Eve singing stream / 花譜 × 理芽 × 春猿火 × ヰ世界情緒 × 幸祜【KAMITSUBAKI STUDIO】';
const LONG='Kamitsubaki Sound & Artist Development International Official Archive Channel ch. 神椿スタジオ公式';
const ERR='ERROR: [youtube] e2eFail0001: Sign in to confirm you are not a bot. Use --cookies-from-browser or --cookies for the authentication. See https://github.com/yt-dlp/yt-dlp/wiki/FAQ#how-do-i-pass-cookies-to-yt-dlp for how to manually pass cookies.';
const now=Date.now(), iso=h=>new Date(now+h*3600e3).toISOString();
const names=[LONG,'花譜','A','VESPERBELL','猫汰つな / Nekota Tsuna【ぶいすぽっ！所属】','Isekai Joucho / ヰ世界情緒'];
const title=i=>i%4===0?J:i%4===1?'あ':i%4===2?'Untitled unlisted rehearsal recording number '+i:'【3D LIVE】Prayer（Full ver.）';
let globalPage='';
function worst(path,q,base){
  if(path==='/api/me') return {...base,name:'Bartholomew-Alexander Featherstonehaugh-Cholmondeley',email:'bartholomew.featherstonehaugh.cholmondeley@example-long-domain.org'};
  if(path==='/api/channels') return [{...base[0],name:LONG,video_count:12894,bytes:9.87e12,include_words:['歌枠','cover','歌ってみた'],memberships:[{profile:'main-account',is_member:true,checked_at:iso(-20)}]},{...base[1],video_count:1,bytes:1000}, ...Array.from({length:38},(_,i)=>({...base[1],id:'UCfake'+i,name:names[i%6]+(i>5?' '+i:''),handle:i%3?'@fake_handle_'+i:null,video_count:i===3?0:i*137+1,bytes:i*3.1e10,tracked:i%7!==0,watch_lives:i%2===0}))];
  if(path==='/api/sources') return base.map((s,i)=>({...s,last_error:i===0?ERR:null,enabled:i!==1,title:s.kind==='playlist'?J:s.title}));
  if(path==='/api/attention'){
    // One entry per cause: [cause, items, detail, dismissable].
    const kindOf={needs_member:'archive_failed',gone:'archive_failed'};
    return [['needs_member',312,null,true],['cookie_signed_out',1,'the account read failed, such as a logged-out cookie file',false],['source_failing',1,ERR.slice(0,117)+'...',false],['archive_failed',48,ERR.slice(0,117)+'...',true],['archive_failed',1,'integrity check failed: packets',true],['record_failed',7,'ended before detection',true],['record_failed',1,null,true],['record_failed',2,'the stream did not start within 24 hours of its scheduled start',true],['replace_failed',2,'The downloaded file is empty',true],['encode_failed',38,'The encoded file is 14.2 seconds shorter than the source and was rejected',true],['held',1,'-1284.6 s, AV1 (401) + Opus (251)',true],['gone',129,null,true]].map(([cause,n,detail,dismissable],c)=>{
      const kind=kindOf[cause]??cause, own=cause==='cookie_signed_out'||cause==='source_failing';
      const state=own||kind==='encode_failed'||kind==='held'?null:kind==='record_failed'&&detail?'missed':'failed';
      const items=Array.from({length:n},(_,i)=>({kind,key:cause==='cookie_signed_out'?'members-main-profile-of-bartholomew':String(1000*(c+1)+i),video_id:own?null:'e2eFail'+String(i+1).padStart(4,'0'),channel_id:cause==='cookie_signed_out'?null:'UCe2eMainChannel000000001',title:cause==='cookie_signed_out'?'members-main-profile-of-bartholomew':title(i),channel_name:cause==='cookie_signed_out'?null:names[i%6],at:c===6?null:iso(-c*30-i),job_state:state}));
      return {cause,detail,log_tail:own||detail===null?null:ERR,at:items[0].at,dismissable,items}})}
  if(path==='/api/stats/summary') return {...base,total_bytes:4.812e13,video_count:182934,duration_seconds:4.1e8,free_bytes:2.1e9,by_channel:Array.from({length:40},(_,i)=>({channel_id:'UCfake'+i,name:names[i%6]+(i>5?' '+i:''),bytes:Math.round(1e13/(i+1)),count:9000-i*200}))};
  if(path==='/api/stats/daily') return Array.from({length:90},(_,i)=>({day:new Date(now-i*864e5).toISOString().slice(0,10),bytes:Math.round((Math.sin(i)+1.2)*2.4e11),count:i%40})).reverse();
  if(path==='/api/staging') return {count:128,bytes:4.4e11};
  if(path==='/api/download-settings') return {...base,paused:false,blocked_until:iso(5),block_count:4,window_enabled:true,downloaded_today:20,cookie_profile:'members-main-profile'};
  if(path==='/api/cookie-profiles') return [{name:'members-main-profile',account_name:'Bartholomew Featherstonehaugh',account_handle:'@bartholomew.featherstonehaugh',blocked_until:iso(3)},{name:'b',account_name:null,account_handle:null,blocked_until:null}];
  if(path==='/api/words') return {include_words:Array.from({length:30},(_,i)=>['歌枠','cover','singing stream'][i%3]+i),exclude_words:['a very long exclude phrase that somebody pasted from a video title by accident']};
  if(path==='/api/pods') return {available:true,recorders:[0,1,2].map(i=>({job_id:9001+i,video_id:'e2eRec0000'+i,name:'savetube-recorder-e2erec0000'+i+'-x7k2p',status:['running','pending','failed'][i],pod_phase:['Running','Pending','Failed'][i],restarts:i*3,started_at:i===1?null:iso(-6)}))};
  if(path==='/api/jobs/counts') return {queued:1240,running:2,succeeded:18233,failed:312,missed:41,cancelled:7,interrupted:3};
  if(path==='/api/jobs'){ const st=q.getAll('state'), kind=q.getAll('kind'); const n=Math.min(Number(q.get('limit')||50),50);
    const states=st.length?st:['running','queued','succeeded','failed','missed','interrupted'];
    // Every next event in turn: [event, at, retry_now]. The last is a failure a later job took over.
    const NEXT=[['next_poll',null,false],['later',iso(150),true],['later',null,false],['needs_member',null,false],['none',null,true],null];
    return Array.from({length:states.length===1&&states[0]==='running'?2:n},(_,i)=>{const s=states[i%states.length],k=kind.length?kind[i%kind.length]:s==='missed'?'record':'archive';
      const ended=s==='failed'||s==='missed', nx=s==='interrupted'?(i%2?['needs_member',null,false]:['resumes',null,false]):ended?NEXT[Math.floor(i/states.length)%NEXT.length]:null;
      const gone=ended&&k==='archive'&&nx?.[0]==='none'&&i%2===0;
      return {id:9001+i,kind:k,state:s,video_id:'e2eRec0000'+(i%10),format_id:k==='replace'?'616+251':null,title:i===5?null:title(i),channel_id:'UCe2eMainChannel000000001',channel_name:names[i%6],log_tail:s==='failed'||s==='interrupted'?ERR:null,reason:s==='failed'?ERR.slice(0,117)+'...':s==='interrupted'?'worker stopped':null,attempts:s==='failed'?12:1,miss_reason:s==='missed'?'ended_before_detection':null,scheduled_at:k==='record'&&s==='queued'?iso(30+i):null,deferred_until:s==='queued'&&i%5===0?iso(2):null,progress:s==='running'?(i%2?{step:'verifying'}:{format:'616',pct:99.9,done:1.2e10,total:1.21e10,speed:4.9e6,eta:36000}):null,created_at:iso(-300),started_at:s==='queued'?null:iso(-200),finished_at:s==='queued'||s==='running'?null:iso(-190),next:nx&&{event:nx[0],at:nx[1]},retry_now:s==='failed'&&k!=='record'&&!gone&&!!nx?.[2],video_state:gone?'gone':s==='failed'?'failed':'pending',dismissable:!!nx&&!gone,dismissed:false,dismiss_kind:k+'_failed'}})}
  if(path==='/api/encode'){const it=(ss,n)=>Array.from({length:n},(_,i)=>({id:i+1,video_id:'e2ePlay0001',title:title(i),state:ss[i%ss.length],profile:'av1-uhq-cq46-srcfps',source_size:1.4e10,result_size:ss[i%ss.length]==='succeeded'?3.2e9:null,reason:ss[i%ss.length]==='failed'?'The encoded file is 14.2 seconds shorter than the source and was rejected':null,log_tail:ss[i%ss.length]==='failed'?ERR:null,created_at:iso(-400),finished_at:ss[0]==='queued'?null:iso(-20),dismissed:false}));
    return {...base,enabled:true,summary:{...base.summary,saved_bytes:7.3e12,source_bytes:1.1e13,held_bytes:9.9e11,succeeded:12044,failed:38,open:911},waiting:{total:911,items:it(['queued','claimed'],25)},finished:{total:13000,items:it(['succeeded','failed','cancelled','requeued','lost','superseded'],25)}}}
  if(path==='/api/videos'){const n=Math.min(Number(q.get('limit')||50),100);const b=base.items[0]||{};return {total:12894,items:Array.from({length:n},(_,i)=>({...b,id:'fake'+String(i).padStart(7,'0'),channel_id:i%3?'UCfake'+(i%38):'UCe2eMainChannel000000001',title:title(i),type:['videos','lives','shorts','members'][i%4],state:['complete','failed','staged','gone','pending','deleted'][i%6],size_bytes:i%6?null:4.8e10,duration:i%9===0?null:45296,video_codec:'AV1',audio_codec:'Opus',video_width:3840,video_height:2160,video_fps:60,video_kbps:18000,premium:i%5===0,origin:i%4===1?'recorded':i%4===2?'encoded':null}))}}
  if(path==='/api/videos/e2ePlay0001') return {...base,title:J,size_bytes:4.8e10,duration:45296,video_codec:'AV1',audio_codec:'Opus',video_width:3840,video_height:2160,video_fps:60,video_kbps:18000,premium:true,origin:'encoded'};
  if(path.endsWith('/words')) return Array.from({length:60},(_,i)=>({word:'単語'+i,count:900-i*11}));
  return base;
}
function empty(path,q,base){
  if(['/api/me','/api/download-settings','/api/staging'].includes(path)) return base;
  if(path==='/api/stats/summary') return {total_bytes:0,video_count:0,duration_seconds:0,free_bytes:null,by_type:[],by_channel:[]};
  if(path==='/api/pods') return {available:true,recorders:[]};
  if(path==='/api/videos') return {total:0,items:[]};
  if(path==='/api/channels'&&globalPage.startsWith('/channels/')) return base;
  if(path==='/api/jobs/counts') return Object.fromEntries(Object.keys(base).map(k=>[k,0]));
  return Array.isArray(base)?[]:base;
}
async function install(page,mode,path){
  globalPage=path; await page.unrouteAll({behavior:'ignoreErrors'});
  if(mode==='demo') return;
  const keep=['/media','/audio']; 
  await page.route('**/api/**', async r=>{
    const s=r.request().url(); const rest=s.slice(s.indexOf('/api/')); const path=rest.split('?')[0];
    const q={getAll:k=>(rest.split('?')[1]||'').split('&').filter(x=>x.startsWith(k+'=')).map(x=>decodeURIComponent(x.slice(k.length+1))),get(k){return this.getAll(k)[0]??null}};
    if(keep.some(x=>path.endsWith(x))||path.includes('/subtitles')) return r.continue();
    if(path!=='/api/me'){ if(mode==='loading') return; if(mode==='error') return r.fulfill({status:500,contentType:'application/json',body:JSON.stringify({detail:'Internal Server Error'})}); }
    if(r.request().method()!=='GET') return r.continue();
    try{ const res=await r.fetch(); if(!res.ok()) return r.fulfill({response:res}); const base=await res.json();
      const out=mode==='loading'||mode==='error'?base:(mode==='worst'?worst:empty)(path,q,base);
      const h={'content-type':'application/json'}; if(path==='/api/jobs') h['x-total-count']=String(mode==='worst'?1240:0);
      await r.fulfill({status:200,headers:h,body:JSON.stringify(out)}); }catch(e){ try{await r.abort()}catch(_){} }
  });
}
