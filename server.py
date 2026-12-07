
import re, base64, json, sys, urllib.request, urllib.error, urllib.parse, http.server, socket, os, time, uuid
from pathlib import Path
import subprocess, tempfile, shutil, textwrap
# Hosted model aliases map to the original services. Credentials are never bundled.
ROOT=Path(__file__).resolve().parent
import ast, mimetypes, provider_gateway as providers
CONF={'oc':os.environ.get('OPENCODE_BASE_URL', 'https://35-254-154-83.sslip.io'), 'media':os.environ.get('MEDIA_API_BASE_URL', 'http://127.0.0.1:7865'), 'username':os.environ.get('OPENCODE_USERNAME',os.environ.get('OPENCODE_SERVER_USERNAME','opencode')), 'pw':os.environ.get('OPENCODE_SERVER_PASSWORD','8c5351d0e8d99b4f5f51389db0158d07e89c565eccab4bd1'), 'token':'', 'agent':os.environ.get('OPENCODE_AGENT','nomadguard-strategy'), 'provider_id':os.environ.get('OPENCODE_PROVIDER_ID','openrouter'), 'model_id':os.environ.get('OPENCODE_MODEL_ID','openrouter/free'), 'free_models_only':os.environ.get('AI_FREE_MODELS_ONLY','true').lower()=='true', 'streaming_enabled':os.environ.get('AI_STREAMING_ENABLED','true').lower()=='true'}
# Optional explicit migration from the user's existing local HTML. Parse literals only; never execute embedded code.
if os.environ.get('NOMADGEN_HOSTED_CONFIG'):
    src=Path(os.environ['NOMADGEN_HOSTED_CONFIG']).expanduser().read_text(encoding='utf-8')
    match=re.search(r'<!-- NOMADGEN_LOCAL_BRIDGE_BEGIN\n(.*?)\nNOMADGEN_LOCAL_BRIDGE_END',src,re.S)
    if not match:raise RuntimeError('No original hosted configuration found')
    for node in ast.parse(base64.b64decode(match[1]).decode()).body:
        if isinstance(node,ast.Assign) and any(isinstance(x,ast.Name) and x.id=='CONF' for x in node.targets):
            original=ast.literal_eval(node.value)
            CONF.update({k:original[k] for k in CONF if k in original});break

CONF['pw']=os.environ.get('OPENCODE_SERVER_PASSWORD',CONF['pw']);CONF['token']=os.environ.get('MEDIA_API_TOKEN',CONF['token'])
# Fallback: read media proxy token from hostedvidgen local bridge token file
if not CONF['token']:
    tok_file=Path.home()/'.config'/'hostedvidgen'/'proxy-token'
    if tok_file.is_file():
        CONF['token']=tok_file.read_text(encoding='utf-8').strip()
PORT = int(os.environ.get('NOMADGEN_PORT','8080'))
HOST = '127.0.0.1'
ORIGIN = f'http://{HOST}:{PORT}'
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
page=(ROOT/'index.html').read_bytes()
secrets=[CONF['pw'],CONF['token'],base64.b64encode((CONF['username']+':'+CONF['pw']).encode()).decode()]
def scrub(s):
    for secret in secrets:
        if secret:s=s.replace(secret,'[redacted]')
    return providers.redact(s)
def binary_tool(name):
    return shutil.which(name) or next((x for x in ['/opt/homebrew/bin/'+name,'/usr/local/bin/'+name] if os.access(x,os.X_OK)),None)
def run_tool(args,timeout=120):
    result=subprocess.run(args,capture_output=True,timeout=timeout)
    if result.returncode:raise RuntimeError(Path(args[0]).name+': '+result.stderr.decode('utf-8','replace')[-1800:])
    return result.stdout
# Public Firebase web configuration for beatrice-os. Storage writes run through the local gcloud login;
# the browser never receives an OAuth token or service-account key.
FIREBASE_CONFIG={
    'apiKey':'AIzaSyCm9fMcbhiPwy7xmZCjO8V83uaZNScES64',
    'authDomain':'beatrice-os.firebaseapp.com',
    'databaseURL':'https://beatrice-os-default-rtdb.europe-west1.firebasedatabase.app',
    'projectId':'beatrice-os',
    'storageBucket':'beatrice-os.firebasestorage.app',
    'messagingSenderId':'112636717363',
    'appId':'1:112636717363:web:202bf0eb68ed80acb93646',
    'measurementId':'G-Q82BHFCNZT',
}
FIREBASE_BUCKET=os.environ.get('NOMADGEN_FIREBASE_BUCKET',FIREBASE_CONFIG['storageBucket'])
FIREBASE_PREFIX=os.environ.get('NOMADGEN_FIREBASE_PREFIX','studio')
_firebase_token={'value':'','expires':0.0}
def gcloud_tool():
    candidates=[shutil.which('gcloud'),str(Path.home()/'google-cloud-sdk/bin/gcloud'),'/opt/homebrew/bin/gcloud','/usr/local/bin/gcloud','/opt/google-cloud-sdk/bin/gcloud']
    return next((x for x in candidates if x and os.access(x,os.X_OK)),None)
