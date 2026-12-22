"""Compare nominal EasyEDA board outline, mask and stencil films without treating unused tool definitions as artwork."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile, BadZipFile
from footprint_cam import aperture
from board_data import need

REQUIRED = {"gko", "gts", "gbs"}
TYPES = REQUIRED | {"gtp","gbp"}


def read_films(archive):
    result = {}
    with ZipFile(archive) as z:
        need(sum(i.file_size for i in z.infolist()) <= 128 * 1024**2, "large archive")
        for info in z.infolist():
            layer = Path(info.filename).suffix[1:].lower()
            if layer not in TYPES:
                continue
            need(layer not in result, "duplicate film " + layer)
            raw = z.read(info).decode("utf-8-sig").replace("\r\n", "\n")
            need(raw.count("M02*")==1 and raw.strip().endswith("M02*"),"bad plot termination")
            result[layer] = raw
    need(REQUIRED <= result.keys(), "missing outline or positive mask film")
    return result


def compare(a, b):
    need(REQUIRED <= a.keys() and a.keys()==b.keys(), "inconsistent layer inventory")
    layers = {}
    for layer in sorted(a):
        old, new = aperture(a[layer]), aperture(b[layer])
        delta = old.symmetric_difference(new)
        # Outline strokes alone cannot certify routing contours. Check paths and polarity too.
        route_same = layer!="gko" or a[layer].split("G75*")[1].split()==b[layer].split("G75*")[1].split()
        layers[layer] = dict(equal=old.equals(new) and route_same,
                             delta_mm2=delta.area, bounds_mm=None if delta.is_empty else list(delta.bounds),
                             normalized_source_equal=a[layer]==b[layer],outline_path_match=route_same if layer=="gko" else None)
    return dict(unchanged=all(x["equal"] for x in layers.values()), layers=layers,
                scope="Known metric 4.5 positive nominal outlines, solder mask and paste geometry. No drill, copper, legend or factory approval.")


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before",type=Path)
    parser.add_argument("after",type=Path)
    args=parser.parse_args()
    try:
        paths=(args.before,args.after)
        def digests():
            return [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
        hashes=digests()
        summary=compare(*(read_films(p) for p in paths))
        need(hashes==digests(), "files changed")
        print(json.dumps(dict(inputs=hashes,**summary),indent=2,allow_nan=False))
        sys.exit(int(not summary["unchanged"]))
    except (ValueError,KeyError,TypeError,IndexError,BadZipFile,OSError) as err:
        print("Input refused: "+str(err),file=sys.stderr)
        sys.exit(2)
