"""Offline pin-net contract and same-revision poured-copper witness checks.
Use normalized data from independent sources. Does not invoke an editor or run native DRC.
"""
import argparse,hashlib,json,math,re,sys
from pathlib import Path

def name(x):
    if not isinstance(x,str) or not x.strip() or x!=x.strip() or x.lower() in ('?', 'unknown','undefined','null'):
        raise ValueError('missing or ambiguous text')
    return x
def positive(x):
    if type(x) not in (int,float) or not math.isfinite(x) or x<=0:raise ValueError('a positive dimension is required')
    return x
def sha(x):
    if not re.fullmatch('[0-9a-f]{64}',name(x)):raise ValueError('bad SHA-256')
    return x
def mapping(rows):
    if not isinstance(rows,list) or not rows:raise ValueError('missing pin rows')
    m={}
    for r in rows:
        key=name(r['pin'])
        if key in m:raise ValueError('duplicate endpoint '+key)
        m[key]=name(r['net'])
    return m
def check(obj):
    problems=[]
    ref=mapping(obj['expected'])
    read={key:mapping(obj[key]) for key in ('schematic','board')}
    if any(r.get('role') in ('tab','thermal','shield') and not r.get('source') for r in obj['expected']):
        raise ValueError('pad function requires device-specific source')
    for r in obj['expected']:
        name(r['source'])
    for side,got in read.items():
        for pin in sorted(ref.keys()|got.keys()):
            if got.get(pin)!=ref.get(pin):problems.append(dict(code='endpoint',view=side,pin=pin,expected=ref.get(pin),observed=got.get(pin)))
    for label in obj.get('legends',[]):
        pin=name(label['pin'])
        if pin not in ref or name(label['declared_net'])!=ref[pin]:problems.append(dict(code='legend',pin=pin))
    checked=sha(obj['checked_sha256'])
    current=sha(obj['board_sha256'])
    if current!=checked:problems.append(dict(code='stale_board_review'))
    witnessed=[]
    for w in obj.get('witnesses',[]):
        if sha(w['board_sha256'])!=current:raise ValueError('stale fill witness')
        pin=name(w['pin'])
        if pin not in read['board'] or read['board'][pin]==name(w['fill_net']):raise ValueError('expected a known foreign pad')
        from shapely.geometry import shape
        def geom(key):
            g=shape(w[key])
            if (g.is_empty or not g.is_valid or g.geom_type not in ('Polygon','MultiPolygon') or g.has_z
                or not math.isfinite(g.area) or g.area<=0):raise ValueError('bad planar geometry')
            return g
        outline,pour,pad=map(geom,('outline','fill','pad'))
        if not outline.buffer(1e-5).covers(pour):raise ValueError('fill is not clipped to declared region')
        gap=pad.distance(pour)
        minimum=positive(w['min_mm'])
        outcome='contact' if pad.intersects(pour) else ('clearance' if gap+1e-8<minimum else 'clear')
        item=dict(pin=pin,layer=name(w['layer']),fill_net=w['fill_net'],outline_intersects=outline.intersects(pad),
                  actual_gap_mm=round(gap,6),minimum_mm=minimum,result=outcome)
        witnessed.append(item)
        if outcome!='clear':problems.append(dict(code=outcome,**item))
    return dict(endpoints=len(ref),pin_sets=['schematic','board'],legends=len(obj.get('legends',[])),witnesses=witnessed,
                issues=problems,scope='supplied mappings and same-layer local polygons only')
def load(path):
    def unique(pairs):
        out={}
        for k,v in pairs:
            if k in out:raise ValueError('duplicate field')
            out[k]=v
        return out
    return json.loads(path.read_text(encoding='utf-8'),object_pairs_hook=unique)
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('normalized',type=Path)
    p.add_argument('--board',type=Path,required=True,help='exact board file or same-revision export')
    args=p.parse_args()
    try:
        obj=load(args.normalized)
        if hashlib.sha256(args.board.read_bytes()).hexdigest()!=sha(obj['board_sha256']):
            raise ValueError('board hash differs from input')
        out=check(obj)
        print(json.dumps(out,ensure_ascii=False,indent=2,allow_nan=False))
        return int(bool(out['issues']))
    except (KeyError,ValueError,TypeError,OSError,ImportError,IndexError,AttributeError) as e:
        print('incomplete:',e,file=sys.stderr);return 2
if __name__=='__main__':sys.exit(main())