def firebase_access_token():
    static=os.environ.get('NOMADGEN_FIREBASE_ACCESS_TOKEN','').strip()
    if static:return static
    now=time.time()
    if _firebase_token['value'] and _firebase_token['expires']>now+60:return _firebase_token['value']
    gcloud=gcloud_tool()
    if not gcloud:raise RuntimeError('Firebase Storage needs the gcloud CLI. Install it, then run: gcloud auth login')
    errors=[]
    for args in (['auth','print-access-token'],['auth','application-default','print-access-token']):
        try:result=subprocess.run([gcloud]+args,capture_output=True,timeout=60,text=True)
        except (OSError,subprocess.TimeoutExpired) as e:errors.append(str(e));continue
        token=result.stdout.strip().splitlines()[-1].strip() if result.stdout.strip() else ''
        if result.returncode==0 and token:
            _firebase_token.update(value=token,expires=now+50*60);return token
        errors.append((result.stderr or result.stdout).strip()[-400:])
    raise RuntimeError('Firebase Storage authentication failed. Run: gcloud auth login'+((': '+' '.join(x for x in errors if x)) if errors else ''))
def firebase_request(url,data=None,method='GET',content_type='application/json',timeout=180):
    token=firebase_access_token()
    req=urllib.request.Request(url,data=data,method=method,headers={'Authorization':'Bearer '+token,'Content-Type':content_type,'User-Agent':'NomadGen/4'})
    try:
        with opener.open(req,timeout=timeout) as response:return response.read(),response.headers.get('Content-Type','')
    except urllib.error.HTTPError as e:
        detail=e.read().decode('utf-8','replace')[:1200]
        try:detail=json.loads(detail).get('error',{}).get('message') or detail
        except (ValueError,AttributeError):pass
        raise RuntimeError(f'Firebase Storage HTTP {e.code}: {detail}')
def firebase_upload(data,name,content_type='application/octet-stream',metadata=None):
    name=urllib.parse.unquote(name or '').strip().lstrip('/')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,240}',name) or '..' in name.split('/'):
        raise ValueError('Invalid Firebase object path')
    if not name.startswith(FIREBASE_PREFIX+'/'):
        name=FIREBASE_PREFIX+'/'+name
    if not data:raise ValueError('Empty Firebase upload')
    bucket=urllib.parse.quote(FIREBASE_BUCKET,safe='')
    query=urllib.parse.urlencode({'uploadType':'media','name':name})
    raw,ct=firebase_request(f'https://storage.googleapis.com/upload/storage/v1/b/{bucket}/o?{query}',data,'POST',content_type or 'application/octet-stream')
    object_path=urllib.parse.quote(name,safe='')
    token=str(uuid.uuid4())
    meta={'firebaseStorageDownloadTokens':token}
    if isinstance(metadata,dict):
        for key,value in metadata.items():
            if isinstance(key,str) and re.fullmatch(r'[A-Za-z0-9_-]{1,40}',key) and isinstance(value,(str,int,float,bool)):
                meta[key]=str(value)[:500]
    body=json.dumps({'metadata':meta,'cacheControl':'public, max-age=31536000'}).encode()
    firebase_request(f'https://storage.googleapis.com/storage/v1/b/{bucket}/o/{object_path}',body,'PATCH')
    download=f'https://firebasestorage.googleapis.com/v0/b/{urllib.parse.quote(FIREBASE_BUCKET,safe="")}/o/{object_path}?alt=media&token={token}'
    return {'bucket':FIREBASE_BUCKET,'name':name,'gs':'gs://'+FIREBASE_BUCKET+'/'+name,'url':download,'contentType':content_type or 'application/octet-stream','size':len(data)}

def inspect_video(path,ffmpeg,ffprobe,include_frame=True):
    data=json.loads(run_tool([ffprobe,'-v','error','-select_streams','v:0','-show_entries','stream=width,height,duration:format=duration','-of','json',str(path)]))
    stream=data['streams'][0];duration=float(stream.get('duration') or data['format']['duration'])
    if not 0<duration<600:raise ValueError('Invalid video duration')
    info={'duration':duration,'width':stream['width'],'height':stream['height']}
    if not include_frame:
        audio=json.loads(run_tool([ffprobe,'-v','error','-select_streams','a','-show_entries','stream=codec_type','-of','json',str(path)]))
        info['has_audio']=bool(audio.get('streams'));return info
    cmd=[ffmpeg,'-nostdin','-v','error']
    tail=['-i',str(path),'-an','-vf','reverse','-frames:v','1','-f','image2pipe','-vcodec','png','pipe:1']
    try:frame=run_tool(cmd+['-sseof','-1']+tail)
    except RuntimeError:frame=b''
    if not frame:
        if duration>30:raise RuntimeError('No decoded last frame in final second')
        frame=run_tool(cmd+tail)
    if not frame.startswith(b'\x89PNG\r\n\x1a\n'):raise RuntimeError('No decoded last frame')
    info['frame']=base64.b64encode(frame).decode();return info
def overlay_font():
    paths=['/System/Library/Fonts/Helvetica.ttc','/System/Library/Fonts/Supplemental/Arial Bold.ttf','/System/Library/Fonts/Supplemental/Arial.ttf','/System/Library/Fonts/SFNS.ttf','/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf','/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf']
    return next((p for p in paths if os.path.isfile(p)),None)
