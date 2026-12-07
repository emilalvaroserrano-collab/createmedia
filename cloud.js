'use strict';
// Runs only in Vercel build. Keys live in this tab's memory, never checkpoints or localStorage.
const byokKeys=new Map(),byokImages=new Map();
const cloudKey=p=>byokKeys.get(p);
async function byok(p,action,body={},signal=S.controller?.signal,key=cloudKey(p)){
 if(!key)throw new Error('Connect '+PROVIDER_LABELS[p]+' in Settings first.');
 const response=await fetch('/api/provider',{method:'POST',headers:{'Content-Type':'application/json','X-Nomad-Provider-Key':key},body:JSON.stringify({...body,provider:p,action}),cache:'no-store',redirect:'error',signal});
 let d;try{d=await response.json()}catch{throw new Error('Cloud gateway HTTP '+response.status)}
 if(!response.ok){const e=new Error('HTTP '+response.status+': '+(d.error||'Provider error'));e.status=response.status;throw e}return d;
}
function cloudId(id){return Array.from(new TextEncoder().encode(id),b=>b.toString(16).padStart(2,'0')).join('')}
function cloudDecode(id){return new TextDecoder().decode(Uint8Array.from(id.match(/.{2}/g)||[],x=>parseInt(x,16)))}
function bytes64(s){return Uint8Array.from(atob(s),c=>c.charCodeAt(0))}
async function compactRef(data){
 if(data.length<2_500_000)return data;
 const img=new Image();img.src=data;await img.decode();const c=document.createElement('canvas');const scale=Math.min(1,1024/Math.max(img.width,img.height));c.width=Math.round(img.width*scale);c.height=Math.round(img.height*scale);c.getContext('2d').drawImage(img,0,0,c.width,c.height);return c.toDataURL('image/jpeg',.85)
}
const archivedRegistry=async()=>({providers:[{id:'hosted',label:'HostedModel-AI / HostedImagen / HostedVidgen',kind:'hosted',adapter:false},{id:'openai',label:'OpenAI',kind:'text',adapter:true},{id:'claude',label:'Claude',kind:'text',adapter:true},{id:'gemini',label:'Gemini / Nano Banana / Omni',kind:'multimodal',adapter:true},...['Grok / Grok Imagine','Veo','Kling AI','ByteDance Seedance','MiniMax Hailuo','Wan Video','Luma Ray','Cartesia TTS'].map(label=>({label,kind:'optional',adapter:false}))]});
bridge=async function(path,body,mode='json',signal=S.controller?.signal){
 if(path==='/providers/state')return {providers:studio.catalogs};
 if(path==='/providers/registry')return archivedRegistry();
 if(path==='/providers/connect'){
  const p=body.provider,key=String(body.key||'').trim();const d=await byok(p,'catalog',{},signal,key);
  byokKeys.set(p,key);return d;
 }
 if(path==='/providers/disconnect'){byokKeys.delete(body.provider);delete studio.catalogs[body.provider];if(body.provider==='gemini')byokImages.clear();return {providers:studio.catalogs}}
 if(path==='/providers/text')return byok(body.provider,'text',body,signal);
 if(path==='/providers/images/generations'){
  const d=await byok('gemini','image',{model:body.model.replace(/^gemini\//,''),prompt:body.prompt},signal);
  const id='img_job_cloud_'+crypto.randomUUID().replaceAll('-','');byokImages.set(id,new Blob([bytes64(d.data)],{type:d.mime}));return {id,status:'COMPLETED'};
 }
 if(path==='/providers/videos/generations'){
  const d=await byok('gemini','video',{model:body.model.replace(/^gemini\//,''),prompt:body.prompt,reference:await compactRef(body.reference),seconds:body.seconds},signal);
  return {id:'vid_job_cloud_'+cloudId(d.id),status:'RUNNING'};
 }
 const match=/^\/providers\/(images|videos)\/((?:img|vid)_job_cloud_([0-9a-f]+))(\/download)?$/.exec(path);
 if(match){
  const [,kind,id,encoded,download]=match;
  if(kind==='images'){const b=byokImages.get(id);if(!b)return {id,status:'FAILED',error:'Image no longer in this tab; resume to submit a fresh image.'};if(download)return b;return {id,status:'COMPLETED',progress:100}}
  const pid=cloudDecode(encoded);
  if(!download){try{const d=await byok('gemini','poll',{id:pid},signal);return {id,...d,...(d.status==='COMPLETED'?{progress:100}:{})}}catch(e){if(e.status===409)return {id,status:'FAILED',error:e.message};throw e}}
  const chunks=[];let offset=0,total=null;
  do{const d=await byok('gemini','download',{id:pid,offset},signal);if(d.status!=='COMPLETED'||!d.data||!(d.next>offset)||d.total>100*1024*1024)throw new Error('Invalid or incomplete video download');if(total!==null&&d.total!==total)throw new Error('Video size changed during download');total=d.total;chunks.push(bytes64(d.data));offset=d.next;}while(offset<total);
  return new Blob(chunks,{type:'video/mp4'});
 }
 throw new Error('This hosted endpoint requires the local bridge.');
};
connect=async function(){
 if(S.controller)return;
 studio.hostedText=[];studio.hostedMedia=[];studio.hostedErrors=['Hosted aliases require the private worker; use your own provider keys on Vercel.'];
 rebuildCatalogs();
 $('connection').textContent=Object.values(studio.catalogs).filter(x=>x.connected).length+' connected cloud provider(s) · BYOK';
 if(!studio.example)status('Connect your provider keys in Settings. Select text models and Gemini image/video models to start a live run.');
};
const baseCloudRender=renderAgentModels;
renderAgentModels=function(){
 baseCloudRender();
 const pool=S.models.filter(m=>isCloudText(m)&&m.adapter&&usable(m));
 for(const a of ROLES){
  if(agentModel(a.id)||prefs.agents[a.id]||!pool.length)continue;
  const m=a.id==='qa'?pool.find(vision)||pool[0]:pool[0];agentChoices[a.id]={key:modelKey(m),effort:''};textOptions($('model-'+a.id),modelKey(m));renderAgentEffort(a);
 }
 $('agentAvailability').textContent='Choose any connected cloud text model for each agent. The same cloud model may be reused for multiple agents.';
};
distinctOriginal=function(){const ms=originalRoles.map(a=>agentModel(a.id));if(ms.some(m=>!m))return false;const hosted=ms.filter(m=>!isCloudText(m));return new Set(hosted.map(modelKey)).size===hosted.length};
const cloudSync=syncModelButtons;
syncModelButtons=function(){cloudSync();if(studio.example||S.controller)return;const ready=ROLES.every(a=>{const m=agentModel(a.id);return m&&isCloudText(m)&&!!cloudKey(m.providerID)})&&['im','vm'].every(id=>S.local.some(m=>m.id===$(id).value&&isCloudMedia(m.id)&&m.available!==false&&m.adapter))&&!!cloudKey('gemini');$('go').disabled=!ready;$('resume').disabled=!ready||!S.run||!!S.run.done;};
const baseCloudRefresh=refreshSettings;
refreshSettings=function(){baseCloudRefresh();$('hostedStatus').textContent='Hosted defaults are retained for the private local bridge. On this public deployment use validated personal API keys.';$('videoCatalogHint').textContent='Only available Gemini Omni models with a supported adapter are selectable. Veo requires a separate compatible integration.'};
const baseCloudInit=studioInit;
studioInit=function(){
 baseCloudInit();$('hostedSave').closest('details').hidden=true;
 const note=el('p','Keys remain in this tab only and are sent over HTTPS to the selected provider gateway. Reloading the page requires reconnecting them. Generation uses your own provider quota and billing.','example-banner');
 $('keyPanels').before(note);
 const btn=el('button','Use first connected text model for all agents','secondary');btn.type='button';btn.onclick=()=>{const m=S.models.find(x=>isCloudText(x)&&x.adapter&&usable(x));if(!m){$('settingsStatus').textContent='Connect a text provider first.';return}for(const a of ROLES)$('settingsModel-'+a.id).value=modelKey(m);$('settingsStatus').textContent='Review image/video choices, then save assignments.'};$('settingsAgents').before(btn);
 if(location.pathname==='/settings')openSettings();
};
const baseCloudNew=newRun;
newRun=function(){const r=baseCloudNew();assert(r.native&&isCloudMedia(r.im),'Select supported Gemini image and Omni video models.');return r};
loadKnowledge=async function(r,id){
 r.knowledgeCache??={};if(r.knowledgeCache[id])return r.knowledgeCache[id];
 const refs=['/knowledge/ads-creatives.md','/knowledge/agents/'+ROLE_FILES[id]+'.md',...['advertising-principles','brand-identity','reference-video-library','quality-standards'].map(x=>'/knowledge/shared/'+x+'.md')];
 const result={sources:[],unavailable:[]};let budget=28000;
 for(const ref of refs){try{const resp=await fetch(ref,{signal:S.controller?.signal});if(!resp.ok)throw new Error('HTTP '+resp.status);const txt=await resp.text(),cap=Math.min(budget,ref.includes('/shared/')?3000:12000),content=txt.slice(0,cap);budget-=content.length;result.sources.push({reference:ref,content,truncated:content.length<txt.length})}catch(e){if(S.controller?.signal.aborted)throw e;result.unavailable.push({reference:ref,reason:e.message})}}
 if(r.knowledgeRef!=='/knowledge/ads-creatives.md')result.unavailable.push({reference:r.knowledgeRef,reason:'Cloud build uses the bundled knowledge base only.'});
 r.knowledgeCache[id]=result;return result;
};
// Browser-side FFmpeg keeps large clips out of Vercel function request bodies.
let wasmEngine=null;
async function cloudFF(){
 if(wasmEngine?.loaded)return wasmEngine;
 if(!window.FFmpegWASM){await new Promise((ok,no)=>{const s=document.createElement('script');s.src='/vendor/ffmpeg/ffmpeg.js';s.onload=ok;s.onerror=()=>no(new Error('FFmpeg browser library unavailable'));document.head.append(s)})}
 const ff=new window.FFmpegWASM.FFmpeg();await ff.load({coreURL:location.origin+'/vendor/core/ffmpeg-core.js',wasmURL:location.origin+'/vendor/core/ffmpeg-core.wasm'});wasmEngine=ff;return ff;
}
preflight=async function(){assert(window.WebAssembly&&window.Worker,'This browser does not support local media assembly.');assert(ROLES.every(a=>{const m=agentModel(a.id);return m&&isCloudText(m)&&cloudKey(m.providerID)}),'Reconnect text providers and select all agents.');assert(cloudKey('gemini'),'Reconnect Gemini in Settings.');status('Loading local browser FFmpeg…');await cloudFF();log('Browser FFmpeg ready; video processing stays on this device.')};
async function ffExec(ff,args){if(S.controller?.signal.aborted)throw new DOMException('Stopped','AbortError');const rc=await ff.exec(args,300000,{signal:S.controller?.signal});if(rc!==0)throw new Error('FFmpeg processing failed: '+rc)}
async function probeCloud(ff,file){const dest='probe-'+crypto.randomUUID()+'.json';try{const rc=await ff.ffprobe(['-v','error','-show_streams','-show_format','-of','json','-o',dest,file],30000,{signal:S.controller?.signal});assert(rc===0,'Media metadata inspection failed');const raw=await ff.readFile(dest,'utf8');const d=JSON.parse(raw),v=d.streams.find(x=>x.codec_type==='video');assert(v,'No video stream');return {duration:Number(v.duration||d.format.duration),width:v.width,height:v.height,has_audio:d.streams.some(x=>x.codec_type==='audio')}}finally{await ff.deleteFile(dest).catch(()=>{})}}
async function ffFile(ff,name,blob){await ff.writeFile(name,new Uint8Array(await blob.arrayBuffer()))}
async function cleanFF(ff,names){for(const n of names)await ff.deleteFile(n).catch(()=>{})}
function base64Bytes(bytes){let s='';for(let i=0;i<bytes.length;i+=8192)s+=String.fromCharCode(...bytes.subarray(i,i+8192));return btoa(s)}
localMedia=async function(path,blob,mode='json',meta={}){
 const ff=await cloudFF(),prefix='n'+crypto.randomUUID(),input=prefix+'.mp4',files=[input];
 try{
  await ffFile(ff,input,blob);const info=await probeCloud(ff,input);
  if(path==='metadata')return info;
  if(path==='inspect'){const frame=prefix+'.png';files.push(frame);await ffExec(ff,['-ss',String(Math.max(0,info.duration-.12)),'-i',input,'-frames:v','1','-vf','scale=512:-2',frame]);return {...info,frame:base64Bytes(await ff.readFile(frame))}}
  if(path==='qa-frames'){const frames=[];const count=Math.min(4,Math.max(2,meta.durations?.length||3));for(let i=0;i<count;i++){const file=prefix+'-'+i+'.jpg';files.push(file);await ffExec(ff,['-ss',String(info.duration*(i+.5)/count),'-i',input,'-frames:v','1','-vf','scale=480:-2','-q:v','4',file]);frames.push({name:'frame-'+(i+1)+'.jpg',uri:'data:image/jpeg;base64,'+base64Bytes(await ff.readFile(file))})}return {frames}}
  throw new Error('Unsupported browser media operation: '+path)
 }finally{await cleanFF(ff,files)}
};
composeLocal=async function(r){
 assert(r.native,'Cloud assembly requires native audio clips.');const ff=await cloudFF(),prefix='c'+crypto.randomUUID(),files=[],parts=[];
 const h=Math.floor(r.height/32)*32,w=h*9/16;
 try{for(let i=0;i<r.clips.length;i++){const input=prefix+'-in'+i+'.mp4',out=prefix+'-out'+i+'.mp4';files.push(input,out);await ffFile(ff,input,r.clips[i].blob);const info=await probeCloud(ff,input);assert(info.has_audio,'Clip '+(i+1)+' is missing its native audio. Regenerate or review.');await ffExec(ff,['-i',input,'-map','0:v:0','-map','0:a:0','-vf','scale='+w+':'+h+':force_original_aspect_ratio=increase,crop='+w+':'+h+',setsar=1,fps='+r.fps,'-c:v','libx264','-preset','ultrafast','-crf','20','-pix_fmt','yuv420p','-bf','0','-c:a','aac','-ar','48000','-ac','2','-af','apad','-t',String(info.duration),out]);parts.push(out);await ff.deleteFile(input).catch(()=>{})}
 const list=prefix+'.txt',final=prefix+'.mp4';files.push(list,final);await ff.writeFile(list,new TextEncoder().encode(parts.map(p=>"file '"+p+"'").join('\n')));await ffExec(ff,['-f','concat','-safe','1','-i',list,'-c','copy','-movflags','+faststart',final]);return new Blob([await ff.readFile(final)],{type:'video/mp4'});
 }finally{await cleanFF(ff,files)}
};
// No unauthenticated cloud uploads. Firebase Storage is optional and user-scoped.
firebasePersist=async function(r,slot,blob,label){
 if(!firebaseAuthUser||r.storage?.[slot]?.url)return null;
 try{const {getStorage,ref,uploadBytes,getDownloadURL}=await import('https://www.gstatic.com/firebasejs/10.12.2/firebase-storage.js');const {getApp}=await import('https://www.gstatic.com/firebasejs/10.12.2/firebase-app.js');const name='users/'+firebaseAuthUser.uid+'/runs/'+runStorageId(r)+'/'+slot+'.'+mediaExtension(blob);const file=ref(getStorage(getApp()),name);const saved=await uploadBytes(file,blob,{contentType:blob.type||'application/octet-stream'});r.storage??={};r.storage[slot]={name,size:blob.size,url:await getDownloadURL(saved.ref)};await checkpoint(r);return r.storage[slot]}catch(e){r.storage??={};r.storage[slot]={error:e.message,size:blob.size};return r.storage[slot]}
};
