"""Measure nominal conductive cross-sections and partition terminals on one face; no EDA writes."""
import argparse,json,math
from pathlib import Path
from zipfile import ZipFile
from collections import Counter,defaultdict
import shapely as sh
from board_data import need,MM,number,LAYERS
from assembly_windows import read,digest,plate
from through_drills import inventory
from enet_lands import compare

def station(face, point, direction, reach):
    """One normal segment through point; never add adjacent unconnected strips."""
    x,y=point.x,point.y
    dx,dy=direction
    ray=sh.LineString([(x+dy*reach,y-dx*reach),(x-dy*reach,y+dx*reach)])
    segments=[g for g in sh.get_parts(ray.intersection(face)) if g.length>0 and g.distance(point)<1e-7]
    need(len(segments)==1,"unresolved cross-section")
    return segments[0],max(point.distance(sh.Point(v)) for v in (segments[0].coords[0],segments[0].coords[-1]))>=reach-1e-7

def contacts(face,labels):
    touches=[]
    for name,g in labels:
        if face.intersection(g).area>1e-8:touches.append(name)
    return sorted(touches)

def slit(face,line,labels,margin=.002):
    """Cut a narrow stripe at one witness, extending just beyond the local edge."""
    need(line.length>0 and 0<number(margin)<=.01,"empty slit or invalid margin")
    g=line.buffer(margin,cap_style=3)
    if any(g.intersects(w)for n,w in labels):return dict(state='touches_contact')
    pieces=[k for k in sh.get_parts(face-g) if k.area>1e-9]
    if len(pieces)==1:return dict(state="local_bypass")
    groups=[contacts(p,labels)for p in pieces]
    need(sorted(sum(groups,[]))==sorted(n for n,w in labels),"slit changes contact inventory")
    groups=sorted((z for z in groups if z),key=lambda r:(len(r),r))
    if len(groups)<2:return dict(state="no_terminal_separated")
    return dict(state="split",groups=groups)

def measure(face,labels,start,end,width,step,reach):
    need(0<number(step)<=.1 and 0<number(width)<number(reach)<=20 and start!=end,"invalid width or sampling")
    need(face.geom_type=="Polygon"and face.is_valid and len(set(n for n,w in labels))==len(labels),"invalid copper or contact identities")
    axis=sh.LineString([start,end])
    d=axis.length
    vec=((end[0]-start[0])/d,(end[1]-start[1])/d)
    reserved=sh.union_all([g for n,g in labels if g.intersects(axis)])
    free=axis-reserved
    ans=dict(length_mm=d,drawn_width_mm=width,free_axis_mm=free.length,contact_count=len(labels),
             intervals=[],samples=0,minimum_mm=None,section_mm=None,witness_mm=None,cut=None)
    if free.length<1e-6:
        ans["cut"]=dict(state="axis_in_contacts")
        return ans
    samples=[]
    for frag in sh.get_parts(free):
        if frag.length<1e-7:continue
        n=max(1,math.ceil(frag.length/step))
        ans['intervals'].append([list(frag.coords[0]),list(frag.coords[-1])])
        for i in range(n):
            p=frag.interpolate((i+.5)/n,normalized=True)
            line,clipped=station(face,p,vec,reach)
            samples.append((round(line.length,8),abs(axis.project(p)-d*.5),p,line,clipped))
    need(samples,"no supported sample")
    w,_,p,line,clipped=min(samples,key=lambda t:t[:2])
    ans.update(samples=len(samples),minimum_mm=w,section_mm=list(line.coords),witness_mm=[p.x,p.y])
    if clipped:ans["cut"]=dict(state="truncated")
    else:
        ans["cut"]=slit(face,line,labels)
        if ans['cut']['state']=='touches_contact':
            for h,_,q,seg,cap in sorted(samples,key=lambda t:t[:2]):
                if cap:continue
                trial=slit(face,seg,labels)
                if trial["state"]!="touches_contact":
                    ans['cut']=dict(trial,alternate_witness_mm=[q.x,q.y],alternate_section_mm=list(seg.coords),alternate_width_mm=h)
                    break
    return ans