def editorial_filter(overlays,i,count,seconds,width,height,folder):
    if not overlays:return ''
    font=overlay_font()
    if not font:raise ValueError('No compatible editorial font found')
    font_copy=folder/'overlay-font.ttf'
    if not font_copy.exists():shutil.copyfile(font,font_copy)
    # Paths originate in our temporary directory. Escape ffmpeg path syntax, not user copy.
    def esc(path):return str(path).replace('\\','\\\\').replace(':','\\:').replace("'","\\'").replace(',','\\,')
    def draw(key,copy,y,size,when,color='white'):
        if not copy:return ''
        f=folder/f'{key}.txt';f.write_text(copy,encoding='utf-8')
        return f",drawtext=fontfile='{esc(font_copy)}':textfile='{esc(f)}':expansion=none:fontcolor={color}:fontsize={size}:line_spacing=6:x=(w-tw)/2:y={y}:shadowcolor=black@0.65:shadowx=1:shadowy=2:enable='{when}'"
    def wrap(s,n):return '\n'.join(textwrap.wrap(' '.join(s.split()),width=n,break_long_words=True,break_on_hyphens=False))
    if i==0 and overlays.get('hook'):
        when=f'lt(t,{min(2.5,seconds)})';size=max(20,round(width*.055))
        return f",drawbox=x=0:y={round(height*.10)}:w=iw:h={round(height*.19)}:color=black@0.52:t=fill:enable='{when}'"+draw('hook',wrap(overlays['hook'],24),round(height*.13),size,when)
    if i==count-1:
        when=f"gte(t,{max(0,seconds-float(overlays['end_seconds']))})";size=max(24,round(width*.065))
        return (f",drawbox=x=0:y={round(height*.55)}:w=iw:h={round(height*.34)}:color=0x091724@0.88:t=fill:enable='{when}'"+draw('brand',wrap(overlays['brand'],24),round(height*.58),size,when,'0x91ffec')+draw('headline',wrap(overlays['headline'],29),round(height*.66),max(18,round(width*.045)),when)+draw('cta',wrap(overlays['cta'],29),round(height*.78),max(18,round(width*.042)),when))
    return ''
def extract_qa_frames(path,durations,ffmpeg,ffprobe):
    info=inspect_video(path,ffmpeg,ffprobe,False); total=info['duration'];starts=[sum(durations[:i]) for i in range(len(durations))]
    times=[(0.35,'S1 opening'),(1.5,'S1 hook')]+[(start+d/2,f'S{i+1} midpoint') for i,(start,d) in enumerate(zip(starts,durations))]+[(total-0.35,f'S{len(durations)} end card')]
    result=[]
    for t,label in times:
        t=max(0,min(t,total-.05));img=run_tool([ffmpeg,'-nostdin','-v','error','-ss',str(t),'-i',str(path),'-an','-vf','scale=360:-2','-frames:v','1','-f','image2pipe','-vcodec','mjpeg','-q:v','3','pipe:1'],timeout=30)
        if not img.startswith(b'\xff\xd8'):raise RuntimeError(f'Could not decode QA frame at {t:.2f}s')
        result.append({'name':f'{label} {t:.2f}s.jpg','uri':'data:image/jpeg;base64,'+base64.b64encode(img).decode()})
    return {'frames':result}
def compose_videos(paths,durations,fps,width,height,folder,ffmpeg,overlays=None,pngs=None,per_scene=False):
    normalized=[]
    for i,(source,seconds) in enumerate(zip(paths,durations)):
        out=folder/f'cut{i}.mp4'
        vf=f'scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height},setsar=1,setpts=PTS-STARTPTS,fps={fps},tpad=stop_mode=clone:stop_duration={seconds},setpts=N/({fps}*TB)'
        cmd=[ffmpeg,'-nostdin','-v','error','-y','-i',str(source)]
        layers=[]
        if pngs and per_scene:
            hold=min(2.5,seconds if i<len(paths)-1 else max(0,seconds-float(overlays['end_seconds'])))
            if hold>0:layers.append((pngs[i],f'lt(t,{hold})'))
            if i==len(paths)-1:layers.append((pngs[-1],f"gte(t,{max(0,seconds-float(overlays['end_seconds']))})"))
        elif pngs:
            if i==0:layers.append((pngs[0],f'lt(t,{min(2.5,seconds)})'))
            if i==len(paths)-1:layers.append((pngs[1],f"gte(t,{max(0,seconds-float(overlays['end_seconds']))})"))
        if layers:
            for png,_ in layers:cmd+=['-i',str(png)]
            graph=f'[0:v]{vf}[base]';last='base'
            for k,(_,when) in enumerate(layers,1):
                label='v' if k==len(layers) else 'layer'+str(k);graph+=f";[{last}][{k}:v]overlay=0:0:eof_action=repeat:enable='{when}'[{label}]";last=label
            cmd+=['-filter_complex_threads','1','-filter_complex',graph,'-map','[v]']
        else:
            if overlays and not pngs:vf+=editorial_filter(overlays,i,len(paths),seconds,width,height,folder)
            cmd+=['-map','0:v:0','-vf',vf]
        run_tool(cmd+['-an','-frames:v',str(seconds*fps),'-r',str(fps),'-fps_mode','cfr','-c:v','libx264','-bf','0','-preset','fast','-crf','18','-pix_fmt','yuv420p',str(out)])
        normalized.append(out)
    listing=folder/'concat.txt';listing.write_text(''.join(f'file {x.name}\n' for x in normalized))
    out=folder/'final.mp4';run_tool([ffmpeg,'-nostdin','-v','error','-y','-f','concat','-safe','1','-i',str(listing),'-c','copy','-movflags','+faststart',str(out)])
    return out


