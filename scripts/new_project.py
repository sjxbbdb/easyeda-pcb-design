"""Check the identity chain of one newly created EasyEDA board. Reads only JSON."""
import argparse
import json
from pathlib import Path
import sys


def require(condition, message):
    if not condition:
        raise ValueError(message)


def uid(value):
    require(isinstance(value, str) and value and value.strip() == value, "missing ID")
    return value


def visible(health, window):
    require(health["versionGate"]["verdict"] == "ok" and
            health["hostCompatibility"]["verdict"] == "ok", "check versions")
    live = [w for w in health["found"]["raw"]["windows"] if w["windowId"] == window]
    require(len(live) == 1 and live[0]["context"]["pageVisibility"] == "visible",
            "window absent, ambiguous or hidden")
    return live[0]["context"]


def verify(name, before, created, after, info, boards, docs):
    window = uid(created["windowId"])
    initial = visible(before, window)
    require(not any(initial.get(k) for k in ("projectUuid", "projectName", "documentUuid",
                                              "documentType", "tabId")), "not an empty home")
    result = created["result"]
    require(result["created"] is True and result["opened"] is True, "creation or open incomplete")
    project = uid(result["uuid"])
    require(all(w["context"].get("projectUuid") != project
                for w in before["found"]["raw"]["windows"]), "already open before creation")
    for receipt in (created, info, boards):
        require(receipt["ok"] is True and receipt["windowId"] == window and
                not receipt.get("partial") and not receipt["result"].get("partial"),
                "partial receipt, failure or changed window")
        require(receipt["context"]["projectUuid"] == project, "receipt belongs to another project")
    current = visible(after, window)
    require([w["windowId"] for w in after["found"]["raw"]["windows"]
             if w["context"].get("projectUuid") == project] == [window], "ambiguous project")
    require(current["projectUuid"] == info["result"]["uuid"] == project and
            current["projectName"] == result["friendlyName"] == info["result"]["friendlyName"] == name,
            "wrong project identity")
    pairs = boards["result"]["boards"]
    require(len(pairs) == 1 and boards["result"]["count"] == 1, "expected one board")
    pair = pairs[0]
    require(pair["parentProjectUuid"] == project, "wrong parent project")
    pcb, sch = uid(pair["pcbUuid"]), uid(pair["schematicUuid"])
    rows = docs["documents"]
    require(len(rows) == 2 and {row["type"] for row in rows} == {"pcb", "schematic"},
            "expected one PCB and one schematic page")
    board, page = sorted(rows, key=lambda row: row["type"])
    require(board["uuid"] == pcb and board["parent"] == project and page["parent"] == sch,
            "document binding mismatch")
    page_id = uid(page["uuid"])
    require(len({pcb, sch, page_id, project}) == 4, "reused ID")
    require(docs.get("activeUuid") in ("", None, pcb, page_id), "unexpected active document")
    require(current.get("documentUuid") in ("", None, pcb, page_id), "unexpected window document")
    return dict(project=project, window=window, schematic=sch, page=page_id, pcb=pcb,
                scope="offline identity comparison only")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("name", "before", "created", "after", "info", "boards", "docs"):
        parser.add_argument(field)
    a = vars(parser.parse_args())
    try:
        print(json.dumps(verify(a.pop("name"), **{
            k: json.loads(Path(p).read_text(encoding="utf-8-sig")) for k, p in a.items()
        }), ensure_ascii=False, indent=2))
    except (OSError, KeyError, ValueError, TypeError, AttributeError) as error:
        print("incomplete:", error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
