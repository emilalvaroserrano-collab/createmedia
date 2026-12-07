"""Server-side session-only credential storage and provider model discovery.
No key is stored in browser localStorage, project files or returned to the UI.
"""
import base64, json, os, re, threading, time, urllib.request, urllib.error, urllib.parse, uuid
from pathlib import Path

BASES={'openai':'https://api.openai.com/v1','claude':'https://api.anthropic.com/v1','gemini':'https://generativelanguage.googleapis.com/v1beta','openrouter':'https://openrouter.ai/api/v1','kling':'https://api.klingai.com/v1','seedance':'https://api.seedance.ai/v1','hailuo':'https://api.minimax.io/v1','wan':'https://api.wanvideo.ai/v1','luma':'https://api.lumalabs.ai/dream-machine/v1','heygen':'https://api.heygen.com/v1','higsfield':'https://api.higsfield.ai/v1'}
KEYS={p:os.environ.get({'openai':'OPENAI_API_KEY','claude':'ANTHROPIC_API_KEY','gemini':'GEMINI_API_KEY','openrouter':'OPENROUTER_API_KEY','kling':'KLING_API_KEY','seedance':'SEEDANCE_API_KEY','hailuo':'HAILUO_API_KEY','wan':'WAN_API_KEY','luma':'LUMA_API_KEY','heygen':'HEYGEN_API_KEY','higsfield':'HIGGSFIELD_API_KEY'}[p],'') for p in BASES}
CATALOG={p:[] for p in BASES}; VALID={p:False for p in BASES}; LOCK=threading.RLock(); JOBS={}
NANO={'gemini-nano-banana-2.1':'Nano Banana 2.1','gemini-3.1-flash-image':'Nano Banana 2.0','gemini-3.1-flash-lite-image':'Nano Banana 2 Lite','gemini-3-pro-image':'Nano Banana Pro','gemini-2.5-flash-image':'Nano Banana'}
OMNI={'gemini-omni-1.2-flash':'Gemini Omni 1.2 Flash','gemini-omni-1.1-flash':'Gemini Omni 1.1 Flash','gemini-omni-flash-preview':'Gemini Omni Flash Preview'}
# Extensible provider/model registry. 'adapter' True means a live server-side generation route exists;
# the rest are integration-ready and require additional adapters plus live validation.
REGISTRY={
 'hosted':{'label':'HostedModel-AI','kind':'text','adapter':True},
 'openai':{'label':'OpenAI','kind':'text','adapter':True},
 'claude':{'label':'Claude','kind':'text','adapter':True},
 'gemini':{'label':'Google Gemini','kind':'text','adapter':True},
 'openrouter':{'label':'OpenRouter','kind':'text','adapter':True},
 'grok':{'label':'xAI Grok / Grok Imagine','kind':'image','adapter':False},
 'veo':{'label':'Google Veo','kind':'video','adapter':True},
 'kling':{'label':'Kling AI','kind':'video','adapter':True},
 'seedance':{'label':'ByteDance Seedance','kind':'video','adapter':True},
 'hailuo':{'label':'MiniMax Hailuo','kind':'video','adapter':True},
 'wan':{'label':'Wan Video','kind':'video','adapter':True},
 'luma':{'label':'Luma Ray','kind':'video','adapter':True},
  'heygen':{'label':'HeyGen','kind':'video','adapter':True},
  'higsfield':{'label':'Higgsfield','kind':'video','adapter':True},
 'cartesia':{'label':'Cartesia TTS','kind':'audio','adapter':False},
}
def registry():
    return [{'id':k,**v} for k,v in REGISTRY.items()]
class ProviderError(Exception):
    def __init__(self,status,msg):self.status=status;super().__init__(msg)
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
OPENER=urllib.request.build_opener(NoRedirect())
def redact(msg):
    for k in list(KEYS.values()):
        if k:msg=str(msg).replace(k,'[redacted]')
    return str(msg)
def api(p,path,key,body=None,method=None,timeout=210):
    if p not in BASES or not path.startswith('/'):raise ProviderError(400,'Unknown provider route')
    headers={'Accept':'application/json','Content-Type':'application/json'}
    if p=='openai':headers['Authorization']='Bearer '+key
    elif p=='openrouter':headers['Authorization']='Bearer '+key
    elif p=='claude':headers.update({'x-api-key':key,'anthropic-version':'2023-06-01'})
    else:
        headers['x-goog-api-key']=key
        if path.startswith('/interactions'):headers['Api-Revision']='2026-05-20'
    req=urllib.request.Request(BASES[p]+path,headers=headers,data=None if body is None else json.dumps(body).encode(),method=method or ('POST' if body is not None else 'GET'))
    try:
        with OPENER.open(req,timeout=timeout) as resp:return json.load(resp)
    except urllib.error.HTTPError as e:
        raw=e.read(12000).decode('utf-8','replace')
        try:raw=json.loads(raw).get('error',{}).get('message',raw)
        except Exception:pass
        raise ProviderError(e.code,str(raw).replace(key,'[redacted]')[:800]) from None
    except (OSError,ValueError) as e:raise ProviderError(502,str(e).replace(key,'[redacted]')[:800]) from None

