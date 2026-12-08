"""Stub tests for the Modal hosted-media adapter in server.py. No network/paid calls:
local-media and Modal gateway (incl. legacy LTX) are in-process stubs, and the real
server.py is exercised over HTTP. Run: python3 tests/modal-adapter-test.py
"""
import json, os, socket, subprocess, sys, threading, time, urllib.request, urllib.error, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
TMP = Path("/private/var/folders/sv/1pxvrr157032h2nxlfrxxzw80000gn/T/opencode")
TMP.mkdir(parents=True, exist_ok=True)
def free_port():
    s=socket.socket(); s.bind(("127.0.0.1",0)); p=s.getsockname()[1]; s.close(); return p
STUDIO_PORT = free_port()
# tiny real mp4 (320x240) and png for stubs
subprocess.run(["ffmpeg","-nostdin","-v","error","-y","-f","lavfi","-i","testsrc=size=320x240:rate=12:duration=1","-c:v","libx264","-pix_fmt","yuv420p",str(TMP/"stub.mp4")],check=True)
MP4 = (TMP/"stub.mp4").read_bytes()
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00"*40

state = {"uploads":0, "submits":[], "polls":{}, "ltx_query":None}

class LocalStub(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def send(self,code,body,ctype="application/json"):
        self.send_response(code); self.send_header("Content-Type",ctype); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        if self.path=="/v1/models": return self.send(200,json.dumps([{"id":"local-img","type":"image"},{"id":"local-vid","type":"video"}]).encode())
        if self.path=="/v1/images/img_local_1": return self.send(200,json.dumps({"id":"img_local_1","status":"COMPLETED"}).encode())
        if self.path=="/v1/images/img_local_1/download": return self.send(200,PNG,"image/png")
        return self.send(404,b'{"detail":"nope"}')
    def do_POST(self):
        n=int(self.headers.get("Content-Length","0")); body=self.rfile.read(n)
        if self.path=="/v1/uploads":
            state["uploads"]+=1
            return self.send(200,json.dumps({"asset_id":"localasset123","filename":"ref.png"}).encode())
        if self.path=="/v1/images/generations": return self.send(200,json.dumps({"id":"img_local_1"}).encode())
        if self.path=="/v1/videos/generations": return self.send(200,json.dumps({"id":"vid_local_1"}).encode())
        return self.send(404,b'{}')

class ModalStub(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def send(self,code,body,ctype="application/json"):
        self.send_response(code); self.send_header("Content-Type",ctype); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        from urllib.parse import urlsplit
        p=urlsplit(self.path).path
        if p=="/health": return self.send(200,json.dumps({"status":"gateway-online","models":[{"id":"h3"},{"id":"wan"},{"id":"flux"}]}).encode())
        if p=="/openapi.json": return self.send(200,json.dumps({"paths":{"/":{"post":{}}}}).encode())
        if p.startswith("/v1/jobs/"):
            jid=p.rsplit("/",1)[1]; state["polls"][jid]=state["polls"].get(jid,0)+1
            rec=next((s for s in state["submits"] if s["job_id"]==jid),{})
            if state["polls"][jid]<2: return self.send(200,json.dumps({"status":"running","job_id":jid}).encode())
            kind="image" if rec.get("model")=="flux" else "video"
            return self.send(200,json.dumps({"status":"succeeded","job_id":jid,"media":kind,"width":768,"height":1344}).encode())
        if p.startswith("/v1/results/"):
            jid=p.rsplit("/",1)[1]; rec=next((s for s in state["submits"] if s["job_id"]==jid),{})
            if rec.get("model")=="flux": return self.send(200,PNG,"image/png")
            return self.send(200,MP4,"video/mp4")
        return self.send(404,b'{"detail":"unknown"}')
    def do_POST(self):
        from urllib.parse import urlsplit, parse_qs
        u=urlsplit(self.path); n=int(self.headers.get("Content-Length","0")); body=self.rfile.read(n)
        if u.path=="/" :
            state["ltx_query"]=parse_qs(u.query)
            return self.send(200,MP4,"video/mp4")
        if u.path=="/v1/generations":
            text=body.decode("utf-8","replace")
            def field(name):
                import re
                m=re.search(rf'name="{name}"\r\n\r\n([^\r\n]*)',text); return m.group(1) if m else None
            rec={"job_id":f"{len(state['submits'])+1:032x}","model":field("model"),"mode":field("mode"),"aspect_ratio":field("aspect_ratio"),"resolution":field("resolution"),"duration":field("duration"),"steps":field("steps"),"has_image":"image_bytes" in text}
            state["submits"].append(rec)
            return self.send(202,json.dumps({"job_id":rec["job_id"],"status":"submitted","width":768,"height":1344}).encode())
        return self.send(404,b'{}')

local=ThreadingHTTPServer(("127.0.0.1",0),LocalStub); threading.Thread(target=local.serve_forever,daemon=True).start()
modal=ThreadingHTTPServer(("127.0.0.1",0),ModalStub); threading.Thread(target=modal.serve_forever,daemon=True).start()
lport, mport = local.server_port, modal.server_port
print("stubs local",lport,"modal",mport)

env=dict(os.environ, NOMADGEN_PORT=str(STUDIO_PORT), MEDIA_API_BASE_URL=f"http://127.0.0.1:{lport}",
         NOMADGEN_MODAL_MEDIA_URL=f"http://127.0.0.1:{mport}", NOMADGEN_MODAL_LTX_URL=f"http://127.0.0.1:{mport}",
         MEDIA_API_TOKEN="test-token")
proc=subprocess.Popen([sys.executable,"server.py"],cwd=str(REPO),env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
BASE=f"http://127.0.0.1:{STUDIO_PORT}"
def call(method,path,body=None,ctype="application/json",raw=False):
    data=None if body is None else (body if raw else json.dumps(body).encode())
    req=urllib.request.Request(BASE+path,data=data,method=method,headers={"X-NomadGen":"1","Content-Type":ctype} if data else {"X-NomadGen":"1"})
    try:
        with urllib.request.urlopen(req,timeout=30) as r: return r.status, r.read(), r.headers.get("Content-Type","")
    except urllib.error.HTTPError as e: return e.code, e.read(), e.headers.get("Content-Type","") if e.headers else ""

fails=[]
def check(name,cond,extra=""):
    print(("PASS" if cond else "FAIL"),name,extra if not cond else "")
    if not cond: fails.append(name)

try:
    for _ in range(50):
        try:
            s,_,_=call("GET","/"); break
        except Exception: time.sleep(0.2)
    s,b,_=call("GET","/media/v1/models"); models=json.loads(b)
    ids=[m["id"] for m in models]
    check("models merged", s==200 and set(ids)=={"local-img","local-vid","modal-flux","modal-h3","modal-wan","modal-ltx"} and ids[:2]==["local-img","local-vid"], f"{s} {ids} {b[:200]}")

    # upload dual-store
    boundary="----TestBoundary1234"
    up=(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="ref.png"\r\nContent-Type: image/png\r\n\r\n'.encode()+PNG+f'\r\n--{boundary}--\r\n'.encode())
    s,b,_=call("POST","/media/v1/uploads",up,f"multipart/form-data; boundary={boundary}",raw=True)
    check("upload", s==200 and json.loads(b)["asset_id"]=="localasset123", f"{s} {b[:200]}")

    # flux image
    s,b,_=call("POST","/media/v1/images/generations",{"model":"modal-flux","prompt":"a red kite","width":576,"height":1024})
    d=json.loads(b); iid=d.get("id","")
    check("flux submit", s==200 and iid.startswith("img_job_") and len(iid)==40, f"{s} {b[:200]}")
    s,b,_=call("GET",f"/media/v1/images/{iid}"); check("flux poll running", json.loads(b)["status"]=="RUNNING", b[:200])
    s,b,_=call("GET",f"/media/v1/images/{iid}"); check("flux poll completed", json.loads(b)["status"]=="COMPLETED", b[:200])
    s,b,ct=call("GET",f"/media/v1/images/{iid}/download"); check("flux download png", s==200 and b[:8]==PNG[:8], f"{s} {b[:20]}")
    rec=state["submits"][-1]
    check("flux gateway fields", rec["model"]=="flux" and rec["mode"]=="t2i" and rec["aspect_ratio"]=="9:16", str(rec))

    # wan video with uploaded asset
    s,b,_=call("POST","/media/v1/videos/generations",{"model":"modal-wan","prompt":"kite rises","reference_asset_id":"localasset123","width":576,"height":1024,"duration_seconds":5})
    d=json.loads(b); vid=d.get("id","")
    check("wan submit", s==200 and vid.startswith("vid_job_"), f"{s} {b[:200]}")
    rec=state["submits"][-1]
    check("wan gateway fields", rec["model"]=="wan" and rec["mode"]=="i2v" and rec["has_image"] and rec["resolution"]=="720p" and rec["duration"]=="5" and rec["steps"]=="50", str(rec))
    for _ in range(3):
        s,b,_=call("GET",f"/media/v1/videos/{vid}")
        if json.loads(b)["status"]=="COMPLETED": break
        time.sleep(0.2)
    check("wan poll completed", json.loads(b)["status"]=="COMPLETED", b[:200])
    s,b,ct=call("GET",f"/media/v1/videos/{vid}/download"); check("wan download mp4", s==200 and b[4:8]==b"ftyp", f"{s} {b[:12]}")
    s,b,_=call("GET",f"/media/v1/videos/{vid}/events"); check("wan events 404", s==404, f"{s}")

    # h3 duration clamp 4->5, steps default 6
    s,b,_=call("POST","/media/v1/videos/generations",{"model":"modal-h3","prompt":"city","reference_asset_id":"localasset123","width":480,"height":832,"duration_seconds":4})
    rec=state["submits"][-1]
    check("h3 clamp", s==200 and rec["duration"]=="5" and rec["steps"]=="6" and rec["resolution"]=="fast", f"{s} {rec}")

    # ltx legacy thread
    s,b,_=call("POST","/media/v1/videos/generations",{"model":"modal-ltx","prompt":"waves","reference_asset_id":"localasset123","width":576,"height":1024,"duration_seconds":5})
    d=json.loads(b); lid=d.get("id","")
    check("ltx submit", s==200 and lid.startswith("vid_job_"), f"{s} {b[:200]}")
    done=False
    for _ in range(40):
        s,b,_=call("GET",f"/media/v1/videos/{lid}")
        if json.loads(b)["status"]=="COMPLETED": done=True; break
        time.sleep(0.5)
    check("ltx completed", done, b[:300])
    if done:
        s,b,ct=call("GET",f"/media/v1/videos/{lid}/download")
        check("ltx download cropped mp4", s==200 and b[4:8]==b"ftyp", f"{s} {b[:12]}")
        # probe cropped dimensions with ffprobe
        p=TMP/"ltx-out.mp4"; p.write_bytes(b)
        out=subprocess.run(["ffprobe","-v","error","-select_streams","v:0","-show_entries","stream=width,height","-of","json",str(p)],capture_output=True,text=True)
        dims=json.loads(out.stdout)["streams"][0]
        check("ltx 9:16 crop", dims["height"]*9==dims["width"]*16, str(dims))
    q=state["ltx_query"] or {}
    check("ltx query", q.get("local_ratio")==["9:16"] and q.get("prompt")==["waves"], str(q)[:200])

    # local model passthrough
    s,b,_=call("POST","/media/v1/images/generations",{"model":"local-img","prompt":"x","width":576,"height":1024})
    check("local passthrough", s==200 and json.loads(b).get("id")=="img_local_1", f"{s} {b[:200]}")

    # mismatch modal model/kind
    s,b,_=call("POST","/media/v1/images/generations",{"model":"modal-h3","prompt":"x"})
    check("kind mismatch 400", s==400, f"{s} {b[:200]}")
    # unknown asset
    s,b,_=call("POST","/media/v1/videos/generations",{"model":"modal-wan","prompt":"x","reference_asset_id":"nope"})
    check("unknown asset 400", s==400, f"{s} {b[:200]}")
finally:
    proc.terminate()
    try: out,_=proc.communicate(timeout=5)
    except Exception: proc.kill(); out,_=proc.communicate()
    if fails: print("SERVER LOG tail:\n", out[-1500:])
    print("RESULT", "ALL PASS" if not fails else f"FAILURES {fails}")
    sys.exit(1 if fails else 0)
