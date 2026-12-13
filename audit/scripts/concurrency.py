#!/usr/bin/env python3
"""Concurrency: tasks 1/4/16/64, concurrent writes (shared + separate connections)."""
import json, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0,str(Path.home()/"workspace/atlas"))
from atlas.config import Config
from atlas.core import Atlas
from atlas.planning import Step
OUT=Path(__file__).resolve().parent.parent/"results/concurrency.json"
ROOT=Path.home()/"workspace/atlas"
def fresh():
    tmp=Path(tempfile.mkdtemp(prefix="atlas-challenge-conc-"))
    a=Atlas(Config(root=ROOT,db_path=tmp/"c.db",workspace=tmp/"ws",port=0)); a.seed(); return a,tmp
out={}
for n in (1,4,16,64):
    atlas,tmp=fresh()
    # full general tasks (5 steps each) run concurrently
    tids=[atlas.orchestrator.create_task(f"t{i}",f"Summarise ATLAS architecture topic {i}","general")["id"] for i in range(n)]
    errors=[]
    def run(tid):
        try: return atlas.orchestrator.run_task(tid)["status"]
        except Exception as e: errors.append(f"{type(e).__name__}: {e}"); return "error"
    t0=time.perf_counter()
    with ThreadPoolExecutor(max_workers=n) as pool: statuses=list(pool.map(run,tids))
    wall=time.perf_counter()-t0
    counts=atlas.db.counts()
    out[f"tasks_{n}"]={"wall_s":round(wall,3),"throughput_tasks_s":round(n/wall,2),
      "statuses":{s:statuses.count(s) for s in set(statuses)},"errors":errors[:5],
      "memories":counts["memories"],"steps":counts["steps"],
      "expected_memories_min":3+n}
    atlas.close()
# concurrent writes, shared instance
atlas,tmp=fresh(); errors=[]
def write_shared(i):
    try: atlas.memory.add(f"conc {i}",f"concurrent write payload {i} unique{i}","fact",f"c{i}","challenge")
    except Exception as e: errors.append(f"{type(e).__name__}: {e}")
t0=time.perf_counter()
with ThreadPoolExecutor(max_workers=32) as pool: list(pool.map(write_shared,range(320)))
out["writes_shared_320"]={"wall_s":round(time.perf_counter()-t0,3),"errors":errors[:5],
  "error_count":len(errors),"memories":atlas.db.counts()["memories"]}
atlas.close()
# concurrent writes, separate Atlas instances / connections, same DB file (multi-process analogue)
tmp=Path(tempfile.mkdtemp(prefix="atlas-challenge-conc2-")); db=tmp/"shared.db"
Atlas(Config(root=ROOT,db_path=db,workspace=tmp/"ws",port=0)).close()
errors2=[]
def write_sep(i):
    a=None
    try:
        a=Atlas(Config(root=ROOT,db_path=db,workspace=tmp/"ws",port=0))
        a.memory.add(f"sep {i}",f"separate connection payload {i}","fact",f"s{i}","challenge")
    except Exception as e: errors2.append(f"{type(e).__name__}: {e}")
    finally:
        if a: a.close()
t0=time.perf_counter()
with ThreadPoolExecutor(max_workers=16) as pool: list(pool.map(write_sep,range(160)))
check=Atlas(Config(root=ROOT,db_path=db,workspace=tmp/"ws",port=0))
out["writes_separate_connections_160"]={"wall_s":round(time.perf_counter()-t0,3),
  "errors":errors2[:10],"error_count":len(errors2),"memories":check.db.counts()["memories"],
  "integrity":check.db.query_one("PRAGMA integrity_check")}
# same task run concurrently
tid=check.orchestrator.create_task("dup","Summarise ATLAS","general")["id"]; res=[]
def dup():
    try: res.append(check.orchestrator.run_task(tid)["status"])
    except Exception as e: res.append(f"{type(e).__name__}: {e}")
threads=[threading.Thread(target=dup) for _ in range(4)]
[t.start() for t in threads]; [t.join() for t in threads]
out["same_task_4_concurrent_runs"]={"results":res,
  "task_memories":len(check.db.query("SELECT id FROM memories WHERE subject=?",(f"task:{tid}",)))}
# rerun finished task (idempotency)
before=len(check.db.query("SELECT id FROM memories WHERE subject=?",(f"task:{tid}",)))
check.orchestrator.run_task(tid)
after=len(check.db.query("SELECT id FROM memories WHERE subject=?",(f"task:{tid}",)))
out["rerun_finished_task"]={"memories_before":before,"memories_after":after}
OUT.write_text(json.dumps(out,indent=2,ensure_ascii=False,default=str))
print(json.dumps(out,indent=2,ensure_ascii=False,default=str))
