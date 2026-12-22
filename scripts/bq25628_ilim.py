"""Review the external BQ25628 ILIM setting on an EasyEDA Pro enet.
TI SLUSEG4C section 8.3.3.4 and BQ25628/9 schematic checklist v1.0.
Only supports the two-terminal R and series RC topology. No register or load proof.
"""
import argparse
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import re

from enet_changes import index, require
from enet_lands import unique


def unit(value, units):
    m = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)\s*(\S+)", str(value).strip())
    require(m and m[2] in units and D(m[1]) > 0, "unexpected value or unit " + str(value))
    return D(m[1]) * D(units[m[2]])


def check(data, project, ic, resistor, inductor, branch=None):
    tab, _ = index(data, project)
    def component(ref, kind):
        uid, pins, props = tab[ref]
        require(ref.startswith(kind) and props["Convert to PCB"] == props["Add into BOM"] == "yes",
                "part type or population " + ref)
        if kind != "U":
            require(set(pins) == {"1", "2"} and len(set(pins.values())) == 2 and all(pins.values()),
                    "two different connected ends required " + ref)
        return pins, props
    pins, props = component(ic, "U")
    require(props["Manufacturer Part"] in ("BQ25628RYKR", "BQ25628RYKT"), "requires BQ25628, check exact suffix")
    pin_names = data["components"][tab[ic][0]]["pinInfoMap"]
    require(all(pin_names[n]["name"] == v for n, v in {"4":"ILIM", "15":"GND", "16":"SW"}.items()),
            "unexpected symbol pin function")
    ilim, ground, sw = (pins[n] for n in ("4", "15", "16"))
    require(ground == "GND" and ilim and sw and len({ilim, ground, sw}) == 3, "pin nets")
    ri, rp = component(resistor, "R")
    li, lp = component(inductor, "L")
    require(set(ri.values()) == {ilim, ground} and sw in li.values() and not {ilim,ground} & set(li.values()),
            "set resistor or inductor endpoints")
    ohm = {"Ω":1, "kΩ":1000}
    r = unit(rp["Value"], ohm)
    inductance = unit(lp["Value"], {"uH":1, "µH":1, "μH":1})
    require(inductance in (D("1"), D("2.2")), "check inductor manually")
    ma = D(2500000) / r
    require(100 <= ma <= 3200, "outside nominal ILIM programming range")
    required = ma < 400 or (ma > 2000 and inductance == D("2.2"))
    require(not required or branch, "TI requires the parallel series-RC branch at this setting")
    def members(net):
        return {ref for ref, (_, p, _) in tab.items() if net in p.values()}
    want = {ic, resistor}
    if branch:
        rb, cb = branch
        require(rb != resistor, "duplicate resistor")
        rbp, rbv = component(rb, "R")
        cbp, cbv = component(cb, "C")
        require(unit(rbv["Value"], ohm) == 1200 and
                unit(cbv["Value"], {"nF":1, "uF":1000, "µF":1000, "μF":1000}) == 330, "RC nominal")
        mid = set(rbp.values()) & set(cbp.values())
        require(len(mid) == 1 and not mid & {ilim, ground, sw} and
                (set(rbp.values()) ^ set(cbp.values())) == {ilim, ground}, "RC must form one series branch")
        require(members(next(iter(mid))) == {rb, cb}, "RC midpoint has other loads")
        want.add(rb if ilim in rbp.values() else cb)
    require(members(ilim) == want and list(pins.values()).count(ilim) == 1, "unreviewed ILIM connection")
    return dict(project=project, charger=ic, nominal_mA=round(float(ma), 4), inductor_uH=float(inductance),
                branch_required=required, series_rc=branch or [], scope="Nominal external setting only. Review tolerance, DC bias, EN_EXTILIM, IINDPM, VINDPM, layout and startup with source and load.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("enet", type=Path)
    for name in ("project", "ic", "resistor", "inductor"):
        p.add_argument("--" + name, required=True)
    p.add_argument("--branch", nargs=2, metavar=("RES", "CAP"))
    kw = vars(p.parse_args())
    try:
        raw = kw.pop("enet").read_bytes()
        result = check(json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique), **kw)
        print(json.dumps(dict(result, sha256=sha256(raw).hexdigest()), indent=2))
    except (ValueError, KeyError, TypeError, AttributeError, OSError, ArithmeticError) as exc:
        p.error(str(exc))
