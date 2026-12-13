import json,sys,tempfile,threading,time,urllib.request,urllib.error
from pathlib import Path
sys.path.insert(0,str(Path.home()/"workspace/atlas"))
from atlas.config import Config
from atlas.core import Atlas
from atlas.server import serve
tmp=Path(tempfile.mkdtemp(prefix="atlas-sse-"))
cfg=Config(root=Path.home()/"workspace/atlas",db_path=tmp/"a.db",workspace=tmp/"ws",port=0,api_keys_raw="test-admin-disposable:admin,test-viewer-disposable:viewer")
atlas=Atlas(cfg); atlas.seed()
srv=serve(atlas); port=srv.server_address[1]
threading.Thread(target=srv.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{port}"
def req(path,key=None,method="GET",timeout=3):
    r=urllib.request.Request(base+path,method=method,data=b"{}" if method=="POST" else None,headers={"Content-Type":"application/json"})
    if key: r.add_header("X-API-Key",key)
    try:
        with urllib.request.urlopen(r,timeout=timeout) as resp:
            return resp.status, resp.read(200).decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read(200).decode(errors="replace")
    except Exception as e:
        return type(e).__name__, str(e)[:120]
out=[]
out.append(("api_key_in_query_on_api", req("/api/metrics?api_key=test-viewer-disposable")))
out.append(("api_key_in_query_on_sse", req("/api/events/stream?api_key=test-viewer-disposable")))
out.append(("no_token_sse", req("/api/events/stream")))
s,body=req("/api/events/token",key="test-admin-disposable",method="POST")
tok=json.loads(body)["token"]; out.append(("issue_sse_token_with_header_key",(s,"token issued, expires_in=60")))
# valid token: read first chunk with short timeout
r=urllib.request.Request(base+f"/api/events/stream?token={tok}")
try:
    with urllib.request.urlopen(r,timeout=2) as resp:
        chunk=resp.read(120).decode(errors="replace")
        out.append(("sse_valid_token_once",(resp.status,resp.headers.get_content_type(),chunk[:80])))
except Exception as e:
    out.append(("sse_valid_token_once",(type(e).__name__,str(e)[:120])))
out.append(("sse_token_reuse_rejected", req(f"/api/events/stream?token={tok}")))
out.append(("sse_bogus_token_rejected", req("/api/events/stream?token=bogus")))
for k,v in out: print(k,v)
srv.shutdown()
