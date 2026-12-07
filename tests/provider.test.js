import {test} from 'node:test';
import assert from 'node:assert/strict';
import {dispatch,classify} from '../api/provider.js';
const key='test-secret-not-real';
function mock(queue,calls=[]){return async(url,opts)=>{calls.push({url,opts,body:opts.body?JSON.parse(opts.body):undefined});assert(queue.length,'unexpected request');const next=queue.shift();return new Response(JSON.stringify(next.body||next),{status:typeof next.status==='number'?next.status:200,headers:{'Content-Type':'application/json'}})}}
test('catalog uses supplied key and separates supported from unavailable models',async()=>{
 const calls=[];const r=await dispatch({provider:'gemini',action:'catalog'},key,mock([{models:[{name:'models/gemini-3.1-flash-image'},{name:'models/gemini-omni-1.2-flash'},{name:'models/veo-3.1'}],nextPageToken:'page'},{models:[{name:'models/gemini-3.1-flash',supportedGenerationMethods:['generateContent']}]}],calls));
 assert.deepEqual(r.models.map(x=>[x.type,x.adapter]),[['image',true],['video',true],['video',false],['text',true]]);
 assert.equal(calls[0].opts.headers['x-goog-api-key'],key);assert.ok(calls[1].url.includes('pageToken=page'));assert.ok(!JSON.stringify(r).includes(key));
});
test('OpenAI and Claude text use the selected account and actual model',async()=>{
 for(const provider of ['openai','claude']){
  const calls=[],model=provider==='openai'?'gpt-test':'claude-test';
  const response=provider==='openai'?{output:[{type:'message',content:[{type:'output_text',text:'real output'}]}]}:{content:[{type:'text',text:'real output'}]};
  const r=await dispatch({provider,action:'text',model,prompt:'Generate strategy',system:'Return JSON'},key,mock([response],calls));
  assert.equal(r.text,'real output');assert.equal(calls[0].body.model,model);assert.equal(calls[0].opts.headers[provider==='openai'?'Authorization':'x-api-key'],provider==='openai'?'Bearer '+key:key);
 }
});
test('Gemini image and video calls include reference and exact planned duration',async()=>{
 const calls=[];const image=await dispatch({provider:'gemini',action:'image',model:'gemini-3.1-flash-image',prompt:'Opening frame'},key,mock([{candidates:[{content:{parts:[{inlineData:{data:'AAAA',mimeType:'image/png'}}]}}]}],calls));
 assert.equal(image.data,'AAAA');assert.equal(calls[0].body.generationConfig.imageConfig.aspectRatio,'9:16');
 const job=await dispatch({provider:'gemini',action:'video',model:'gemini-omni-1.2-flash',prompt:'Continue the scene',reference:'data:image/png;base64,AAAA',seconds:7},key,mock([{id:'v1_job',status:'in_progress'}],calls));
 assert.equal(job.id,'v1_job');assert.equal(calls[1].body.response_format.duration,'7s');assert.equal(calls[1].body.background,true);assert.equal(calls[1].body.input[0].data,'AAAA');
});
test('video retrieval is bounded and does not depend on server process memory',async()=>{
 const data=Buffer.alloc(3*1024*1024,123).toString('base64');const result={status:'completed',steps:[{type:'model_output',content:[{type:'video',data}]}]};
 const poll=await dispatch({provider:'gemini',action:'poll',id:'v1_job'},key,mock([result]));assert.equal(poll.size,3*1024*1024);
 const first=await dispatch({provider:'gemini',action:'download',id:'v1_job',offset:0},key,mock([result]));assert.equal(Buffer.from(first.data,'base64').length,2*1024*1024);
 const last=await dispatch({provider:'gemini',action:'download',id:'v1_job',offset:first.next},key,mock([result]));assert.equal(last.next,last.total);
});
test('invalid keys and unsupported models fail, errors redact the supplied key',async()=>{
 await assert.rejects(dispatch({provider:'openai',action:'catalog'},key,mock([{status:401,body:{error:{message:'bad '+key}}}])),e=>e.status===401&&!e.message.includes(key));
 await assert.rejects(dispatch({provider:'gemini',action:'video',model:'veo-unknown',prompt:'test'},key,mock([])),/Unsupported video model/);
 await assert.rejects(dispatch({provider:'evil',action:'catalog'},key,mock([])),/Unknown provider/);
});
