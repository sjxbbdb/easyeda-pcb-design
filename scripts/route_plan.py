"""Convert one reviewed EasyEDA Pro route to an additive, offline playbook."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys

MM_PER_MIL = 0.0254
TOLERANCE_MIL = 0.0001
DIRECTIONS = ((1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_object(pairs):
    result = {}
    for name, value in pairs:
        require(name not in result, "JSON 含重复字段")
        result[name] = value
    return result


def invalid_constant(_):
    raise ValueError("JSON 含非有限值")


def read_json(raw):
    return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_object, parse_constant=invalid_constant)


def fields(value, required, label, optional=()):
    require(isinstance(value, dict), f"{label} 需为 JSON 对象")
    require(set(required) <= value.keys() <= set(required) | set(optional), f"{label} 字段缺失或未知")
    return value


def sequence(value, label):
    require(isinstance(value, list), f"{label} 需为 JSON 数组")
    return value


def finite(value, label):
    require(type(value) in (int, float) and math.isfinite(value), f"{label} 需为有限数值")
    return float(value)


def positive(value, label):
    value = finite(value, label)
    require(value > 0, f"{label} 需大于零")
    return value


def identifier(value, label):
    require(isinstance(value, str) and bool(value.strip()), f"{label} 缺失")
    return value


def point(value, label):
    require(isinstance(value, list) and len(value) == 2, f"{label} 需为 [x, y]")
    return tuple(finite(coord, label) for coord in value)


def recorded_point(record, label):
    return point([record.get("x"), record.get("y")], label)


def from_mm(value, origin, label):
    return tuple(finite(base + coord / MM_PER_MIL, label) for coord, base in zip(point(value, label), origin))


def coincident(a, b):
    return all(abs(u - v) <= TOLERANCE_MIL for u, v in zip(a, b))


def outer_layer(value):
    return type(value) is int and value in (1, 2)


def available(value, names):
    return isinstance(value, dict) and all(value.get(name) == "available" for name in names)


def board_objects(board):
    require(isinstance(board, dict), "需要 pcb dump --include-copper JSON")
    board = board.get("result", board)
    require(isinstance(board, dict), "无效 PCB 快照")
    require(board.get("units", "mil") == board.get("unit", "mil") == "mil", "快照单位须为 mil")
    capture = board.get("capture")
    require(
        isinstance(capture, dict) and capture.get("identityVerified") is True and capture.get("documentType") == "pcb",
        "快照缺少已核对的 PCB 采集身份",
    )
    identifier(board.get("capturedAt"), "快照采集时间")
    require(available(board.get("availability"), ("components", "copper", "layers", "rules")), "快照读取不完整")
    layer_count = board.get("copperLayers")
    require(type(layer_count) is int and layer_count >= 2, "缺少至少两层铜的实读叠层")
    rules = board.get("rules")
    require(isinstance(rules, dict) and rules.get("source") == "live", "缺少实读板级规则")
    minimum = positive(rules.get("trackWidthMinMil"), "板级最小线宽")
    parts = sequence(board.get("components"), "器件清单")
    pads = []
    for part in parts:
        require(isinstance(part, dict) and available(part.get("availability"), ("pads",)), "器件焊盘读取不完整")
        for pad in sequence(part.get("pads"), "焊盘清单"):
            require(isinstance(pad, dict), "无效焊盘记录")
            ref = part.get("designator")
            pin = pad.get("padNumber")
            if isinstance(ref, str) and ref and type(pin) in (str, int) and pin != "":
                pads.append((f"{ref}.{pin}", pad))
    copper = board.get("copper")
    require(isinstance(copper, dict) and available(copper.get("availability"), ("routing", "vias")), "线段或过孔读取不完整")
    lines = sequence(copper.get("lines"), "已有线段")
    vias = sequence(copper.get("vias"), "已有过孔")
    require(all(isinstance(item, dict) for item in lines + vias), "无效线段或过孔记录")
    return minimum, pads, lines, vias


def anchor(selector, net, layer, pads, lines, vias):
    require(isinstance(selector, dict) and set(selector) in ({"pad"}, {"viaId"}), "端点需指定 pad 或 viaId")
    if "pad" in selector:
        name = identifier(selector["pad"], "端点焊盘")
        matches = [pad for ref, pad in pads if ref == name]
        require(len(matches) == 1, "端点焊盘未找到或实体不唯一")
        pad = matches[0]
        identifier(pad.get("primitiveId"), "端点焊盘图元 ID")
        require(pad.get("net") == net, "端点焊盘错网")
        require(outer_layer(pad.get("layer")) and pad["layer"] == layer, "端点焊盘与走线层不一致")
        require(available(pad.get("availability"), ("shape", "specialPad", "hole")), "端点焊盘形状或孔读取不完整")
        shape = sequence(pad.get("shape"), "焊盘形状")
        require(len(shape) >= 3 and shape[0] in ("RECT", "OVAL", "ELLIPSE"), "不支持的端点焊盘形状")
        require(
            pad.get("metallization") is True and pad.get("specialPadPresent") is False
            and pad.get("specialPad") == [] and pad.get("hole", []) == [],
            "端点焊盘须为单外层普通表贴铜焊盘",
        )
        positive(shape[1], "焊盘形状宽度")
        positive(shape[2], "焊盘形状高度")
        return recorded_point(pad, "焊盘中心")

    via_id = identifier(selector["viaId"], "端点过孔图元 ID")
    matches = [via for via in vias if via.get("primitiveId") == via_id]
    require(len(matches) == 1, "端点过孔未找到或实体不唯一")
    via = matches[0]
    require(via.get("net") == net, "端点过孔错网")
    require(positive(via.get("holeDiameter"), "已有孔钻径") < positive(via.get("diameter"), "已有孔外径"), "已有过孔尺寸无效")
    center = recorded_point(via, "已有孔中心")
    for line in lines:
        if line.get("net") != net or not outer_layer(line.get("layer")) or line["layer"] != layer:
            continue
        start = point([line.get("startX"), line.get("startY")], "已有线段起点")
        end = point([line.get("endX"), line.get("endY")], "已有线段终点")
        if not coincident(start, end) and (coincident(center, start) or coincident(center, end)):
            positive(line.get("lineWidth"), "已有线段线宽")
            return center
    raise ValueError("已有过孔在声明层缺少位于孔中心的同网线段端点")


def direction(start, end):
    dx, dy = (finite(b - a, "线段长度") for a, b in zip(start, end))
    x, y = abs(dx), abs(dy)
    require(max(x, y) > TOLERANCE_MIL, "存在零长度或过短线段")
    tolerance = min(TOLERANCE_MIL, max(x, y) * 0.001)
    require(min(x, y) <= tolerance or abs(x - y) <= tolerance, "线段方向须为水平、竖直或 45°")
    step = tuple(0 if abs(delta) <= tolerance else (1 if delta > 0 else -1) for delta in (dx, dy))
    return DIRECTIONS.index(step)


def build_playbook(board_raw, request):
    required = ("schemaVersion", "dumpSha256", "units", "coordinateSystem", "originMil", "net",
                "widthMm", "from", "to", "legs", "vias")
    fields(request, required, "候选输入", optional=("minWidthMm",))
    require(type(request["schemaVersion"]) is int and request["schemaVersion"] == 1, "不支持的候选版本")
    require(request["units"] == "mm" and request["coordinateSystem"] == "lower-left-y-up", "候选坐标须为 mm、左下原点、y 向上")
    digest = hashlib.sha256(board_raw).hexdigest()
    require(request["dumpSha256"] == digest, "dumpSha256 与快照原始字节不符")
    minimum, pads, lines, existing_vias = board_objects(read_json(board_raw))
    net = identifier(request["net"], "目标网络")
    require(not re.search(r"\$\{|\{\{|[\x00-\x1f]", net), "目标网络含模板或控制字符")
    width = positive(request["widthMm"], "候选线宽")
    if "minWidthMm" in request:
        require(width >= positive(request["minWidthMm"], "附加最小线宽"), "候选线宽低于附加最小值")
    width = finite(width / MM_PER_MIL, "候选线宽 mil")
    require(width >= minimum, "候选线宽低于实读板级最小值")
    origin = point(request["originMil"], "原点在 EasyEDA 中的 mil 坐标")
    legs = []
    for leg in sequence(request["legs"], "分层线段"):
        fields(leg, ("layer", "pointsMm"), "分层线段")
        layer = leg["layer"]
        require(outer_layer(layer), "仅支持实读叠层的 TOP 1 和 BOTTOM 2")
        points = [from_mm(item, origin, "走线点") for item in sequence(leg["pointsMm"], "走线点清单")]
        require(len(points) >= 2, "每个分层线段至少有两个点")
        legs.append((layer, points))
    require(legs, "候选无走线")
    first_layer, first_points = legs[0]
    last_layer, last_points = legs[-1]
    start = anchor(request["from"], net, first_layer, pads, lines, existing_vias)
    end = anchor(request["to"], net, last_layer, pads, lines, existing_vias)
    require(not coincident(start, end), "起终端点中心重合")
    require(coincident(start, first_points[0]) and coincident(end, last_points[-1]), "候选端点未接到声明对象中心")
    first_points[0], last_points[-1] = start, end

    transitions = sequence(request["vias"], "新增过孔")
    require(len(transitions) == len(legs) - 1, "相邻分层线段间必须各声明一个新增过孔")
    via_payloads = []
    for index, transition in enumerate(transitions):
        fields(transition, ("atMm", "diameterMm", "drillMm"), "新增过孔")
        center = from_mm(transition["atMm"], origin, "新增孔中心")
        layer, points = legs[index]
        next_layer, next_points = legs[index + 1]
        require(layer != next_layer, "同层连续线段应合并，无需过孔")
        require(coincident(center, points[-1]) and coincident(center, next_points[0]), "换层过孔未接通两侧线段")
        require(not any(coincident(center, recorded_point(item, "已有孔中心")) for item in existing_vias), "新增孔与已有孔中心重合")
        points[-1] = next_points[0] = center
        diameter = finite(positive(transition["diameterMm"], "过孔外径") / MM_PER_MIL, "过孔外径 mil")
        drill = finite(positive(transition["drillMm"], "过孔钻径") / MM_PER_MIL, "过孔钻径 mil")
        require(drill < diameter, "过孔钻径须小于外径")
        via_payloads.append(dict(net=net, x=center[0], y=center[1], diameter=diameter, holeDiameter=drill))

    steps = []
    visited = [start]
    line_number = 0
    for index, (layer, points) in enumerate(legs):
        previous_direction = None
        for a, b in zip(points, points[1:]):
            current_direction = direction(a, b)
            if previous_direction is not None:
                require((current_direction - previous_direction) % 8 in (0, 1, 7), "同层路径含直角、锐角或折返")
            require(not any(coincident(b, candidate) for candidate in visited), "路径回到已有候选顶点")
            visited.append(b)
            line_number += 1
            steps.append(dict(id=f"track-{line_number:03d}", action="pcb.line.create", payload=dict(
                net=net, layer=layer, startX=a[0], startY=a[1], endX=b[0], endY=b[1], lineWidth=width,
            )))
            previous_direction = current_direction
        if index < len(via_payloads):
            steps.append(dict(id=f"via-{index + 1:03d}", action="pcb.via.create", payload=via_payloads[index]))
    return dict(version=1, meta={"name": f"PCB route candidate | dump SHA-256 {digest}"}, steps=steps)


def main(argv=None):
    parser = argparse.ArgumentParser(description="离线校验单组 PCB 布线候选并生成 typed playbook")
    parser.add_argument("--board", required=True, type=Path, help="pcb dump --include-copper 快照")
    parser.add_argument("--from", required=True, dest="candidate", type=Path, help="候选 JSON")
    parser.add_argument("--out", required=True, type=Path, help="新建 playbook JSON")
    args = parser.parse_args(argv)
    try:
        plan = build_playbook(args.board.read_bytes(), read_json(args.candidate.read_bytes()))
        payload = json.dumps(plan, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        with args.out.open("x", encoding="utf-8") as target:
            target.write(payload)
    except (OSError, ValueError, OverflowError) as error:
        print(f"布线候选生成失败。{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
