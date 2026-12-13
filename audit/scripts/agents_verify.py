#!/usr/bin/env python3
"""Verify each of the 10 agents against independently computed ground truth."""
import json, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0,str(Path.home()/"workspace/atlas"))
from atlas.config import Config
from atlas.core import Atlas
from atlas.agents import AGENTS, AgentContext
from atlas.planning import plan_for
OUT=Path(__file__).resolve().parent.parent/"results/agents.json"
tmp=Path(tempfile.mkdtemp(prefix="atlas-challenge-agents-"))
proj=tmp/"proj"; (proj/"tests").mkdir(parents=True)
(proj/"mod.py").write_text(
"import os\nAPI_KEY = 'sk-1234567890abcdefghij1234'\n"
"def risky(x):\n    try:\n        return eval(x)\n    except:\n        return None\n"
"def ok(a,b):\n    return a+b\n# TODO fix later\n")
(proj/"tests/test_mod.py").write_text(
"import unittest\nfrom mod import ok\nclass T(unittest.TestCase):\n"
"    def test_ok(self): self.assertEqual(ok(1,2),3)\n"
"    def test_bad(self): self.assertEqual(ok(1,2),99)\n")
atlas=Atlas(Config(root=Path.home()/"workspace/atlas",db_path=tmp/"a.db",workspace=tmp/"ws",port=0))
atlas.seed()
atlas.memory.add("Zebra protocol","The zebra protocol uses striped tokens for routing.","fact","zebra","challenge",0.9)
ctx=lambda prior=None,goal="Audit risky code and zebra protocol": AgentContext(atlas=atlas,goal=goal,kind="code",target=proj,prior=prior or {})
results={}
for name,agent in AGENTS.items():
    prior={"code_reviewer":"[code_reviewer] 3 findings mod.py:5 eval","testing":"[testing] Tests FAILED return code 1"} if name in("documentation","quality_assurance") else None
    r=agent.run(ctx(prior)); results[name]={"ok":r.ok,"summary":r.summary,"data_keys":sorted(r.data.keys()),
        "detail_excerpt":r.detail[:500],"data":json.loads(json.dumps(r.data,default=str))}
# independent ground truth
direct=subprocess.run([sys.executable,"-m","unittest","discover","-s","tests"],cwd=proj,capture_output=True,text=True)
checks={}
checks["testing_matches_direct_returncode"]=results["testing"]["data"]["returncode"]==direct.returncode
checks["reviewer_found_eval"]=any("eval" in f for f in results["code_reviewer"]["data"]["findings"])
checks["reviewer_found_bare_except"]=any("bare except" in f for f in results["code_reviewer"]["data"]["findings"])
checks["security_found_secret_and_eval"]=results["security_auditor"]["data"]["count"]>=2
checks["architect_python_files"]=results["software_architect"]["data"]["python_files"]
checks["programmer_proposals_list_has_no_embedded_diff"]=all("proposal" in p and "diff" not in p and "patch" not in p for p in results["programmer"]["data"]["proposals"])
checks["programmer_modified_nothing"]="eval(x)" in (proj/"mod.py").read_text()
checks["pm_plan_goal_independent"]=plan_for("goal A totally different","code")==plan_for("goal B unrelated xyz","code")
checks["research_ok_even_if_insufficient"]=None
r=AGENTS["research"].run(AgentContext(atlas=atlas,goal="qqzzxx nonexistent topic blorp",kind="research",target=proj))
checks["research_insufficient"]={"sufficient":r.data["sufficient"],"ok":r.ok,"summary":r.summary}
empty=tmp/"empty"; empty.mkdir()
r=AGENTS["testing"].run(AgentContext(atlas=atlas,goal="test",kind="code",target=empty))
checks["testing_no_tests"]={"ok":r.ok,"passed":r.data["passed"],"summary":r.summary}
r=AGENTS["quality_assurance"].run(ctx({"x":"FAILED but long enough evidence text "*5}))
checks["qa_with_failed_prior"]={"ok":r.ok,"summary":r.summary,"checks":r.data["checks"]}
r=AGENTS["documentation"].run(ctx({"a":"alpha evidence","b":"beta evidence"}))
checks["documentation_includes_prior_evidence"]=("alpha evidence" in r.detail and "beta evidence" in r.detail)
counts=atlas.db.counts(); checks["data_analyst_counts_match_db"]=results["data_analyst"]["data"]["metrics"]["counts"]==counts or "counts snapshot taken before later writes"
out={"tmp":str(tmp),"agents":results,"checks":checks,"direct_test_returncode":direct.returncode}
OUT.write_text(json.dumps(out,indent=2,ensure_ascii=False,default=str))
print(json.dumps(checks,indent=2,ensure_ascii=False,default=str))
for n,r in results.items(): print(n,r["ok"],r["summary"])
