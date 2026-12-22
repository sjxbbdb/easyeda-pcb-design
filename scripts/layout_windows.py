"""Local placement and return geometry from net-labelled four-layer CAM. All inputs in mm."""
from math import dist
from shapely import LineString, Point, MultiPoint, union_all
from shapely.ops import nearest_points
from board_data import need, number

def fields(row, names):
    need(isinstance(row, dict) and set(row)==set(names.split()), "unknown or missing window fields")


def label(s):
    need(isinstance(s,str) and s and s.strip()==s and not s.startswith("@"),"missing name or synthetic net")
    return s


def xy(v):
    need(isinstance(v,list) and len(v)==2,"expected two coordinates")
    return tuple(number(t) for t in v)


def copper(bank, layer, net):
    shape=bank.get((layer,label(net)))
    need(shape is not None and shape.is_valid and shape.area>0, "missing copper on "+layer+" for "+net)
    return shape


def holes_mask(rows):
    circles=[]
    for x,y,d in rows:
        need(number(d)>0,"bad bore")
        circles.append(Point(number(x),number(y)).buffer(d/2,quad_segs=64))
    return union_all(circles)


def ribbon(spec, bank, holes, via_cloud=None, mask_mm=0):
    """Check one/two parallel straight strips including their intervening space.
    Widths are declared minimum copper to cover, not a CAD-derived impedance.
    """
    fields(spec,"id source face ref margin_mm strips")
    name=label(spec["id"])
    label(spec["source"])
    face=spec["face"]
    need(face in ("L1","L4"), "outer signals only")
    layer={"L1":"L2","L4":"L3"}[face]
    ref=label(spec["ref"])
    margin=number(spec["margin_mm"])
    strips=spec["strips"]
    need(margin>=0 and isinstance(strips,list) and len(strips) in (1,2),"bad strip count or margin")
    all_nets={ref}
    bands=[]
    for item in strips:
        fields(item,"net a b width_mm")
        net=label(item["net"])
        need(net not in all_nets,"duplicate or reference net")
        all_nets.add(net)
        a,b=xy(item["a"]),xy(item["b"])
        w=number(item["width_mm"])
        need(w>0 and dist(a,b)>0,"bad straight segment")
        if bands:
            need(dist((b[0]-a[0],b[1]-a[1]),direction)<1e-6 and
                 abs((a[0]-start[0])*direction[0]+(a[1]-start[1])*direction[1])<1e-6*dist(a,b),
                 "align transverse sections and orient strips alike")
        else:
            direction=b[0]-a[0],b[1]-a[1]
            start=a
        strip=LineString([a,b]).buffer(w/2,cap_style="flat")
        need(copper(bank,face,net).covers(strip) and not holes.intersects(strip),
             "missing continuous probe copper, hole, wrong net or oversize window for "+net)
        need(all(strip.disjoint(other) for other in bands),"touching bands")
        bands.append(strip)
    tracks=union_all(bands)
    core=tracks.convex_hull
    window=core.buffer(margin,quad_segs=32) if margin else core
    plane=copper(bank,layer,ref).difference(holes)
    missing=window.difference(plane)
    core_missing=core.difference(plane)
    status="gap" if not plane.covers(core) else ("margin" if not plane.covers(window) else "covered")
    need(number(mask_mm)>=0,"invalid transition mask")
    # Comparison only. Never suppress the raw opening or its review flag.
    exclusion=union_all([v.buffer(mask_mm) for n in all_nets-{ref}
                         for v in (via_cloud or {}).get(n,[])])
    return dict(id=name,source=spec["source"],face=face,layer=layer,ref=ref,status=status,
                margin_mm=margin,under_strips_mm2=tracks.difference(plane).area,
                between_mm2=core.difference(tracks).difference(plane).area,
                core_missing_mm2=core_missing.area,window_missing_mm2=missing.area,
                via_margin_mm=mask_mm,near_signal_vias_mm2=core_missing.intersection(exclusion).area,
                outside_signal_vias_mm2=core_missing.difference(exclusion).area,
                bore_overlap_mm2=window.intersection(holes).area,
                missing_bounds_mm=None if missing.is_empty else missing.bounds,
                example_xy_mm=None if missing.is_empty else list(missing.representative_point().coords[0]))


