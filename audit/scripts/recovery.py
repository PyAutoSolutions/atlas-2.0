#!/usr/bin/env python3
"""Recovery: SIGKILL mid-write and mid-task, restart, corrupt DB copy."""
import json, os, signal, sqlite3, subprocess, sys, tempfile, time
from pathlib import Path
sys.path.insert(0,str(Path.home()/"workspace/atlas"))
from atlas.config import Config
from atlas.core import Atlas
OUT=Path(__file__).resolve().parent.parent/"results/recovery.json"
ROOT=Path.home()/"workspace/atlas"; out={}
tmp=Path(tempfile.mkdtemp(prefix="atlas-challenge-recovery-"))
# 1) SIGKILL during memory writes
db=tmp/"kill.db"
writer=f"""
import sys; sys.path.insert(0,{str(ROOT)!r})
from pathlib import Path
from atlas.config import Config
from atlas.core import Atlas
a=Atlas(Config(root=Path({str(ROOT)!r}),db_path=Path({str(db)!r}),workspace=Path({str(tmp/'ws')!r}),port=0))
i=0
while True:
    a.memory.add(f"seq {{i}}",f"payload sequence {{i}} "+"x"*500,"fact",f"seq{{i}}","kill-test")
    i+=1
"""
p=subprocess.Popen([sys.executable,"-c",writer],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
time.sleep(1.5); p.send_signal(signal.SIGKILL); p.wait()
a=Atlas(Config(root=ROOT,db_path=db,workspace=tmp/"ws",port=0))
mem=a.db.query("SELECT id,title FROM memories ORDER BY id")
fts=a.db.query("SELECT rowid FROM memories_fts")
mem_ids={m["id"] for m in mem}; fts_ids={r["rowid"] for r in fts}
seqs=sorted(int(m["title"].split()[1]) for m in mem)
out["sigkill_mid_write"]={"memories":len(mem),"integrity":a.db.query_one("PRAGMA integrity_check"),
 "memories_without_fts":len(mem_ids-fts_ids),"fts_without_memory":len(fts_ids-mem_ids),
 "sequence_gaps":(max(seqs)+1-len(seqs)) if seqs else None,"max_seq":max(seqs) if seqs else None,
 "search_works":len(a.memory.search("payload sequence",limit=5))>0}
a.close()
# 2) SIGKILL mid-task (slow test suite)
proj=tmp/"slowproj"; (proj/"tests").mkdir(parents=True)
(proj/"mod.py").write_text("def f():\n    return 1\n")
(proj/"tests/test_slow.py").write_text(
"import time,unittest\nclass T(unittest.TestCase):\n    def test_slow(self):\n        time.sleep(20)\n        self.assertTrue(True)\n")
db2=tmp/"task.db"
runner=f"""
import sys; sys.path.insert(0,{str(ROOT)!r})
from pathlib import Path
from atlas.config import Config
from atlas.core import Atlas
a=Atlas(Config(root=Path({str(ROOT)!r}),db_path=Path({str(db2)!r}),workspace=Path({str(tmp/'ws2')!r}),port=0))
t=a.orchestrator.create_task("slow","Audit slow project","code")
print(t["id"],flush=True)
a.orchestrator.run_task(t["id"],target=Path({str(proj)!r}))
"""
p=subprocess.Popen([sys.executable,"-c",runner],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True)
tid=int(p.stdout.readline().strip()); time.sleep(3); p.send_signal(signal.SIGKILL); p.wait()
a2=Atlas(Config(root=ROOT,db_path=db2,workspace=tmp/"ws2",port=0))
task=a2.orchestrator.get_task(tid)
out["sigkill_mid_task"]={"task_status_after_restart":task["status"],
 "steps":[(s["agent"],s["status"],s["attempts"]) for s in task["steps"]],
 "integrity":a2.db.query_one("PRAGMA integrity_check"),
 "orphan_test_processes_note":"check ps after run"}
# can it be rerun? (will take ~20s due to slow test; use short timeout config instead)
a2.config.tool_timeout=1.0
t0=time.perf_counter()
try:
    rerun=a2.orchestrator.run_task(tid,target=proj)
    out["sigkill_mid_task"]["rerun_status"]=rerun["status"]
    out["sigkill_mid_task"]["rerun_seconds"]=round(time.perf_counter()-t0,1)
except Exception as e:
    out["sigkill_mid_task"]["rerun_error"]=f"{type(e).__name__}: {e}"
a2.close()
# 3) corrupt / truncated DB copy
src=tmp/"good.db"; g=Atlas(Config(root=ROOT,db_path=src,workspace=tmp/"ws3",port=0))
g.seed(); g.close()
data=src.read_bytes()
for name,blob in [("truncated_half",data[:len(data)//2]),("garbage_header",b"NOTSQLITE"+data[9:]),
                  ("empty",b"")]:
    bad=tmp/f"{name}.db"; bad.write_bytes(blob)
    try:
        b=Atlas(Config(root=ROOT,db_path=bad,workspace=tmp/"ws3",port=0))
        out[name]={"opened":True,"counts":b.db.counts(),
                   "integrity":b.db.query_one("PRAGMA integrity_check")}
        b.close()
    except Exception as e:
        out[name]={"opened":False,"error":f"{type(e).__name__}: {e}"}
OUT.write_text(json.dumps(out,indent=2,ensure_ascii=False,default=str))
print(json.dumps(out,indent=2,ensure_ascii=False,default=str))
