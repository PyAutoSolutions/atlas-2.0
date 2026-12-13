#!/usr/bin/env python3
"""Extra adversarial probes: restart config divergence, scale, type confusion, rate limit."""
import json, sys, tempfile, threading, time, urllib.request, urllib.error
from pathlib import Path
sys.path.insert(0,str(Path.home()/"workspace/atlas"))
from atlas.config import Config
from atlas.core import Atlas
from atlas.server import serve
OUT=Path(__file__).resolve().parent.parent/"results/extra_probes.json"
ROOT=Path.home()/"workspace/atlas"; out={}
tmp=Path(tempfile.mkdtemp(prefix="atlas-challenge-extra-"))
# 1) Applied optimization survives restart?
db=tmp/"opt.db"
a=Atlas(Config(root=ROOT,db_path=db,workspace=tmp/"ws",port=0))
# force an accepted optimization by directly using propose with strategy parallel (may or may not accept);
# instead simulate applied version as engine would: use propose_optimization with retrieval_limit=20
res=a.evaluation.propose_optimization({"retrieval_limit":20},seed=42)
out["optimization_attempt"]={"outcome":res["outcome"],"active_version":res["active_version"],
  "config_in_memory":a.config.retrieval_limit,"current_config":a.evaluation.current_config()}
a.close()
b=Atlas(Config(root=ROOT,db_path=db,workspace=tmp/"ws",port=0))
out["after_restart"]={"config_in_memory_retrieval_limit":b.config.retrieval_limit,
  "current_config_reported":b.evaluation.current_config(),
  "divergence":b.config.retrieval_limit!=b.evaluation.current_config()["config"]["retrieval_limit"]}
b.close()
# 2) Search latency scaling 500 -> 5000 -> 10000 (bulk direct inserts via memory.add)
c=Atlas(Config(root=ROOT,db_path=tmp/"scale.db",workspace=tmp/"ws2",port=0))
marks={}
for target in (500,2000,5000,10000):
    cur=c.db.counts()["memories"]
    for i in range(cur,target):
        c.memory.add(f"scale {i}",f"scaling corpus document {i} about topic{i%50} with common words alpha beta gamma {i}",
                     "experience",f"t{i%50}","challenge")
    ts=[]
    for q in ("alpha beta gamma topic7","scaling corpus document 42","common words topic13"):
        t0=time.perf_counter(); c.memory.search(q,limit=10); ts.append((time.perf_counter()-t0)*1000)
    marks[str(target)]={"search_ms":[round(x,1) for x in ts],"mean_ms":round(sum(ts)/len(ts),1)}
out["search_scaling"]=marks; c.close()
# 3) Contradictions quadratic blowup: 400 facts same subject
d=Atlas(Config(root=ROOT,db_path=tmp/"contra.db",workspace=tmp/"ws3",port=0))
for i in range(400):
    d.memory.add(f"c{i}",f"system state variant {i} enabled active operation mode {i%7}","fact","same","challenge")
t0=time.perf_counter(); contra=d.memory.contradictions(); out["contradictions_400_same_subject"]={
 "seconds":round(time.perf_counter()-t0,2),"candidates":len(contra)}
d.close()
# 4) HTTP type confusion / rate limit / headers
cfg=Config(root=ROOT,db_path=tmp/"h.db",workspace=tmp/"ws4",host="127.0.0.1",port=0,
  api_keys_raw="vkey:viewer,okey:operator,akey:admin")
atlas=Atlas(cfg); atlas.seed(); server=serve(atlas); port=server.server_address[1]
threading.Thread(target=server.serve_forever,daemon=True).start()
base=f"http://127.0.0.1:{port}"
def req(method,path,key=None,body=None):
    r=urllib.request.Request(base+path,method=method,
      data=json.dumps(body).encode() if body is not None else None,
      headers={"Content-Type":"application/json",**({"X-API-Key":key} if key else {})})
    try:
        with urllib.request.urlopen(r,timeout=15) as resp:
            return resp.status,dict(resp.headers),resp.read().decode(errors="replace")[:400]
    except urllib.error.HTTPError as e:
        return e.code,dict(e.headers),e.read().decode(errors="replace")[:400]
    except Exception as e: return None,{},f"{type(e).__name__}: {e}"
out["research_urls_as_string"]=req("POST","/api/research","okey",{"question":"x","urls":"https://example.com"})[::2]
out["confidence_string"]=req("POST","/api/memory","okey",{"title":"t","body":"b","confidence":"high"})[::2]
out["limit_negative"]=req("GET","/api/memory?limit=-5","vkey")[0]
out["limit_garbage"]=req("GET","/api/memory?limit=abc","vkey")[::2]
out["task_id_garbage"]=req("GET","/api/tasks/abc","vkey")[::2]
out["put_method"]=req("PUT","/api/memory","akey",{"title":"t","body":"b"})[0]
s,h,_=req("GET","/api/metrics","vkey")
out["security_headers_present"]={k:(k in h) for k in
  ("X-Content-Type-Options","X-Frame-Options","Content-Security-Policy","Strict-Transport-Security")}
out["server_header"]=h.get("Server")
codes=[req("GET","/api/metrics","wrong"+str(i))[0] for i in range(50)]
out["rate_limit_50_wrong_keys"]={"codes":{str(c):codes.count(c) for c in set(codes)}}
# experiment as operator (resource use + reads real codebase)
t0=time.perf_counter(); s,_,body=req("POST","/api/evaluation/experiment","okey",{"name":"probe","config":{}})
out["experiment_as_operator"]={"status":s,"seconds":round(time.perf_counter()-t0,2)}
server.shutdown()
OUT.write_text(json.dumps(out,indent=2,ensure_ascii=False,default=str))
print(json.dumps(out,indent=2,ensure_ascii=False,default=str))