# Explicitly configured public reference only; never forward upstream credentials.
import ssl, http.client, ipaddress
from html.parser import HTMLParser
class ReferenceText(HTMLParser):
    def __init__(self):super().__init__();self.parts=[];self.skip=0
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style','noscript'):self.skip+=1
        elif tag in ('p','br','h1','h2','h3','li','section','article','div'):self.parts.append('\n')
    def handle_endtag(self,tag):
        if tag in ('script','style','noscript'):self.skip=max(0,self.skip-1)
    def handle_data(self,data):
        if not self.skip:self.parts.append(data)
def reference_read(ref):
    limit=48000
    if ref.startswith('/knowledge/'):
        root=(Path(sys.argv[1]).resolve().parent/'knowledge').resolve()
        path=(root/ref[len('/knowledge/'):]).resolve()
        if not path.is_relative_to(root) or path.suffix.lower() not in ('.md','.txt'):raise ValueError('Invalid local knowledge path')
        with path.open('rb') as f:raw=f.read(limit+1)
        return raw[:limit].decode('utf-8','replace'),len(raw)>limit
    u=urllib.parse.urlsplit(ref)
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.port not in (None,443):raise ValueError('Use a public HTTPS reference URL or /knowledge/*.md')
    addresses=socket.getaddrinfo(u.hostname,443,type=socket.SOCK_STREAM)
    ips=[a[4][0] for a in addresses]
    if not ips or any(not ipaddress.ip_address(ip).is_global for ip in ips):raise ValueError('Private or non-public reference destination rejected')
    class PinnedHTTPS(http.client.HTTPSConnection):
        def connect(self):self.sock=self._context.wrap_socket(socket.create_connection((ips[0],443),timeout=6),server_hostname=u.hostname)
    conn=PinnedHTTPS(u.hostname,443,timeout=8,context=ssl.create_default_context())
    try:
        conn.request('GET',urllib.parse.urlunsplit(('', '', u.path or '/',u.query,'')),headers={'Accept':'text/plain,text/markdown,text/html','User-Agent':'NomadGen-Knowledge/1.0','Accept-Encoding':'identity'})
        response=conn.getresponse()
        if response.status!=200:raise ValueError('Reference HTTP '+str(response.status)+' (redirects not followed)')
        ctype=response.getheader('Content-Type','').split(';')[0].strip().lower()
        if ctype not in ('text/plain','text/markdown','text/x-markdown','text/html','application/octet-stream'):raise ValueError('Unsupported reference content type: '+ctype)
        raw=response.read(limit+1);txt=raw[:limit].decode('utf-8','replace')
        if ctype=='text/html':parser=ReferenceText();parser.feed(txt);txt=' '.join(''.join(parser.parts).split())
        return txt,len(raw)>limit
    finally:conn.close()
def load_references(master,role):
    allowed={'audience-intelligence','creative-strategy','creative-direction','video-generation','creative-qa','audio-sound-design','production-management'}
    if role not in allowed or not isinstance(master,str) or len(master)>1500:raise ValueError('Invalid reference configuration')
    # Resolve standard shared and role files relative to the master. Optional until authored.
    relative=['shared/advertising-principles.md','shared/brand-identity.md','shared/reference-video-library.md','shared/quality-standards.md','agents/'+role+'.md']
    refs=[master]+[urllib.parse.urljoin(master,x) for x in relative]
    out={'sources':[],'unavailable':[]};budget=28000
    # Master and role take priority over shared excerpts.
    for ref in [refs[0],refs[-1],*refs[1:-1]]:
        if budget<=0:out['unavailable'].append({'reference':ref,'reason':'Context budget reached'});continue
        try:
            txt,cut=reference_read(ref);cap=min(budget,12000 if ref in (refs[0],refs[-1]) else 3000);part=txt[:cap];budget-=len(part)
            out['sources'].append({'reference':ref,'content':part,'truncated':cut or len(txt)>cap})
        except (OSError,ValueError,ssl.SSLError,http.client.HTTPException) as e:out['unavailable'].append({'reference':ref,'reason':str(e)[:180]})
    return out

