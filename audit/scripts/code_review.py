#!/usr/bin/env python3
"""Static review of ATLAS source (read-only)."""
import ast, json, re
from collections import Counter
from pathlib import Path
ROOT = Path.home()/"workspace/atlas"
OUT = Path(__file__).resolve().parent.parent/"results/code_review.json"
files = sorted(p for p in ROOT.rglob("*.py") if ".git" not in p.relative_to(ROOT).parts and "workspace" not in p.relative_to(ROOT).parts and "__pycache__" not in p.parts)
mods=[]; all_funcs=[]; line_counter=Counter()
for p in files:
    src=p.read_text(errors="replace"); lines=src.splitlines()
    for l in lines:
        s=l.strip()
        if len(s)>25 and not s.startswith(("#",'"""',"import ","from ")): line_counter[s]+=1
    tree=ast.parse(src)
    funcs=[]
    for n in ast.walk(tree):
        if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)):
            length=(n.end_lineno or n.lineno)-n.lineno+1
            branches=sum(1 for c in ast.walk(n) if isinstance(c,(ast.If,ast.For,ast.While,ast.Try,ast.With,ast.BoolOp,ast.comprehension,ast.IfExp)))
            # max nesting via stack
            def depth(node,d=0):
                nd=d+1 if isinstance(node,(ast.If,ast.For,ast.While,ast.Try,ast.With)) else d
                return max([nd]+[depth(c,nd) for c in ast.iter_child_nodes(node)])
            ann = (1 if n.returns else 0)+sum(1 for a in n.args.args if a.annotation)
            total_ann = 1+len(n.args.args)
            entry={"file":str(p.relative_to(ROOT)),"name":n.name,"line":n.lineno,"length":length,
                   "complexity":1+branches,"nesting":depth(n),"docstring":ast.get_docstring(n) is not None,
                   "annotated":ann,"annotation_slots":total_ann}
            funcs.append(entry); all_funcs.append(entry)
    imports=[]
    for n in tree.body:
        if isinstance(n,ast.ImportFrom) and n.module: imports.append(n.module)
        if isinstance(n,ast.Import): imports += [a.name for a in n.names]
    mods.append({"file":str(p.relative_to(ROOT)),"lines":len(lines),"functions":len(funcs),
        "classes":sum(1 for n in ast.walk(tree) if isinstance(n,ast.ClassDef)),
        "imports":imports,
        "except_exception":len(re.findall(r"except Exception",src)),
        "bare_except":len(re.findall(r"except\s*:",src)),
        "todo_fixme":len(re.findall(r"TODO|FIXME",src)),
        "module_docstring":ast.get_docstring(tree) is not None})
# unused function names (heuristic: name occurs once in whole codebase incl tests/scripts/docs excluded py only)
corpus="\n".join(p.read_text(errors="replace") for p in files)
unused=[f for f in all_funcs if not f["name"].startswith("__") and len(re.findall(r"\b"+re.escape(f["name"])+r"\b",corpus))<=1]
result={
 "files":len(files),"total_lines":sum(m["lines"] for m in mods),"modules":mods,
 "functions_total":len(all_funcs),
 "functions_over_50_lines":[f for f in all_funcs if f["length"]>50],
 "functions_over_80_lines":[f for f in all_funcs if f["length"]>80],
 "complexity_over_10":[f for f in all_funcs if f["complexity"]>10],
 "nesting_over_4":[f for f in all_funcs if f["nesting"]>4],
 "docstring_coverage":round(sum(f["docstring"] for f in all_funcs)/max(1,len(all_funcs)),3),
 "annotation_coverage":round(sum(f["annotated"] for f in all_funcs)/max(1,sum(f["annotation_slots"] for f in all_funcs)),3),
 "duplicate_lines_over_25chars":[(l,c) for l,c in line_counter.most_common(20) if c>=3],
 "possibly_unused_functions":unused,
 "except_exception_total":sum(m["except_exception"] for m in mods),
 "bare_except_total":sum(m["bare_except"] for m in mods),
}
OUT.write_text(json.dumps(result,indent=2,ensure_ascii=False))
print(json.dumps({k:v for k,v in result.items() if k!="modules"},indent=2,ensure_ascii=False))
print("MODULES"); [print(m["file"],m["lines"],"funcs",m["functions"],"imports",m["imports"]) for m in mods]
