// BYOK gateway. No module-level credentials, jobs or cross-user model state.
const bases={openai:'https://api.openai.com/v1',claude:'https://api.anthropic.com/v1',gemini:'https://generativelanguage.googleapis.com/v1beta'};
const nano={'gemini-nano-banana-2.1':'Nano Banana 2.1','gemini-3.1-flash-image':'Nano Banana 2.0','gemini-3.1-flash-lite-image':'Nano Banana 2 Lite','gemini-3-pro-image':'Nano Banana Pro','gemini-2.5-flash-image':'Nano Banana'};
const omni={'gemini-omni-1.2-flash':'Gemini Omni 1.2 Flash','gemini-omni-1.1-flash':'Gemini Omni 1.1 Flash','gemini-omni-flash-preview':'Gemini Omni Flash Preview'};
class Fault extends Error{constructor(status,message){super(message);this.status=status}}
const need=(ok,msg,status=400)=>{if(!ok)throw new Fault(status,msg)};
const safeId=id=>typeof id==='string'&&/^[A-Za-z0-9_.:-]{1,200}$/.test(id);
const jobId=id=>typeof id==='string'&&/^[A-Za-z0-9_-]{1,300}$/.test(id);
export function classify(provider,raw){
 const id=raw.id||String(raw.name||'').replace(/^models\//,'');if(!safeId(id))return null;
 let name=raw.display_name||raw.displayName||id,type='other',adapter=false,vision=false;
 if(provider==='openai'&&/^(gpt-|o[1-9]|chatgpt-)/i.test(id)&&!/(image|audio|realtime|transcrib|tts|embedding|moderation|instruct|search|codex)/i.test(id)){type='text';adapter=true;vision=!/gpt-3|o1-mini/i.test(id)}
 if(provider==='claude'&&id.startsWith('claude-')){type='text';adapter=true;vision=true}
 if(provider==='gemini'){
  if(Object.hasOwn(nano,id)||/nano-banana|image/i.test(id)){type='image';name=nano[id]||name;adapter=Object.hasOwn(nano,id)}
  else if(Object.hasOwn(omni,id)||/omni|^veo/i.test(id)){type='video';name=omni[id]||name;adapter=Object.hasOwn(omni,id)}
  else if(id.startsWith('gemini-')&&!/(embedding|tts|audio|live|robot|computer|aqa)/i.test(id)&&(!raw.supportedGenerationMethods||raw.supportedGenerationMethods.includes('generateContent'))){type='text';adapter=true;vision=true}
 }
 return {providerID:provider,id,name,type,adapter,available:true,enabled:true,capabilities:{vision,input:vision?['image']:[]}};
}
function inlineImage(uri){const m=/^data:(image\/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=]+)$/.exec(uri||'');need(m&&m[2].length<=3_500_000,'Invalid or oversized image reference');return {mime:m[1],data:m[2]}}
function safeFile(uri){
 let u;try{u=new URL(uri)}catch{throw new Fault(502,'Invalid provider media URI')}
 need(u.origin==='https://generativelanguage.googleapis.com'&&/^\/v1beta\/files\/[A-Za-z0-9_-]+(?::download)?$/.test(u.pathname),'Unsupported provider media URI',502);
 return u.pathname.split('/').pop().replace(':download','');
}
export async function dispatch(d,key,fetcher=fetch){
 const p=d.provider;need(Object.hasOwn(bases,p),'Unknown provider');need(typeof key==='string'&&key.length>5&&key.length<=4096&&!/[\r\n]/.test(key),'Enter a valid API key',401);
 const headers={'Content-Type':'application/json','Accept':'application/json'};
 if(p==='openai')headers.Authorization='Bearer '+key;
 if(p==='claude'){headers['x-api-key']=key;headers['anthropic-version']='2023-06-01'}
 if(p==='gemini')headers['x-goog-api-key']=key;
 const call=async(path,body)=>{const response=await fetcher(bases[p]+path,{method:body===undefined?'GET':'POST',headers,body:body===undefined?undefined:JSON.stringify(body),redirect:'error',signal:AbortSignal.timeout(240000)});if(!response.ok){let message='Provider request failed';try{const x=await response.json();message=x.error?.message||message}catch{}throw new Fault(response.status,String(message).split(key).join('[redacted]').slice(0,500))}return response.json()};
 if(d.action==='catalog'){
  let models=[],cursor='';
  for(let i=0;i<30;i++){
   const path=p==='openai'?'/models':p==='claude'?'/models?limit=100'+(cursor?'&after_id='+encodeURIComponent(cursor):''):'/models?pageSize=1000'+(cursor?'&pageToken='+encodeURIComponent(cursor):'');
   const r=await call(path);models.push(...(p==='gemini'?r.models||[]:r.data||[]));cursor=p==='gemini'?r.nextPageToken:p==='claude'&&r.has_more?r.last_id:'';if(!cursor)break;
  }
  return {provider:p,connected:true,models:[...new Map(models.map(m=>classify(p,m)).filter(Boolean).map(m=>[m.id,m])).values()]};
 }
 if(d.action==='text'){
  const model=classify(p,{id:d.model});need(model?.type==='text'&&model.adapter,'Unsupported text model');
  need(typeof d.prompt==='string'&&d.prompt.length>0&&d.prompt.length<=500000&&typeof d.system==='string'&&d.system.length<=100000,'Invalid prompt');
  const imgs=(d.files||[]);need(Array.isArray(imgs)&&imgs.length<=12,'Too many reference images');const refs=imgs.map(f=>inlineImage(f.uri));
  let r,text;
  if(p==='openai'){r=await call('/responses',{model:d.model,instructions:d.system||'Respond to the user.',input:[{role:'user',content:[{type:'input_text',text:d.prompt},...imgs.map(f=>({type:'input_image',image_url:f.uri}))]}],store:false,max_output_tokens:12000});text=(r.output||[]).filter(x=>x.type==='message').flatMap(x=>x.content||[]).filter(x=>x.type==='output_text').map(x=>x.text).join('\n')}
  else if(p==='claude'){r=await call('/messages',{model:d.model,system:d.system,max_tokens:12000,messages:[{role:'user',content:[{type:'text',text:d.prompt},...refs.map(f=>({type:'image',source:{type:'base64',media_type:f.mime,data:f.data}}))]}]});text=(r.content||[]).filter(x=>x.type==='text').map(x=>x.text).join('\n')}
  else{r=await call('/models/'+encodeURIComponent(d.model)+':generateContent',{contents:[{role:'user',parts:[{text:d.prompt},...refs.map(f=>({inlineData:{mimeType:f.mime,data:f.data}}))]}],...(d.system?{systemInstruction:{parts:[{text:d.system}]}}:{}),generationConfig:{maxOutputTokens:12000}});text=(r.candidates||[]).flatMap(x=>x.content?.parts||[]).filter(x=>!x.thought).map(x=>x.text||'').join('\n')}
  need(text?.trim(),'Provider returned no assistant text',502);return {text,model:d.model};
 }
 need(p==='gemini','Media generation requires Gemini');
 if(d.action==='image'){
  need(Object.hasOwn(nano,d.model),'Unsupported image model');need(typeof d.prompt==='string'&&d.prompt.length>0&&d.prompt.length<=100000,'Invalid image prompt');
  const r=await call('/models/'+encodeURIComponent(d.model)+':generateContent',{contents:[{parts:[{text:d.prompt}]}],generationConfig:{responseModalities:['IMAGE'],imageConfig:{aspectRatio:'9:16'}}});
  const image=(r.candidates||[]).flatMap(x=>x.content?.parts||[]).find(x=>x.inlineData?.data)?.inlineData;
  need(image?.data,'No image returned',502);need(image.data.length<=3_800_000,'Generated image exceeds gateway response limit',413);return {data:image.data,mime:image.mimeType||'image/png'};
 }
 if(d.action==='video'){
  need(Object.hasOwn(omni,d.model),'Unsupported video model');need(typeof d.prompt==='string'&&d.prompt.length>0&&d.prompt.length<=100000,'Invalid video prompt');need(Number.isInteger(d.seconds)&&d.seconds>=3&&d.seconds<=10,'Invalid duration');
  const ref=inlineImage(d.reference);const body={model:d.model,input:[{type:'image',data:ref.data,mime_type:ref.mime},{type:'text',text:d.prompt}],background:true,store:true,response_format:{type:'video',aspect_ratio:'9:16',duration:d.seconds+'s',delivery:'uri'}};
  const r=await call('/interactions',body);const v=r.interaction||r;need(jobId(v.id),'Provider returned no interaction ID',502);return {id:v.id,status:v.status};
 }
 if(d.action==='poll'||d.action==='download'){
  need(jobId(d.id),'Invalid job ID');const r=await call('/interactions/'+encodeURIComponent(d.id));const v=r.interaction||r;
  if(v.status!=='completed'){need(!['failed','cancelled','canceled','incomplete','expired','requires_action'].includes(v.status),'Video generation ended: '+v.status,409);return {status:'RUNNING'}}
  const media=(v.steps||[]).filter(x=>x.type==='model_output').flatMap(x=>x.content||[]).find(x=>x.type==='video'&&(x.data||x.uri));
  need(media,'Video output missing',502);
  let binary;
  if(media.data)binary=Buffer.from(media.data,'base64');
  else{
   const file=safeFile(media.uri);const info=await call('/files/'+encodeURIComponent(file));if(info.state==='PROCESSING')return {status:'RUNNING'};need(info.state==='ACTIVE','Video file is not active',502);
   if(d.action==='poll')return {status:'COMPLETED',size:Number(info.sizeBytes)||null};
   const q=await fetcher(bases.gemini+'/files/'+encodeURIComponent(file)+':download?alt=media',{headers,redirect:'error',signal:AbortSignal.timeout(120000)});need(q.ok,'Provider video download failed',502);binary=Buffer.from(await q.arrayBuffer());
  }
  need(binary?.length>0&&binary.length<=100*1024*1024,'Invalid video output size',502);
  if(d.action==='poll')return {status:'COMPLETED',size:binary.length};
  const offset=d.offset;need(Number.isSafeInteger(offset)&&offset>=0&&offset<binary.length,'Invalid download offset');const end=Math.min(offset+2*1024*1024,binary.length);
  return {status:'COMPLETED',data:binary.subarray(offset,end).toString('base64'),next:end,total:binary.length,mime:'video/mp4'};
 }
 throw new Fault(400,'Unsupported gateway action');
}
export default async function handler(req,res){
 res.setHeader('Cache-Control','no-store');res.setHeader('X-Content-Type-Options','nosniff');
 if(req.method!=='POST')return res.status(405).json({error:'POST required'});
 const origin=req.headers.origin,host=req.headers.host;
 if(origin&&(!host||origin!=='https://'+host&&origin!=='http://'+host))return res.status(403).json({error:'Cross-origin request rejected'});
 const key=req.headers['x-nomad-provider-key'];if(typeof key!=='string')return res.status(401).json({error:'Provider key required'});
 try{const d=typeof req.body==='string'?JSON.parse(req.body):req.body;need(d&&typeof d==='object','Invalid request');return res.status(200).json(await dispatch(d,key))}
 catch(e){const message=e instanceof Fault?e.message:'Provider request failed or timed out';return res.status(e instanceof Fault?e.status:502).json({error:String(message).split(key).join('[redacted]')})}
}