def report(enet,dump,cam,receipt,spec):
    board=read(dump);cfg=read(spec);m=read(receipt)
    need(board['copperLayers']==4 and m['pcb']==cfg['pcb'] and cfg['source'],"missing reference")
    need(all(m['sha256'][p.name]==digest(p)for p in [cam,dump]),"wrong board or artwork")
    compare(read(enet),board,cfg['project'],cfg['pcb'])
    inventory(cam)
    lines=board['copper']['lines']
    wanted=cfg['lines']
    table={t['primitiveId']:t for t in lines}
    need(len(table)==len(lines)and len(wanted)>0 and len({s['id']for s in wanted})==len(wanted),"invalid track inventory")
    rows=[]
    with ZipFile(cam)as z:
        for layer in [1,2]:
            side=plate(layer==1,board,z)
            polygons=[p for p in sh.get_parts(side['metal'])if p.area>0]
            tree=sh.STRtree(polygons)
            faces=defaultdict(list)
            def bind(key,n,g):
                hits=[int(p)for p in tree.query(g,predicate="intersects")if polygons[p].intersection(g).area>1e-8]
                need(len(hits)==1,"invalid contact or ambiguous island "+key)
                faces[hits[0]].append((key,n,g))
            for land,p in side['rows']:
                if p['type']!='npth':bind(p['ref']+'.'+p['pin']+'#'+p['id'],p['net'],land)
            for v in board['copper']['vias']:
                if not v["net"]:continue
                g=sh.Point(v['x']*MM,v['y']*MM).buffer(v['diameter']*MM/2,quad_segs=64)
                bind('@'+v['primitiveId'],v['net'],g)
            for ref in wanted:
                t=table[ref['id']]
                need(t['net']==ref['net'] and t['layer']in(1,2) and LAYERS[t["layer"]]==ref['layer'],"stale or inner track")
                if t['layer']!=layer:continue
                a,b=[tuple(t[k+axis]*MM for axis in 'XY')for k in ('start','end')]
                width=t['lineWidth']*MM
                need(abs(width-ref['width_mm'])<.00001 and math.dist(a,ref['start'])<.00001 and math.dist(b,ref['end'])<.00001,"changed width or endpoint")
                center=sh.LineString([a,b])
                picks=[(polygons[p].intersection(center).length,int(p))for p in tree.query(center,predicate="intersects")]
                need(picks,"centreline misses copper")
                _,idx=max(picks)
                need(faces[idx]and {n for key,n,g in faces[idx]}=={t['net']},"no exclusive anchored metal "+ref['id'])
                labels=sorted((key,g)for key,n,g in faces[idx])
                need((center-polygons[idx]-sh.union_all([g for key,g in labels])).length<.00001,"broken trace")
                answer=measure(polygons[idx],labels,a,b,width,cfg['step_mm'],cfg['reach_mm'])
                rows.append(dict(id=ref['id'],net=t['net'],layer=ref['layer'],**answer))
    need(len(rows)==len(wanted),"coverage incomplete")
    return dict(source=cfg['source'],hashes={p.name:digest(p)for p in [enet,dump,cam,receipt,spec]},rows=rows,
          states=dict(Counter(v['cut']['state']for v in rows)),
          scope="Approximate nominal sections, excluding pad and via projections along centreline. Partitions are for a single face only, other layers may reconnect. No load, thermal or process validation.")
if __name__=='__main__':
    argv=argparse.ArgumentParser(description=__doc__)
    for k in ('enet','dump','cam','receipt','spec'):argv.add_argument(k,type=Path)
    print(json.dumps(report(**vars(argv.parse_args())),indent=2,ensure_ascii=False,allow_nan=False))
