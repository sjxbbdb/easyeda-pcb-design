"""Compare an EasyEDA Pro enet 2.0.0 to one or more identified PCB snapshots.
One record per physical land, even when the symbol number is repeated.
"""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
from board_data import need, number


def unique(pairs):
    d={}
    for k,v in pairs:
        need(k not in d, "duplicate JSON key: "+k)
        d[k]=v
    return d


def hole_only(pad):
    h=pad.get("hole")
    return (pad["net"]=="" and pad["layer"]==12 and pad.get("metallization") is False and
            type(h) is list and len(h)==2 and h[0]=="ROUND" and number(h[1])>0)


def compare(enet,board,project,pcb):
    cap=board["capture"]
    need(enet["version"]=="2.0.0" and cap["identityVerified"] is True and
         cap["documentType"]=="pcb" and board["componentsAvailability"]=="available" and
         pcb and pcb==cap["documentUuid"] and project and
         project==enet["projectId"]==cap["projectUuid"],"identity or enet version mismatch")
    parts=enet["components"]
    need(isinstance(parts,dict) and parts and len(parts)==len(board["components"]),"component counts differ")
    seen=set()
    labels=set()
    physical=set()
    rows=[]
    for comp in board["components"]:
        uid,ref=comp["uniqueId"],comp["designator"]
        need(ref and uid and uid in parts and uid not in seen and ref not in labels and
             parts[uid]["props"]["Designator"]==ref, "ambiguous or inconsistent part: "+str(ref))
        seen.add(uid)
        labels.add(ref)
        pins=parts[uid]["pinInfoMap"]
        need(isinstance(pins,dict) and comp["pads"],"incomplete pin or pad inventory")
        for k,pin in pins.items():
            need(isinstance(k,str) and k and k==pin["number"] and isinstance(pin["net"],str),
                 "malformed pin: "+ref+"."+str(k))
        found=set()
        for p in comp["pads"]:
            key,land=p["padNumber"],p["primitiveId"]
            need(land and land not in physical and key and isinstance(key,str),"duplicate pad ID or missing number")
            physical.add(land)
            if key in pins:
                symbol=pins[key]
                need(symbol["net"]==p["net"],"pad net mismatch: "+ref+"."+key)
                kind="assigned" if p["net"] else "blank"
                found.add(key)
            else:
                need(hole_only(p),"extra electrical or unsupported mechanical pad: "+ref+"."+key)
                symbol={}
                kind="mechanical"
            rows.append(dict(part=ref,uid=uid,pad=key,id=land,layer=p["layer"],pin=symbol.get("name",""),
                             enet=symbol.get("net"),net=p["net"],kind=kind))
        need(set(pins)==found,"missing schematic pin on board: "+ref)
    return sorted(rows,key=lambda x:(x["part"],x["pad"],x["id"]))


def run(enet,dumps,project,pcb):
    hashes={}
    def read(p):
        raw=p.read_bytes()
        need(p.name not in hashes, "input filenames must be distinct")
        hashes[p.name]=sha256(raw).hexdigest()
        return json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique)
    data=read(enet)
    need(dumps,"missing board dump")
    first=None
    for p in dumps:
        rows=compare(data,read(p),project,pcb)
        if first is None:
            first=rows
        need(first==rows,"physical ID, face or mapping changed between captures")
    return dict(project=project,pcb=pcb,inputs=hashes,components=len(data["components"]),
                symbols=sum(len(v["pinInfoMap"]) for v in data["components"].values()),
                named_nets=len({r["net"]for r in first if r["net"]}),physical=len(first),
                holes=sum(t["kind"]=="mechanical" for t in first),rows=first,
                scope="Requires a separately confirmed schematic-board association. Checks physical IDs, layers and mapping only. Blank nets require NC or mechanical review. No proof of component selection, pin functions or copper connectivity.")


if __name__=="__main__":
    ap=ArgumentParser(description=__doc__)
    ap.add_argument("enet",type=Path)
    ap.add_argument("dumps",nargs="+",type=Path)
    ap.add_argument("--project",required=True)
    ap.add_argument("--pcb",required=True)
    try:
        print(json.dumps(run(**vars(ap.parse_args())),indent=2,allow_nan=False,ensure_ascii=False))
    except (ValueError,TypeError,KeyError,IndexError,OSError,AttributeError)as exc:
        ap.error(str(exc))