class Handler(http.server.BaseHTTPRequestHandler):
    def send_bytes(self,status,data,ctype='application/json'):
        self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers()
        try:self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError):pass
    def fail(self,status,msg):self.send_bytes(status,json.dumps({'error':scrub(str(msg))}).encode())
    def do_GET(self):self.route()
    def do_POST(self):self.route()
    def do_PUT(self):self.route()
    def route(self):
        host=self.headers.get('Host','').lower()
        allowed_hosts={f'{HOST}:{PORT}',f'localhost:{PORT}'}
        if host not in allowed_hosts:return self.fail(403,'Invalid Host. Open http://127.0.0.1:8080 directly in Chrome.')
        parts=urllib.parse.urlsplit(self.path)
        if parts.scheme or parts.netloc or '..' in urllib.parse.unquote(parts.path).split('/'):return self.fail(400,'Invalid route')
        # Public local UI routes accept ordinary browser navigation and query parameters.
        # Authenticated upstream proxy routes still require same-origin custom headers.
        if self.command=='GET' and parts.path in ('/','/index.html','/gallery','/gallery/'):return self.send_bytes(200,page,'text/html; charset=utf-8')
        if self.command=='GET' and parts.path=='/favicon.ico':return self.send_bytes(204,b'','image/x-icon')
        # Only allow explicitly packaged public demo files and client assets.
        if self.command=='GET' and (parts.path in ('/studio.js','/examples/demo-manifest.json') or re.fullmatch(r'/examples/(?:future|nomad)/(?:original\.mp4|clip-[1-4]\.mp4|ref-[1-4]\.jpg)',parts.path)):
            target=ROOT/parts.path.lstrip('/')
            if not target.is_file():return self.fail(404,'Asset not found')
            size=target.stat().st_size; start=0; end=size-1; code=200
            r=self.headers.get('Range')
            if r:
                m=re.fullmatch(r'bytes=(\d*)-(\d*)',r)
                if not m or not (m[1] or m[2]):return self.fail(416,'Invalid range')
                if m[1]:start=int(m[1]);end=min(end,int(m[2])) if m[2] else end
                else:start=max(0,size-int(m[2]))
                if start>end or start>=size:return self.fail(416,'Unsatisfiable range')
                code=206
            self.send_response(code); self.send_header('Content-Type',mimetypes.guess_type(str(target))[0] or 'application/octet-stream');self.send_header('Accept-Ranges','bytes');self.send_header('Content-Length',str(end-start+1));self.send_header('X-Content-Type-Options','nosniff')
            if code==206:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
            self.end_headers()
            try:
                with target.open('rb') as f:
                    f.seek(start);left=end-start+1
                    while left:
                        chunk=f.read(min(left,1024*1024))
                        if not chunk:break
                        self.wfile.write(chunk);left-=len(chunk)
            except (BrokenPipeError,ConnectionResetError):pass
            return

        if self.headers.get('X-NomadGen')!='1' or self.headers.get('Origin') not in (None,f'http://{host}') or self.headers.get('Sec-Fetch-Site') not in (None,'same-origin'):return self.fail(403,'Local UI requests only')
        if parts.path=='/firebase/status' and self.command=='GET':
            return self.send_bytes(200,json.dumps({'projectId':FIREBASE_CONFIG['projectId'],'bucket':FIREBASE_BUCKET,'prefix':FIREBASE_PREFIX,'gcloud':bool(gcloud_tool()),'config':FIREBASE_CONFIG}).encode())
        if parts.path=='/firebase/upload' and self.command=='POST':
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=200*1024*1024:return self.fail(413,'Invalid Firebase upload size')
                name=urllib.parse.parse_qs(parts.query).get('name',[''])[0]
                if not name:raise ValueError('Missing Firebase object name')
                ctype=(self.headers.get('Content-Type') or 'application/octet-stream').split(';')[0].strip()
                meta=json.loads(self.headers.get('X-Nomad-Meta','{}') or '{}')
                if not isinstance(meta,dict) or len(json.dumps(meta))>4096:raise ValueError('Invalid Firebase metadata')
                data=self.rfile.read(n)
                if len(data)!=n:raise ValueError('Incomplete Firebase upload')
                return self.send_bytes(200,json.dumps(firebase_upload(data,name,ctype,meta)).encode())
            except (ValueError,TypeError) as e:return self.fail(400,str(e))
            except RuntimeError as e:return self.fail(502,str(e))
        if parts.path.startswith('/providers/'):
            try:
                d={}
                if self.command=='POST':
                    n=int(self.headers.get('Content-Length','0'))
                    if not 0<n<=32*1024*1024:return self.fail(413,'Invalid provider request size')
                    d=json.loads(self.rfile.read(n))
                route=parts.path
                if route=='/providers/state' and self.command=='GET':result=providers.state()
                elif route=='/providers/registry' and self.command=='GET':result={'providers':providers.registry()}
                elif route=='/providers/connect' and self.command=='POST':result=providers.discover(d.get('provider'),d.get('key') or providers.KEYS.get(d.get('provider'),''))
                elif route=='/providers/disconnect' and self.command=='POST':providers.disconnect(d.get('provider'));result=providers.state()
                elif route=='/providers/text' and self.command=='POST':result=providers.text_generate(d)
                elif route in ('/providers/images/generations','/providers/videos/generations') and self.command=='POST':result=providers.media_job(route.split('/')[2],d)
                elif self.command=='GET' and re.fullmatch(r'/providers/(?:images|videos)/(?:img|vid)_job_cloud_[0-9a-f]+(?:/download)?',route):
                    tokens=route.split('/');download=len(tokens)==5
                    result=providers.job(tokens[3],download)
                    if download:return self.send_bytes(200,result[0],result[1])
                else:return self.fail(404,'Unknown provider route')
                return self.send_bytes(200,json.dumps(result).encode())
            except providers.ProviderError as e:return self.fail(e.status,str(e))
            except (KeyError,ValueError,TypeError,AssertionError) as e:return self.fail(400,str(e))
        if parts.path=='/local/hosted-config' and self.command=='POST':
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=8192:return self.fail(413,'Invalid hosted config size')
                d=json.loads(self.rfile.read(n))
                # Hosted endpoints remain fixed/configured by the process; never accept a client-defined URL.
                for field in ('username','pw','token'):
                    value=d.get(field)
                    if isinstance(value,str) and value.strip():CONF[field]=value
                secrets[:]=[CONF['pw'],CONF['token'],base64.b64encode((CONF['username']+':'+CONF['pw']).encode()).decode()]
                return self.send_bytes(200,b'{"ok":true}')
            except (ValueError,TypeError) as e:return self.fail(400,str(e))
        if parts.path=='/local/opencode-config' and self.command=='GET':
            return self.send_bytes(200,json.dumps({
                'base_url':CONF['oc'],
                'username':CONF['username'],
                'agent':CONF['agent'],
                'provider_id':CONF['provider_id'],
                'model_id':CONF['model_id'],
                'free_models_only':CONF['free_models_only'],
                'streaming_enabled':CONF['streaming_enabled'],
            }).encode())
        if parts.path=='/local/knowledge' and self.command=='POST':
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=8192:return self.fail(413,'Invalid knowledge configuration')
                d=json.loads(self.rfile.read(n));return self.send_bytes(200,json.dumps(load_references(d['reference'],d['role'])).encode())
            except (ValueError,KeyError,TypeError,OSError) as e:return self.fail(400,str(e))
        if parts.path=='/local/compose-native' and self.command=='POST':
            try:
                ffmpeg=binary_tool('ffmpeg');ffprobe=binary_tool('ffprobe');assert ffmpeg and ffprobe,'FFmpeg and FFprobe required'
                length=int(self.headers.get('Content-Length','0'));meta=json.loads(self.headers.get('X-Nomad-Meta','{}'));sizes=meta['sizes'];fps=meta['fps'];width=meta['width'];height=meta['height']
                if not (0<length<=300*1024*1024 and 3<=len(sizes)<=4 and all(type(x)==int and x>0 for x in sizes) and sum(sizes)==length and type(fps)==int and 12<=fps<=60 and type(width)==type(height)==int and 128<=width<=1080 and 128<=height<=1920):raise ValueError('Invalid native assembly metadata')
                h=height-height%32;w=h*9//16
                if w>1080 or w%2:raise ValueError('Invalid portrait dimensions')
                with tempfile.TemporaryDirectory(prefix='nomad-native-') as tmp:
                    folder=Path(tmp);normalized=[]
                    for i,size in enumerate(sizes):
                        data=self.rfile.read(size)
                        if len(data)!=size:raise ValueError('Incomplete clip upload')
                        source=folder/f'input{i}.mp4';source.write_bytes(data)
                        info=inspect_video(source,ffmpeg,ffprobe,False)
                        if not info.get('has_audio'):raise ValueError(f'Clip {i+1} has no native audio stream; regenerate or review before assembly')
                        seconds=float(info['duration'])
                        if not 0<seconds<=30:raise ValueError('Unexpected clip duration')
                        out=folder/f'cut{i}.mp4'
                        vf=f'scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps={fps},tpad=stop_mode=clone:stop_duration=1'
                        run_tool([ffmpeg,'-nostdin','-v','error','-y','-i',str(source),'-map','0:v:0','-map','0:a:0','-vf',vf,'-af','aresample=48000,apad','-t',str(seconds),'-c:v','libx264','-bf','0','-preset','fast','-crf','18','-pix_fmt','yuv420p','-c:a','aac','-ac','2','-ar','48000',str(out)],timeout=180)
                        normalized.append(out)
                    listing=folder/'concat.txt';listing.write_text(''.join(f'file {x.name}\n' for x in normalized));out=folder/'final.mp4'
                    run_tool([ffmpeg,'-nostdin','-v','error','-y','-f','concat','-safe','1','-i',str(listing),'-c','copy','-movflags','+faststart',str(out)],timeout=180)
                    return self.send_bytes(200,out.read_bytes(),'video/mp4')
            except (ValueError,KeyError,TypeError,AssertionError,OSError,RuntimeError,subprocess.TimeoutExpired) as e:return self.fail(400,str(e))
        if parts.path=='/local/audio-mix' and self.command=='POST':
            try:
                ffmpeg=binary_tool('ffmpeg');assert ffmpeg,'FFmpeg is required'
                length=int(self.headers.get('Content-Length','0'));meta=json.loads(self.headers.get('X-Nomad-Meta','{}'));sizes=meta['sizes'];duration=meta['duration']
                if not (0<length<=200*1024*1024 and len(sizes) in (2,3) and all(type(x)==int and x>0 for x in sizes) and sum(sizes)==length and type(duration)==int and 15<=duration<=20):raise ValueError('Invalid audio mix metadata')
                with tempfile.TemporaryDirectory(prefix='nomad-audio-') as tmp:
                    folder=Path(tmp);paths=[]
                    for i,size in enumerate(sizes):
                        data=self.rfile.read(size)
                        if len(data)!=size:raise ValueError('Incomplete audio mix upload')
                        path=folder/('input'+str(i));path.write_bytes(data);paths.append(path)
                    out=folder/'mixed.mp4';args=[ffmpeg,'-nostdin','-v','error','-y']
                    for path in paths:args+=['-i',str(path)]
                    filt='[1:a]aresample=48000,apad,volume=0.8[sfx]'
                    if len(paths)==3:filt+=';[2:a]aresample=48000,apad,volume=0.28[music];[sfx][music]amix=inputs=2:normalize=0,alimiter=limit=0.85[a]'
                    else:filt+=';[sfx]alimiter=limit=0.85[a]'
                    run_tool(args+['-filter_complex',filt,'-map','0:v:0','-map','[a]','-c:v','copy','-c:a','aac','-b:a','160k','-t',str(duration),'-movflags','+faststart',str(out)])
                    return self.send_bytes(200,out.read_bytes(),'video/mp4')
            except (AssertionError,ValueError,KeyError,TypeError,OSError,RuntimeError,subprocess.TimeoutExpired) as e:return self.fail(500,'Audio mix failed: '+str(e))
        if parts.path=='/local/preflight' and self.command=='GET':
            try:
                ffmpeg,ffprobe=binary_tool('ffmpeg'),binary_tool('ffprobe')
                if not ffmpeg or not ffprobe:return self.fail(503,'Install FFmpeg and FFprobe: brew install ffmpeg; then resume.')
                encoders=run_tool([ffmpeg,'-hide_banner','-encoders'],timeout=10).decode('utf-8','replace')
                if 'libx264' not in encoders:return self.fail(503,'FFmpeg lacks libx264 encoder. Install the Homebrew FFmpeg build.')
                run_tool([ffprobe,'-version'],timeout=10)
                filters=run_tool([ffmpeg,'-hide_banner','-filters'],timeout=10).decode('utf-8','replace')
                if not re.search(r'\boverlay\b',filters):return self.fail(503,'FFmpeg overlay filter is required. Install a standard Homebrew FFmpeg build.')
                decoders=run_tool([ffmpeg,'-hide_banner','-decoders'],timeout=10).decode('utf-8','replace')
                if not re.search(r'\bpng\b',decoders):return self.fail(503,'FFmpeg PNG decoder is required for browser-rendered overlays.')
                return self.send_bytes(200,b'{"ok":true}')
            except (OSError,RuntimeError,subprocess.TimeoutExpired) as e:return self.fail(503,str(e))
        if parts.path in ('/local/inspect','/local/metadata','/local/compose','/local/qa-frames') and self.command=='POST':
            try:
                ffmpeg,ffprobe=binary_tool('ffmpeg'),binary_tool('ffprobe')
                if not ffmpeg or not ffprobe:return self.fail(503,'Install FFmpeg and FFprobe: brew install ffmpeg. Then resume.')
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=200*1024*1024:return self.fail(413,'Invalid video payload size')
                with tempfile.TemporaryDirectory(prefix='nomadgen-') as tmp:
                    folder=Path(tmp)
                    if parts.path in ('/local/inspect','/local/metadata','/local/qa-frames'):
                        path=folder/'input.mp4';data=self.rfile.read(length)
                        if len(data)!=length:raise ValueError('Incomplete video upload')
                        path.write_bytes(data)
                        if parts.path=='/local/qa-frames':
                            durations=json.loads(self.headers.get('X-Nomad-Meta','{}'))['durations']
                            if not (3<=len(durations)<=4 and all(type(x)==int and 3<=x<=10 for x in durations) and 15<=sum(durations)<=20):raise ValueError('Invalid QA timeline')
                            return self.send_bytes(200,json.dumps(extract_qa_frames(path,durations,ffmpeg,ffprobe)).encode())
                        return self.send_bytes(200,json.dumps(inspect_video(path,ffmpeg,ffprobe,parts.path=='/local/inspect')).encode())
                    meta=json.loads(self.headers.get('X-Nomad-Meta','{}'));sizes=meta['sizes'];durations=meta['durations'];fps=meta['fps'];width=meta['width'];height=meta['height']
                    overlay_sizes=meta.get('overlay_sizes',[])
                    if not isinstance(overlay_sizes,list) or (overlay_sizes and (len(overlay_sizes)!=(len(sizes)+1 if meta.get('per_scene') else 2) or any(type(x)!=int or not 8<x<=8*1024*1024 for x in overlay_sizes))):raise ValueError('Invalid PNG overlay sizes')
                    if not (3<=len(sizes)<=4 and len(sizes)==len(durations) and all(type(x)==int and x>0 for x in sizes) and sum(sizes)+sum(overlay_sizes)==length and all(type(x)==int and 4<=x<=5 for x in durations) and 15<=sum(durations)<=20 and type(fps)==int and 12<=fps<=60 and type(width)==type(height)==int and 128<=width<=1024 and 128<=height<=1024 and width%2==height%2==0):raise ValueError('Invalid composition metadata')
                    paths=[]
                    for i,size in enumerate(sizes):
                        path=folder/f'clip{i}.mp4';data=self.rfile.read(size)
                        if len(data)!=size:raise ValueError('Incomplete clip upload')
                        path.write_bytes(data);paths.append(path)
                    export_height=height-(height%32);export_width=export_height*9//16
                    overlays=meta.get('overlays')
                    if overlays is not None:
                        if not isinstance(overlays,dict) or any(not isinstance(overlays.get(k),str) or len(overlays[k])>n for k,n in [('hook',60),('brand',32),('headline',60),('cta',42)]) or not overlays['brand'].strip() or not isinstance(overlays.get('end_seconds'),(int,float)) or not 1<=overlays['end_seconds']<=3:raise ValueError('Invalid editorial overlay metadata')
                    pngs=[]
                    for i,size in enumerate(overlay_sizes):
                        data=self.rfile.read(size)
                        if len(data)!=size or not data.startswith(b'\x89PNG\r\n\x1a\n'):raise ValueError('Invalid PNG overlay payload')
                        if int.from_bytes(data[16:20],'big')!=export_width or int.from_bytes(data[20:24],'big')!=export_height:raise ValueError('PNG overlay dimensions do not match output')
                        png=folder/f'editorial{i}.png';png.write_bytes(data);pngs.append(png)
                    if pngs and not overlays:raise ValueError('Missing overlay timing metadata')
                    out=compose_videos(paths,durations,fps,export_width,export_height,folder,ffmpeg,overlays,pngs,bool(meta.get('per_scene')))
                    return self.send_bytes(200,out.read_bytes(),'video/mp4')
            except (KeyError,ValueError,TypeError,IndexError,OSError,RuntimeError,subprocess.TimeoutExpired) as e:return self.fail(500,'Local media processing failed: '+str(e))
        if parts.path=='/local/normalize' and self.command=='POST':
            try:
                q=urllib.parse.parse_qs(parts.query)
                seconds=int(q['seconds'][0]); fps=int(q['fps'][0])
                if not 15<=seconds<=20 or not 12<=fps<=60:return self.fail(400,'Invalid duration or fps')
                length=int(self.headers.get('Content-Length','0'))
                if not 0<length<=100*1024*1024:return self.fail(413,'Invalid MP4 size')
                ffmpeg=shutil.which('ffmpeg') or next((x for x in ['/opt/homebrew/bin/ffmpeg','/usr/local/bin/ffmpeg'] if os.access(x,os.X_OK)),None)
                if not ffmpeg:return self.fail(503,'FFmpeg required: brew install ffmpeg; then resume failed stage.')
                with tempfile.TemporaryDirectory(prefix='nomadgen-') as tmp:
                    source=Path(tmp)/'input.mp4'; output=Path(tmp)/'output.mp4'
                    source.write_bytes(self.rfile.read(length))
                    cmd=[ffmpeg,'-nostdin','-hide_banner','-loglevel','error','-y','-i',str(source),'-map','0:v:0','-map','0:a?','-vf',f'fps={fps},tpad=stop_mode=clone:stop_duration={seconds},trim=duration={seconds},setpts=PTS-STARTPTS','-af','apad','-t',str(seconds),'-c:v','libx264','-preset','fast','-crf','18','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',str(output)]
                    result=subprocess.run(cmd,capture_output=True,timeout=210)
                    if result.returncode:return self.fail(500,'FFmpeg: '+result.stderr.decode('utf-8','replace')[-2000:])
                    return self.send_bytes(200,output.read_bytes(),'video/mp4')
            except (KeyError,ValueError,OSError,subprocess.TimeoutExpired) as e:return self.fail(500,'Normalization failed: '+str(e))
        group,sep,path=self.path[1:].partition('/')
        if not sep or group not in ('oc','media'):return self.fail(404,'Unknown route')
        path='/'+path
        clean=urllib.parse.urlsplit(path).path
        if group=='oc':
            allowed=(self.command=='GET' and (clean in ('/api/model','/api/event') or re.fullmatch(r'/api/session/ses_[A-Za-z0-9]+/message',clean))) or (self.command=='POST' and (clean=='/api/session' or re.fullmatch(r'/api/session/ses_[A-Za-z0-9]+/(prompt|interrupt)',clean)))
            allowed=allowed or (self.command=='PUT' and re.fullmatch(r'/api/experimental/session/ses_[A-Za-z0-9]+/instructions/entries/nomadgen-role',clean))
            auth='Basic '+secrets[2]
        else:
            allowed=(self.command=='GET' and (clean in ('/v1/models','/v1/openapi.json') or any(clean.startswith('/v1/'+x+'/') for x in ('images','videos','jobs','uploads')))) or (self.command=='POST' and clean in ('/v1/images/generations','/v1/videos/generations','/v1/uploads','/v1/videos/compose'))
            auth='Bearer '+CONF['token']
        if not allowed:return self.fail(404,'Route not allowed')
        try:
            length=int(self.headers.get('Content-Length','0'))
            if length<0 or length>100*1024*1024:return self.fail(413,'Request too large')
            body=self.rfile.read(length) if self.command in ('POST','PUT') else None
            headers={'Authorization':auth,'Accept':'text/event-stream' if (group=='oc' and clean=='/api/event') or (group=='media' and clean.endswith('/events')) else '*/*','Accept-Encoding':'identity'}
            if self.headers.get('Content-Type'):headers['Content-Type']=self.headers['Content-Type']
            req=urllib.request.Request(CONF[group].rstrip('/')+path,data=body,headers=headers,method=self.command)
            with opener.open(req,timeout=240) as resp:
                ctype=resp.headers.get('Content-Type','application/octet-stream')
                if ((group=='media' and clean.endswith('/events')) or (group=='oc' and clean=='/api/event')) and 'text/event-stream' in ctype:
                    self.send_response(resp.status);self.send_header('Content-Type',ctype);self.send_header('Cache-Control','no-store');self.send_header('Connection','close');self.send_header('X-Accel-Buffering','no');self.end_headers();self.wfile.flush()
                    try:
                        while True:
                            chunk=resp.readline()
                            if not chunk:break
                            self.wfile.write(chunk);self.wfile.flush()
                    except (BrokenPipeError,ConnectionResetError,OSError):pass
                else:self.send_bytes(resp.status,resp.read(),ctype)
        except urllib.error.HTTPError as e:
            msg=e.read(8192).decode('utf-8','replace');self.fail(e.code if e.code>=400 else 502,f'Upstream {e.code}: {msg}')
        except (urllib.error.URLError,OSError,ValueError) as e:self.fail(502,f'{group} upstream connection failed: {e}')
if __name__=='__main__':
    print('NomadGen local bridge: '+ORIGIN,flush=True)
    print('Open in Chrome. Keep this Terminal running. Ctrl+C to stop.',flush=True)
    http.server.ThreadingHTTPServer((HOST,PORT),Handler).serve_forever()