def entry(p,raw):
    mid=raw.get('id') or raw.get('name','').removeprefix('models/')
    if not mid or not re.fullmatch(r'[A-Za-z0-9_.:-]+',mid):return None
    name=raw.get('display_name') or raw.get('displayName') or mid
    kind='other';adapter=False;vision=False
    low=mid.lower()
    if p=='claude' and low.startswith('claude-'):kind='text';adapter=True;vision=True
    if p=='openai' and re.match(r'^(gpt-|o[1-9]|chatgpt-)',low) and not re.search(r'(?i)(image|audio|realtime|transcrib|tts|embedding|moderation|instruct|search|codex)',low):kind='text';adapter=True;vision=not ('gpt-3' in low or 'o1-mini' in low)
    if p=='openrouter' and not re.search(r'(?i)(embedding|tts|audio|moderation|search|codex|:text$)',low) and '/' in low:kind='text';adapter=True;vision=True
    if p=='gemini':
        methods=raw.get('supportedGenerationMethods',[])
        if mid in NANO or 'nano-banana' in low or 'image' in low and low.startswith('gemini-'):
            kind='image';name=NANO.get(mid,name);adapter=mid in NANO
        elif 'imagen' in low:kind='image';adapter=False
        elif 'omni' in low or low.startswith('veo'):
            kind='video';name=OMNI.get(mid,name);adapter=mid in OMNI
        elif low.startswith('gemini-') and not re.search(r'(embedding|tts|audio|live|robot|computer|aqa)',low) and (not methods or 'generateContent' in methods):kind='text';adapter=True;vision=True
    return {'providerID':p,'id':mid,'name':name,'type':kind,'adapter':adapter,'available':True,'enabled':True,'capabilities':{'vision':vision,'input':['image'] if vision else []}}

def discover(p,key):
    if p not in BASES:raise ProviderError(400,'Unsupported provider')
    if not key or len(key)>4096:raise ProviderError(400,'Enter a valid API key')
    out=[];cursor='';seen=set()
    try:
        for _ in range(30):
            if p=='gemini':path='/models?pageSize=1000'+('&pageToken='+urllib.parse.quote(cursor,safe='') if cursor else '')
            elif p=='claude':path='/models?limit=100'+('&after_id='+urllib.parse.quote(cursor,safe='') if cursor else '')
            else:path='/models'
            d=api(p,path,key,timeout=35)
            rows=d.get('models',[]) if p=='gemini' else d.get('data',[])
            if not isinstance(rows,list):raise ProviderError(502,'Invalid model catalog response')
            for row in rows:
                x=entry(p,row)
                if x and x['id'] not in seen:out.append(x);seen.add(x['id'])
            cursor=d.get('nextPageToken','') if p=='gemini' else (d.get('last_id','') if p=='claude' and d.get('has_more') else '')
            if not cursor:break
    except ProviderError as e:
        if e.status==404:
            pass  # Some providers (e.g. Luma, HeyGen) do not expose a /models endpoint
        else:raise
    with LOCK:KEYS[p]=key;CATALOG[p]=out;VALID[p]=True
    return {'provider':p,'connected':True,'models':out}

def state():
    with LOCK:return {'providers':{p:{'connected':VALID[p],'keyConfigured':bool(KEYS[p]),'models':CATALOG[p]} for p in BASES}}

def disconnect(p):
    if p not in BASES:raise ProviderError(400,'Unknown provider')
    with LOCK:KEYS[p]='';CATALOG[p]=[];VALID[p]=False

def selected(p,mid,kind):
    with LOCK:
        key=KEYS.get(p,''); found=next((x for x in CATALOG.get(p,[]) if x['id']==mid and x['type']==kind and x['adapter']),None)
        if not key or not VALID.get(p) or not found:raise ProviderError(409,'Validate provider and select a model supported by this adapter first')
        return key,found

def data_image(uri):
    m=re.fullmatch(r'data:(image/(?:png|jpeg|webp));base64,([A-Za-z0-9+/=\r\n]+)',uri or '')
    if not m:raise ProviderError(400,'Expected a base64 image reference')
    if len(m[2])>24*1024*1024:raise ProviderError(413,'Image reference too large')
    return m[1],m[2]

