"""Review declared post-reset drives of a proposed same-number replacement against real board nets."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from board_data import need
from enet_lands import compare, unique

ROLES={"input","hiz","open_drain","push_pull","supply","ground","passive","nc","analog_io"}


def screening(enet, profile, lands):
    for key in ("ref","original","candidate","source","mode"):
        need(isinstance(profile[key],str) and profile[key].strip(),"missing "+key)
    rails=profile["rails"]
    need(isinstance(rails,dict) and rails and all(k and v in ("high","low") for k,v in rails.items()),
         "declare rail levels")
    matched=[v for v in enet["components"].values() if v["props"]["Designator"]==profile["ref"]]
    need(len(matched)==1 and matched[0]["props"]["Manufacturer Part"]==profile["original"],
         "wrong starting part")
    pins=matched[0]["pinInfoMap"]
    rules=profile["pins"]
    need(isinstance(rules,dict) and pins and set(rules)==set(pins),"full pin inventory required")
    output=[]
    for pin,rule in rules.items():
        phases=rule["phases"]
        name=rule["function"]
        need(name and isinstance(phases,dict) and set(phases)=={"start","running"}
             and all(r in ROLES for r in phases.values()),"unknown role, missing phase or function")
        net=pins[pin]["net"]
        metal=[t for t in lands if t["part"]==profile["ref"] and t["pad"]==pin]
        need(metal and all(r["net"]==net for r in metal),"unverified land")
        flags=[]
        for when,role in phases.items():
            rail=rails.get(net)
            if rail and (role=="push_pull" or (role=="open_drain" and rail=="high")):
                flags.append(when+" driven pin directly on rail")
            if role=="nc" and net:
                flags.append(when+" NC connected")
            if role in ("supply","ground") and rail!=("high" if role=="supply" else "low"):
                flags.append(when+" power pin not on declared polarity")
        output.append(dict(pin=pin,was=pins[pin]["name"],net=net,function=name,
                           phases=phases,pad_ids=[t["id"] for t in metal],flags=flags))
    return dict(profile=profile, rows=output, flagged_pins=[t["pin"] for t in output if t["flags"]],
                scope="Same-number candidate only. Checks declared modes and declared rails. "
                      "No automatic inference of electrical type. No indirect resistor, address, "
                      "threshold, timing, placement or package approval.")


def run(enet,boards,spec):
    hashes={}
    def read(p):
        need(p.name not in hashes,"duplicate filename")
        b=p.read_bytes()
        hashes[p.name]=sha256(b).hexdigest()
        return json.loads(b,object_pairs_hook=unique)
    data,profile=read(enet),read(spec)
    need(boards,"missing board capture")
    first=None
    for board in boards:
        rows=compare(data,read(board),profile["project"],profile["pcb"])
        if first is None:first=rows
        need(rows==first,"pad map changed between captures")
    return dict(screening(data,profile,first),inputs=hashes,physical_count=len(first))


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("enet",type=Path)
    cli.add_argument("spec",type=Path)
    cli.add_argument("boards",type=Path,nargs="+")
    a=cli.parse_args()
    result=run(a.enet,a.boards,a.spec)
    print(json.dumps(result,indent=2,ensure_ascii=False))
    raise SystemExit(int(bool(result["flagged_pins"])))