def ports(spec,pads,vias=None):
    """Compare both ends of a decoupler and same-face island association, no route length claim."""
    fields(spec,"id source pins supply ground")
    label(spec["source"])
    ids=spec["pins"]
    need(isinstance(ids,list) and len(ids)==4 and len(set(ids))==4,
         "order: IC supply, capacitor supply, capacitor return, IC return")
    v,g=map(label,(spec["supply"],spec["ground"]))
    need(v!=g,"shorted supply")
    found=[]
    for k,n in zip(ids,[v,v,g,g]):
        choices=pads.get(label(k),[])
        need(len(choices)==1 and choices[0][1]==n,"ambiguous or wrong pin "+k)
        found.append(choices[0])
    need(len({q[0] for q,n,shape in found})==1,"different placement sides")
    need(ids[0].rsplit(".",1)[0]==ids[3].rsplit(".",1)[0] and
         ids[1].rsplit(".",1)[0]==ids[2].rsplit(".",1)[0] and
         ids[0].rsplit(".",1)[0]!=ids[1].rsplit(".",1)[0],"expected one IC and one capacitor")
    a,b,c,d=[row[-1] for row in found]
    face=found[0][0][0]
    # Use physical via flashes on their own outer island and on the same inner GND.
    # Retain planar evidence only. Distance cannot establish current sharing.
    def access(entry):
        (side,node),net,pad=entry
        result=[]
        for n,faces,ident,pt in vias or []:
            if n!=net:
                continue
            lookup={q[0]:(q,shape) for q,shape in faces}
            if lookup[side][0]!=(side,node):
                continue
            result.append((pad.distance(lookup[side][1]),ident,pt,lookup["L2"][0]))
        return result
    via_evidence=None
    if vias is not None:
        left,right=access(found[2]),access(found[3])
        choices=[(a[0]+b[0]+dist(a[2],b[2]),a,b) for a in left for b in right
                 if a[3]==b[3] and a[1]!=b[1]]
        via_evidence=dict(cap_via_count=len(left),ic_via_count=len(right),shared_L2_candidate=None)
        if choices:
            _,x,y=min(choices)
            via_evidence["shared_L2_candidate"]=dict(cap_xy_mm=x[2],ic_xy_mm=y[2],
               cap_land_gap_mm=x[0],ic_land_gap_mm=y[0],via_pitch_mm=dist(x[2],y[2]))
    return dict(id=label(spec["id"]),pins=ids,source=spec["source"],face=face,return_vias=via_evidence,
                supply_edge_mm=a.distance(b),return_edge_mm=c.distance(d),
                supply_same_face_island=found[0][0]==found[1][0],
                return_same_face_island=found[2][0]==found[3][0],
                pad_center_hull_mm2=MultiPoint([s.centroid for s in (a,b,c,d)]).convex_hull.area)


def proximity(spec,bank):
    fields(spec,"id source a b")
    label(spec["source"])
    pair=[]
    nets=set()
    for key in ("a","b"):
        need(isinstance(spec[key],list) and len(spec[key])==2, "expected face and net")
        face,net=spec[key]
        need(face in ("L1","L2","L3","L4") and net not in nets,"bad layer or repeated net")
        pair.append(copper(bank,face,net))
        nets.add(net)
    a,b=pair
    return dict(id=label(spec["id"]),source=spec["source"],a=spec["a"],b=spec["b"],
                xy_gap_mm=a.distance(b),projected_overlap_mm2=a.intersection(b).area,
                closest_xy_mm=[list(v.coords[0]) for v in nearest_points(a,b)])


def evaluate(spec,bank,pads,drills,via_cloud=None,mask_mm=0,vias=None):
    fields(spec,"ribbons ports proximity")
    need(all(isinstance(seq,list) for seq in spec.values()),"expected window lists")
    ids=[label(s["id"]) for seq in spec.values() for s in seq]
    need(ids and len(ids)==len(set(ids)),"empty or duplicate window IDs")
    holes=holes_mask(drills)
    return dict(ribbons=[ribbon(s,bank,holes,via_cloud,mask_mm) for s in spec["ribbons"]],
                ports=[ports(s,pads,vias) for s in spec["ports"]],
                proximity=[proximity(s,bank) for s in spec["proximity"]],
                scope="Selected minimum strips only. Ports and proximity are observations. No impedance, EMC, current, RF match, loaded loop or release verdict.")