def text_generate(d):
    p=d.get('provider');mid=d.get('model');key,model=selected(p,mid,'text');prompt=d.get('prompt','');system=d.get('system','');images=d.get('files',[])
    if not isinstance(prompt,str) or not prompt or len(prompt)>1000000 or not isinstance(system,str) or len(images)>20:raise ProviderError(400,'Invalid generation input')
    if p=='openai':
        parts=[{'type':'input_text','text':prompt}]+[{'type':'input_image','image_url':f['uri']} for f in images]
        r=api(p,'/responses',key,{'model':mid,'instructions':system or 'Respond to the user.','input':[{'role':'user','content':parts}],'store':False,'max_output_tokens':12000})
        text='\n'.join(c.get('text','') for item in r.get('output',[]) if item.get('type')=='message' for c in item.get('content',[]) if c.get('type')=='output_text')
    elif p=='openrouter':
        parts=[{'type':'text','text':prompt}]+[{'type':'image_url','image_url':{'url':f['uri']}} for f in images]
        r=api(p,'/chat/completions',key,{'model':mid,'messages':[{'role':'user','content':parts}],'max_tokens':12000})
        text=r.get('choices',[{}])[0].get('message',{}).get('content','') or ''
    elif p=='claude':
        parts=[{'type':'text','text':prompt}]
        for f in images:
            mime,b64=data_image(f['uri']);parts.append({'type':'image','source':{'type':'base64','media_type':mime,'data':b64}})
        r=api(p,'/messages',key,{'model':mid,'system':system,'max_tokens':12000,'messages':[{'role':'user','content':parts}]})
        text='\n'.join(c.get('text','') for c in r.get('content',[]) if c.get('type')=='text')
    else:
        parts=[{'text':prompt}]
        for f in images:
            mime,b64=data_image(f['uri']);parts.append({'inlineData':{'mimeType':mime,'data':b64}})
        body={'contents':[{'role':'user','parts':parts}],'generationConfig':{'maxOutputTokens':12000}}
        if system:body['systemInstruction']={'parts':[{'text':system}]}
        r=api(p,'/models/'+urllib.parse.quote(mid,safe='')+':generateContent',key,body)
        text='\n'.join(c.get('text','') for item in r.get('candidates',[]) for c in item.get('content',{}).get('parts',[]) if not c.get('thought'))
    if not text.strip():raise ProviderError(502,'Provider returned no assistant text')
    return {'text':text,'model':mid}

def media_job(kind,d):
    p=d.get('provider','gemini');mid=d.get('model','').removeprefix(p+'/').removeprefix('gemini/');key,model=selected(p,mid,'image' if kind=='images' else 'video')
    prompt=d.get('prompt',''); assert isinstance(prompt,str) and prompt and len(prompt)<100000,'Invalid media prompt'
    ident=('img' if kind=='images' else 'vid')+'_job_cloud_'+uuid.uuid4().hex
    record={'id':ident,'status':'QUEUED','kind':kind,'model':mid,'provider':p,'created':time.time()}
    with LOCK:JOBS[ident]=record
    def work():
        try:
            with LOCK:record['status']='RUNNING'
            fmt={'type':'image' if kind=='images' else 'video','aspect_ratio':'9:16'}
            content=[{'type':'text','text':prompt}];body={'model':mid,'input':content,'response_format':fmt}
            if kind=='videos':
                mime,b64=data_image(d.get('reference',''));content.insert(0,{'type':'image','data':b64,'mime_type':mime});body['generation_config']={'video_config':{'task':'image_to_video'}}
            if p=='gemini':
                result=api(p,'/interactions',key,body,timeout=480)
                interaction=result.get('interaction',result); iid=interaction.get('id')
                with LOCK:record['provider_id']=iid
                deadline=time.time()+900
                while interaction.get('status') in ('in_progress','queued','running','pending','requires_action') and iid and time.time()<deadline:
                    time.sleep(4);poll=api(p,'/interactions/'+urllib.parse.quote(iid,safe=''),key,timeout=60);interaction=poll.get('interaction',poll)
                wanted=fmt['type']; item=None
                for step in interaction.get('steps',[]):
                    if step.get('type')=='model_output':
                        for c in step.get('content',[]):
                            if c.get('type')==wanted and c.get('data'):item=c
                if not item:raise ProviderError(502,'Provider did not return inline '+wanted+' bytes; inspect the provider interaction '+str(iid or ''))
                binary=base64.b64decode(item['data'],validate=True)
                if not binary:raise ProviderError(502,'Empty media result')
                with LOCK:record.update(status='COMPLETED',data=binary,mime=item.get('mime_type','image/png' if wanted=='image' else 'video/mp4'),progress=100)
            else:
                raise ProviderError(501,f'{p} media generation adapter not yet implemented; key validation and catalog listing are available')
        except Exception as exc:
            with LOCK:record.update(status='FAILED',error=redact(str(exc)).replace(key,'[redacted]')[:1000])
    threading.Thread(target=work,daemon=True).start();return {'id':ident,'status':'QUEUED'}

def job(ident,download=False):
    with LOCK:
        r=JOBS.get(ident)
        if not r:raise ProviderError(404,'Cloud job not found. Local bridge restart clears cloud jobs.')
        if download:
            if r['status']!='COMPLETED':raise ProviderError(409,'Media not ready')
            return r['data'],r['mime']
        return {k:v for k,v in r.items() if k not in ('data','mime')}
