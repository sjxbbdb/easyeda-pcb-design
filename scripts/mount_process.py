"""Read-only comparison of normalized BOM, placement TSVs, PCB dump and assembly_windows report."""
from collections import defaultdict,Counter
import argparse,math,csv,json
from enet_lands import compare
from pathlib import Path
from assembly_windows import read,digest
from board_data import need,number,MM

def table(p):
    with p.open(encoding='utf-8-sig',newline='')as f:
        src=csv.DictReader(f,delimiter='\t')
        keys=src.fieldnames
        need(keys and all(keys)and len(keys)==len(set(keys)),"empty or duplicate headers")
        rows=list(src)
        need(rows and all(None not in r and None not in r.values()for r in rows),"malformed table")
        return rows

def purchases(bom):
    selected={}
    for v in bom:
        ids=[x.strip() for x in v["位号"].split(',')]
        need(len(ids)==int(v["数量"]) and v["封装"] and v["LCSC"] and v["厂家料号"],"missing part or wrong quantity")
        for ref in ids:
            need(ref and ref not in selected,"blank or repeated designator "+ref)
            selected[ref]=v
    return selected

def classify(row, physical):
    r=row["位号"]
    need(row["SMD"]in("Yes","No") and row["计入BOM"]in ("是","否"),"unknown assembly or BOM flag "+r)
    need(physical and all(p["type"]in ("smd","pth","npth")for p in physical),"missing or unknown land type")
    count=Counter(p["type"]for p in physical)
    surface=[p for p in physical if p['type']=='smd']
    need(all(p["layer"]=={"T":1,"B":2}[row["面"]]for p in surface),"SMD mount face mismatch "+r)
    has_print=any(p["paste_windows"]for p in surface)
    included=row["计入BOM"]=="是"
    review=[]
    if included and has_print and row["SMD"]=="No":review.append("retain_print_even_when_SMD_No")
    if included and count["pth"]:review.append("separate_PTH_process")
    if included and any(not p["paste_windows"]for p in surface):review.append("missing_or_intentionally_unprinted_SMD")
    if not included and has_print:review.append("DNP_print")
    if included and not surface and not count['pth']:review.append("mechanical_only")
    if included and any(p["type"]!='smd'and p["paste_windows"]for p in physical):review.append("hole_paste")
    return dict(ref=r,face=row["面"],counts=dict(count),in_bom=included,export_smd=row["SMD"],smd_paste=has_print,review=review)

def review(board,report,bom,cpl,enet):
    purchase=purchases(bom)
    mounts={v['位号']:v for v in cpl}
    comp={v['designator']:v for v in board['components']}
    need(len(comp)==len(board['components'])==len(mounts)==len(cpl)>0 and set(mounts)==set(comp),"placement inventory")
    need(set(purchase)=={r for r,v in mounts.items()if v['计入BOM']=='是'},"BOM inclusion mismatch")
    mapped=defaultdict(dict)
    need([s['face']for s in report['sides']]==["Top","Bottom"],"need both sides")
    for face in report["sides"]:
        for p in face['pads']:
            pk=mapped[p['ref']]
            if p['id']in pk:
                old=pk[p['id']]
                need(p['layer']==12 and all(p[k]==old[k]for k in ("pin","type","net","layer")),"unexpected duplicate pad")
                old["paste_windows"]+=p['paste_windows']
            else:pk[p['id']]={**p,"paste_windows":list(p["paste_windows"])}
    need(set(mapped)==set(comp) and sum(map(len,mapped.values()))==report['physical'],"assembly coverage mismatch")
    result=[]
    for r,c in sorted(comp.items()):
        row=mounts[r]
        need(set(mapped[r])=={p["primitiveId"]for p in c["pads"]},"stale pad list "+r)
        need(row['面']=={1:'T',2:'B'}[c['layer']],"mounted face changed "+r)
        need(row['原生器件名'] and row['原生器件名']==row['定位表器件名'],"placement identity "+r)
        props=enet["components"][c["uniqueId"]]["props"]
        flag=props.get("Add into BOM")
        if "Add into BOM" in props:
            need(flag in ("yes","no") and (flag=="yes")== (r in purchase),
                 "invalid or inconsistent enet BOM flag "+r)
        if r in purchase:
            need(c["device"]==purchase[r]["厂家料号"]==props["Manufacturer Part"] and
                 props["Supplier Part"]==purchase[r]["LCSC"],"MPN or supplier mismatch "+r)
            need(row["采购编号"]==purchase[r]["LCSC"] and row["候选封装"]==row["坐标封装"]==purchase[r]["封装"],"package or ordering code "+r)
        q=classify(row,list(mapped[r].values()))
        # Retain the historical DNP_print warning code for existing callers.
        # Neither BOM membership nor paste proves the actual assembly state.
        q.update(enet_bom=flag,assembly_state="unknown")
        pick=[number(float(row['贴片机中心'+k])) for k in "XY"]
        origin=[number(float(row["封装原点"+k])) for k in "XY"]
        error=math.dist(origin,[number(c[k])*MM for k in "xy"])
        angular=abs(math.remainder(number(float(row["坐标角度"]))-number(c["rotation"]),360))
        need(error<.001 and angular<.001,"placement origin, orientation or units "+r)
        offset=math.dist(origin,pick)
        if offset>.01:q['review'].append('check_pick_point')
        q.update(origin_error_mm=error,angle_diff_deg=angular,pick_offset_mm=offset,pick_minus_origin_mm=[x-y for x,y in zip(pick,origin)])
        result.append(q)
    return dict(rows=result,parts=len(purchase),printed_SMD=sum(q['smd_paste']and q['in_bom']for q in result),
                unverified_bom_refs=[q["ref"] for q in result if q["enet_bom"] is None],
                scope="Normalized source data review only. Verify package, polarity, nozzle, rotation, mixed assembly and DNP instructions. No fabrication files written.")

def check(enet,dump,windows,bom,cpl):
    data=read(windows)
    need(data['hashes'][dump.name]==digest(dump),"stale readback")
    need(data["hashes"][enet.name]==digest(enet),"stale schematic")
    doc,board=read(enet),read(dump)
    compare(doc,board,data["profile"]["project"],data["profile"]["pcb"])
    info=review(board,data,table(bom),table(cpl),doc)
    info["hashes"]={p.name:digest(p)for p in (enet,dump,windows,bom,cpl)}
    return info

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    for n in ('enet','dump','windows','bom','cpl'):cli.add_argument(n,type=Path)
    print(json.dumps(check(**vars(cli.parse_args())),ensure_ascii=False,indent=2,allow_nan=False))
