#!/usr/bin/env python3
"""Deploy a folder to Cloudflare Pages project novacartbd (direct upload)."""
import base64,json,mimetypes,os,sys,urllib.request,urllib.error
sys.path.insert(0,"/tmp/pylibs")
sys.path.insert(0,"/opt/muse/skills/custom-connector-setup/bin")
from blake3 import blake3
from dynamic_credentials import add_surrogate_to_request, read_json_response
ACCOUNT="ef700f22a6d715157c89a9c496b11421"; PROJECT="airdownloadbd"
FOLDER=sys.argv[1] if len(sys.argv)>1 else os.path.expanduser("~/workspace/novacart-order-system/pages-deploy")
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a): raise RuntimeError("redirect refused")
def call(method,path,body=None,headers=None,raw=False,surrogate=True):
    data=body if raw else (json.dumps(body).encode() if body is not None else None)
    req=urllib.request.Request("https://api.cloudflare.com/client/v4"+path,method=method,data=data,
        headers=headers or {"Content-Type":"application/json"})
    if surrogate: add_surrogate_to_request(req,"custom.cloudflare",allowed_hosts=["api.cloudflare.com"])
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=60) as r:
            return r.status,read_json_response(r)
    except urllib.error.HTTPError as e:
        return e.code,json.loads(e.read().decode() or "{}")
SPECIAL={"_worker.js","_routes.json","_headers","_redirects"}
files={}
for root,dirs,names in os.walk(FOLDER):
    for n in names:
        full=os.path.join(root,n); rel="/"+os.path.relpath(full,FOLDER)
        if os.path.dirname(rel)=="/" and n in SPECIAL: continue
        data=open(full,"rb").read(); ext=os.path.splitext(n)[1][1:]
        h=blake3(base64.b64encode(data)+ext.encode()).hexdigest()[:32]
        files[rel]=(h,data,mimetypes.guess_type(n)[0] or "application/octet-stream")
print("files",{k:len(v[1]) for k,v in files.items()})
s,d=call("GET",f"/accounts/{ACCOUNT}/pages/projects/{PROJECT}/upload-token")
assert d.get("success"),(s,d)
jwt=d["result"]["jwt"]; auth={"Content-Type":"application/json","Authorization":"Bearer "+jwt}
hashes=[v[0] for v in files.values()]
s,d=call("POST","/pages/assets/check-missing",{"hashes":hashes},headers=auth,surrogate=False)
print("check-missing",s,d.get("result"))
missing=set(d.get("result") or hashes)
payload=[{"key":h,"value":base64.b64encode(data).decode(),"metadata":{"contentType":ct},"base64":True}
         for h,data,ct in files.values() if h in missing]
if payload:
    s,d=call("POST","/pages/assets/upload",payload,headers=auth,surrogate=False)
    print("upload",s,d.get("success"),d.get("errors"))
    assert d.get("success")
s,d=call("POST","/pages/assets/upsert-hashes",{"hashes":hashes},headers=auth,surrogate=False)
print("upsert",s,d.get("success"))
manifest=json.dumps({rel:v[0] for rel,v in files.items()})
boundary="----novacartpagesboundary"
def part(name,data,ctype=None,filename=None):
    h=f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\""
    if filename: h+=f"; filename=\"{filename}\""
    h+="\r\n"
    if ctype: h+=f"Content-Type: {ctype}\r\n"
    return h.encode()+b"\r\n"+(data if isinstance(data,bytes) else data.encode())+b"\r\n"
parts=[part("manifest",manifest),part("branch","main")]
worker_path=os.path.join(FOLDER,"_worker.js")
if os.path.exists(worker_path):
    ib="----novacartworkerbundle"
    metadata=json.dumps({"main_module":"_worker.js"})
    bundle=(f"--{ib}\r\nContent-Disposition: form-data; name=\"metadata\"\r\n"
            "Content-Type: application/json\r\n\r\n"+metadata+"\r\n"
            f"--{ib}\r\nContent-Disposition: form-data; name=\"_worker.js\"; filename=\"_worker.js\"\r\n"
            "Content-Type: application/javascript+module\r\n\r\n").encode() \
        +open(worker_path,"rb").read()+f"\r\n--{ib}--\r\n".encode()
    parts.append(part("_worker.bundle",bundle,f"multipart/form-data; boundary={ib}","_worker.bundle"))
    print("worker bundle",len(bundle))
for special,ctype in [("_routes.json","application/json"),("_headers","text/plain"),("_redirects","text/plain")]:
    p=os.path.join(FOLDER,special)
    if os.path.exists(p):
        parts.append(part(special,open(p,"rb").read(),ctype,special))
        print("special",special)
body=b"".join(parts)+f"--{boundary}--\r\n".encode()
s,d=call("POST",f"/accounts/{ACCOUNT}/pages/projects/{PROJECT}/deployments",body,
         headers={"Content-Type":"multipart/form-data; boundary="+boundary},raw=True)
print("deployment",s,d.get("success"),(d.get("result") or {}).get("url"),d.get("errors"))
