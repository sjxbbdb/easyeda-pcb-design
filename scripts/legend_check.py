"""Measure EasyEDA Pro silk ink against positive mask openings on one specified face.
Read only, known metric absolute 4.5 films. Board identity and assembly checks are separate.
"""
import argparse
import hashlib
from io import BytesIO
import json
import math
from pathlib import Path
import re
import sys
from zipfile import ZipFile, BadZipFile

from shapely.ops import nearest_points
from footprint_cam import aperture, parts
from itertools import combinations
from board_data import need


def empty_plot(raw):
    # Very narrow exception for a blank native plot. Damaged/missing layers still fail.
    lines=[s for s in raw.splitlines() if s and not s.startswith("G04 ")]
    return (len(lines)>=6 and lines[:2]==["%FSLAX45Y45*%","%MOMM*%"] and
            lines[-3:]==["G75*","G54D10*","M02*"] and
            all(re.fullmatch(r"%ADD"+str(i)+r"C,\d+(?:\.\d+)?\*%",s)
                and 0<float(s.split(",")[1][:-2])<100 for i,s in enumerate(lines[2:-3],10)))


def lettering(plot, expected, min_height, min_spacing):
    """Positive, horizontal, single-island-per-character plotted text. No OCR."""
    need(type(expected) is int and 0<expected<=1500 and
         all(math.isfinite(x) and x>0 for x in (min_height,min_spacing)), "invalid text limits")
    start, end="G04 Text Start*", "G04 Text End*"
    need(plot.count(start)==plot.count(end)==1 and "%LP" not in plot,"expected a single positive text group")
    head,rest=plot.split(start)
    body,tail=rest.split(end)
    need(not any(re.match(r"G0[123]X|G3[67]",s) for s in head.splitlines()),"drawing before text group")
    glyphs=aperture(head+body+"\nM02*\n")
    shapes=parts(glyphs)
    need(len(shapes)==expected,"check touching or multi-island characters")
    selections=re.findall(r"^G54D\d+\*$",body,flags=re.M)
    need(selections,"unknown text aperture")
    outline=aperture(head+selections[-1]+"\n"+tail)
    need(glyphs.union(outline).symmetric_difference(aperture(plot)).area < 1e-9,"cannot isolate text from artwork")
    height=min(p.bounds[3]-p.bounds[1] for p in shapes)
    gap=min((u.distance(v) for u,v in combinations(shapes,2)),default=None)
    outside=glyphs.distance(outline)
    return dict(islands=len(shapes),height_mm=height,inter_character_mm=gap,
                to_graphic_mm=outside,meets_limits=height>=min_height and outside>min_spacing and
                (gap is None or gap>min_spacing))


def screen(path, side, minimum, *, expect_blank=False, text_limits=None):
    need(side in ("Top","Bottom") and math.isfinite(minimum) and minimum>0, "invalid side or clearance")
    need(path.stat().st_size<=40*1024**2, "archive too large")
    raw=path.read_bytes()
    with ZipFile(BytesIO(raw)) as z:
        names=z.namelist()
        need(len(names)==len(set(names)) and sum(i.file_size for i in z.infolist())<=120*1024**2,
             "ambiguous or oversized archive")
        def layer(kind,ext):
            name=f"Gerber_{side}{kind}Layer.G{side[0]}{ext}"
            need(name in names and [n for n in names if n.upper().endswith(name[-4:].upper())]==[name],
                 "ambiguous or missing layer "+name)
            raw=z.read(name).decode("utf-8-sig").replace("\r\n","\n")
            need(raw.count("M02*")==1 and raw.strip().endswith("M02*"), "invalid terminator")
            return raw
        mask=aperture(layer("SolderMask","S"))
        plot=layer("Silkscreen","O")
    blank=empty_plot(plot)
    need(blank==expect_blank, "unexpected blank or populated legend")
    info=dict(sha256=hashlib.sha256(raw).hexdigest(),side=side,expected_min_mm=minimum,
              scope="Nominal film geometry only. Verify identity, polarity, lettering and fab tolerances separately.")
    if text_limits is not None:
        need(not blank, "text requested on blank plot")
        info["lettering"]=lettering(plot,*text_limits)
    if blank:
        return dict(info,status="expected blank",gap_mm=None,overlap_mm2=0)
    ink=aperture(plot)
    gap=ink.distance(mask)
    overlap=ink.intersection(mask)
    return dict(info,status="clear" if gap>=minimum and overlap.is_empty and info.get("lettering",{}).get("meets_limits",True) else "review",
                gap_mm=gap,overlap_mm2=overlap.area,
                overlap_bounds_mm=None if overlap.is_empty else list(overlap.bounds),
                nearest_xy_mm=[list(p.coords[0]) for p in nearest_points(ink,mask)])


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("archive",type=Path)
    ap.add_argument("--side",choices=["Top","Bottom"],required=True)
    ap.add_argument("--min-mm",type=float,required=True)
    ap.add_argument("--expect-blank",action="store_true")
    ap.add_argument("--text-limits",nargs=3,metavar=("COUNT","HEIGHT_MM","GAP_MM"),
                    help="Horizontal positive text, one ink island per non-space character, plus graphics")
    args=ap.parse_args()
    try:
        result=screen(args.archive,args.side,args.min_mm,expect_blank=args.expect_blank,
                      text_limits=(int(args.text_limits[0]),float(args.text_limits[1]),float(args.text_limits[2]))
                      if args.text_limits else None)
    except (BadZipFile,OSError,ValueError,KeyError,IndexError,TypeError) as exc:
        sys.exit("Input refused: "+str(exc))
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
    sys.exit(int(result["status"]=="review"))
