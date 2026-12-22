"""Offline study cards. No network calls, subprocesses or writes."""
import argparse
import ast
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
STAGES = ("brief","architecture","schematic","pcb","prototype","release")
DEFAULT = ROOT / "assets" / "study.json"


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def url(s):
    check(isinstance(s,str) and s.strip()==s and not any(c.isspace() for c in s), "invalid URL")
    p=urlsplit(s)
    check(p.scheme=="https" and p.hostname and "@" not in p.netloc and p.port is None,
          "expected public HTTPS source without userinfo")
    return p


def repo(s):
    """Map observed public repo, file or issue links to the same project, never follow redirects."""
    p=url(s)
    if p.hostname not in ("github.com","www.github.com","gitee.com","www.gitee.com"):
        return None
    path=p.path.strip("/").split("/")
    if len(path)<2 or path[0].lower() in {"orgs","topics","users","search","explore","marketplace","features",
                                          "settings","collections","sponsors","apps","trending","login","about"}:
        return None
    a,b=path[0].lower(),path[1].lower().removesuffix(".git")
    if any(not re.fullmatch(r"[\w.-]+",x,re.ASCII) or x in {".",".."} for x in (a,b)):
        return None
    return p.hostname.removeprefix("www.")+"/"+a+"/"+b


def discover(text, sources):
    """Only parse links already present in visible text. Never infer a recommendation."""
    found={}
    for s in re.findall(r"https://(?:www\.)?(?:github|gitee)\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",text,re.I):
        k=repo(s.rstrip("."))
        if k:
            found[k]=[i for i,r in sources.items() if repo(r["url"])==k]
    return found


def validate(d):
    src, cards=d["sources"],d["cards"]
    check(isinstance(src,dict) and src and isinstance(cards,list) and cards,"empty study bank")
    seen=set()
    for i,r in src.items():
        check(all(isinstance(r.get(k),str) and r[k].strip() for k in ("locator","rights","kind","url")),"incomplete source")
        p=url(r["url"])
        check(r["kind"] in ("skill","vendor","guide","course","forum","example"),"source type")
        if r["kind"]=="skill":
            check(repo(r["url"]) and re.fullmatch(r"/[^/]+/[^/]+/blob/[0-9a-f]{40}/.+",p.path)
                  and re.fullmatch("[0-9a-f]{40}",r.get("blob","")),"pin upstream commit and file blob")
            key=("blob",r["blob"])
        else:
            key=(r["url"],r["locator"])
        check(key not in seen,"repeated source, add leads to its original entry")
        seen.add(key)
        for lead in r.get("leads",[]):
            url(lead["url"])
            check(lead["type"] in ("author","user","index","mention") and lead["note"].strip(),"unclassified lead")
    ids=set()
    tests={}
    for c in cards:
        check(all(isinstance(c.get(k),str) and c[k].strip() for k in
                  ("id","topic","question","answer","counterexample","limit","test")),"empty study field")
        check(c["id"] not in ids,"duplicate card")
        ids.add(c["id"])
        check(isinstance(c["stages"],list) and c["stages"] and set(c["stages"])<=set(STAGES),"stage")
        kinds={src[k]["kind"] for k in c["sources"]}
        check(len(kinds)>=2 and kinds.intersection({"vendor","guide"}),"missing independent technical reference")
        name,method=c["test"].split("::")
        check(re.fullmatch(r"test_\w+\.py",name) and method.startswith("test_"),"test filename")
        if name not in tests:
            tree=ast.parse((ROOT/"tests"/name).read_text(encoding="utf-8"))
            tests[name]={n.name for n in ast.walk(tree) if isinstance(n,ast.FunctionDef)}
        check(method in tests[name],"missing local example "+c["test"])
    return d


def unique(entries):
    out={}
    for k,v in entries:
        check(k not in out,"duplicate JSON field "+k)
        out[k]=v
    return out


def read(path=DEFAULT):
    return validate(json.loads(path.read_text(encoding="utf-8"),object_pairs_hook=unique))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    source=ap.add_mutually_exclusive_group()
    source.add_argument("--bank",type=Path,default=DEFAULT)
    source.add_argument("--personal",action="store_true",help="Include validated local daily cards")
    modes=ap.add_mutually_exclusive_group()
    modes.add_argument("--scan",type=Path,help="extract GitHub/Gitee projects from visible public post text")
    modes.add_argument("--check",action="store_true")
    modes.add_argument("--reveal",action="store_true",help="show answers and evidence after attempting the questions")
    ap.add_argument("--stage",choices=STAGES)
    ap.add_argument("--topic",default="")
    a=ap.parse_args()
    try:
        if a.personal:
            from daily import personal
            d=personal()
        else:
            d=read(a.bank)
        src=d["sources"]
        if a.scan:
            out=discover(a.scan.read_text(encoding="utf-8"),src)
        elif a.check:
            out=dict(sources=len(src),cards=len(d["cards"]),scope="metadata and test references only")
        else:
            out=[]
            for c in d["cards"]:
                if (a.stage and a.stage not in c["stages"]) or a.topic.lower() not in (c["topic"]+" "+c["id"]).lower():
                    continue
                item={k:c[k] for k in ("id","topic","question","stages")}
                if a.reveal:
                    item.update(c,evidence={i:src[i] for i in c["sources"]})
                out.append(item)
        print(json.dumps(out,ensure_ascii=False,indent=2))
        return 0 if out else 1
    except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError,SyntaxError) as exc:
        ap.error(str(exc))


if __name__=="__main__":
    raise SystemExit(main())
