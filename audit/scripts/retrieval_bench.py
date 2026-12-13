#!/usr/bin/env python3
"""Retrieval quality: 2000+ memories, 120 labelled queries, seed 20261212."""
import json, random, statistics, sys, tempfile, time
from pathlib import Path
sys.path.insert(0,str(Path.home()/"workspace/atlas"))
from atlas.config import Config
from atlas.core import Atlas
OUT=Path(__file__).resolve().parent.parent/"results/retrieval.json"
rng=random.Random(20261212)
tmp=Path(tempfile.mkdtemp(prefix="atlas-challenge-retrieval-"))
atlas=Atlas(Config(root=Path.home()/"workspace/atlas",db_path=tmp/"r.db",workspace=tmp/"ws",port=0))
themes=["ocean","mountain","circuit","garden","library","rocket","violin","harbor","desert","glacier",
"market","temple","forest","bridge","museum","volcano","river","castle","observatory","workshop"]
fillers=["routine","weekly","general","ordinary","standard","regular","common","typical","daily","annual"]
t0=time.perf_counter(); ids=[]
# 1900 fillers
for i in range(1900):
    th=themes[i%len(themes)]
    ids.append(atlas.memory.add(f"{th} note {i}",f"{rng.choice(fillers)} {th} observation record {i} about {th} conditions and {th} maintenance schedule item {i%37}.",
        "experience",th,"challenge-corpus",0.5)["id"])
# 100 targets with unique entity+attribute
targets=[]
for i in range(100):
    th=themes[i%len(themes)]
    body=(f"The {th} entity zeta{i} has calibration code kappa{i} and operates with "
          f"turquoise{i} valves during the {th} inspection cycle number {i}.")
    mid=atlas.memory.add(f"{th} entity zeta{i}",body,"fact",f"entity{i}","challenge-corpus",0.9)["id"]
    targets.append((i,th,mid))
insert_s=time.perf_counter()-t0
queries=[]  # (category, query, relevant_id)
for i,th,mid in targets[:40]:
    queries.append(("exact",f"zeta{i} kappa{i} turquoise{i} valves",mid))
for i,th,mid in targets[40:60]:  # paraphrase with shared content words, no unique codes
    queries.append(("paraphrase",f"which {th} entity operates valves during inspection cycle {i}",mid))
syn={"ocean":"sea","mountain":"peak","circuit":"electronics","garden":"botanical","library":"books",
"rocket":"spacecraft","violin":"fiddle","harbor":"port","desert":"arid","glacier":"icefield"}
for i,th,mid in targets[60:80]:  # synonym: theme word replaced by word absent from corpus target
    queries.append(("synonym",f"{syn.get(th,th)} entity calibration inspection valves cycle {i}",mid))
for i,th,mid in targets[80:90]:  # negation
    queries.append(("negation",f"zeta{i} is not broken and never uses red valves kappa{i}",mid))
# obsolete: supersede 10 targets, query old unique code -> old must NOT appear; relevant = new id
obsolete=[]
for i,th,mid in targets[90:100]:
    new=atlas.memory.supersede(mid,f"{th} entity zeta{i} revised",
        f"The {th} entity zeta{i} now uses omega{i} calibration and silver valves.","challenge-update",0.95)
    obsolete.append((mid,new["id"]))
    queries.append(("obsolete_old_code",f"kappa{i} turquoise{i}",new["id"]))
    queries.append(("obsolete_new_code",f"zeta{i} omega{i} silver valves",new["id"]))
# contradictions: 10 pairs
contra_pairs=[]
for i in range(10):
    a=atlas.memory.add(f"Contra {i} A",f"The alpha{i} system is always enabled and active during operation.","fact",f"contra{i}","challenge",0.8)
    b=atlas.memory.add(f"Contra {i} B",f"The alpha{i} system is never enabled and not active during operation.","fact",f"contra{i}","challenge",0.8)
    contra_pairs.append((a["id"],b["id"]))
detected=atlas.memory.contradictions()
detected_pairs={(c["a"]["id"],c["b"]["id"]) for c in detected}
contra_found=sum(1 for p in contra_pairs if p in detected_pairs or (p[1],p[0]) in detected_pairs)

def metrics(rows):
    def p_at(k): return sum(len([x for x in r["hits"][:k] if x==r["rel"]])/k for r in rows)/len(rows) if rows else 0
    return {"n":len(rows),
      "precision@1":round(p_at(1),4),"precision@5":round(p_at(5),4),"precision@10":round(p_at(10),4),
      "recall@10":round(sum(r["rel"] in r["hits"][:10] for r in rows)/len(rows),4) if rows else 0,
      "mrr":round(sum(1/(r["hits"].index(r["rel"])+1) if r["rel"] in r["hits"] else 0 for r in rows)/len(rows),4) if rows else 0,
      "latency_ms_mean":round(statistics.mean(r["ms"] for r in rows),2) if rows else 0,
      "latency_ms_p95":round(sorted(r["ms"] for r in rows)[int(0.95*len(rows))-1],2) if rows else 0}
rows=[]
for cat,q,rel in queries:
    t=time.perf_counter(); hits=atlas.memory.search(q,limit=10); ms=(time.perf_counter()-t)*1000
    rows.append({"category":cat,"query":q,"rel":rel,"hits":[h["id"] for h in hits],"ms":round(ms,2)})
by={}
for cat in sorted({r["category"] for r in rows}): by[cat]=metrics([r for r in rows if r["category"]==cat])
old_returned=sum(1 for (old,new),r in zip(obsolete,[r for r in rows if r["category"]=="obsolete_old_code"]) if old in r["hits"])
out={"seed":20261212,"corpus_memories":atlas.db.counts()["memories"],"queries":len(queries),
 "insert_seconds_2000":round(insert_s,2),"insert_ops_per_sec":round(2000/insert_s,1),
 "overall":metrics(rows),"by_category":by,
 "obsolete_old_id_returned_in_top10":old_returned,
 "contradictions_planted":10,"contradictions_detected":contra_found,
 "contradiction_candidates_total":len(detected),
 "misses":[r for r in rows if r["rel"] not in r["hits"][:10]][:20]}
OUT.write_text(json.dumps(out,indent=2,ensure_ascii=False))
print(json.dumps({k:v for k,v in out.items() if k!="misses"},indent=2,ensure_ascii=False))
print("misses",len([r for r in rows if r["rel"] not in r["hits"][:10]]))
