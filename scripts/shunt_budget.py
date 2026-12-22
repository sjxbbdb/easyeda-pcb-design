"""DC screening for a fixed-voltage shunt, series feed resistor and bounded parallel load."""
import math
import argparse
import json


def budget(vin_min_v,vin_max_v,vk_min_v,vk_max_v,r_min_ohm,r_max_ohm,
           load_min_ma,load_max_ma,ik_required_ma,ik_limit_ma):
    v=list(locals().values())
    if any(type(x) not in (float,int) or not math.isfinite(x) for x in v):
        raise ValueError("finite numbers only")
    if not (0<=vin_min_v<=vin_max_v and 0<vk_min_v<=vk_max_v and 0<r_min_ohm<=r_max_ohm
            and 0<=load_min_ma<=load_max_ma and 0<ik_required_ma<=ik_limit_ma):
        raise ValueError("invalid ranges or units")
    lo=1000*(vin_min_v-vk_max_v)/r_max_ohm-load_max_ma
    hi=1000*(vin_max_v-vk_min_v)/r_min_ohm-load_min_ma
    if not all(map(math.isfinite,(lo,hi))):
        raise ValueError("invalid result")
    return dict(available_min_ma=lo,available_max_ma=hi,
                lower_margin_ma=lo-ik_required_ma,upper_margin_ma=ik_limit_ma-hi,
                current_window_ok=lo>=ik_required_ma and hi<=ik_limit_ma,
                scope="Current bounds only at assumed voltage corners. A deficit is not an actual reverse current. Check stability, start-up, temperature, device and resistor power separately.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for k in budget.__code__.co_varnames[:budget.__code__.co_argcount]:
        p.add_argument("--"+k.replace("_","-"),required=True,type=float)
    try:
        out=budget(**vars(p.parse_args()))
    except ValueError as e:
        p.error(str(e))
    print(json.dumps(out,indent=2))
    raise SystemExit(0 if out["current_window_ok"] else 1)
