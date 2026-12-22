from pathlib import Path
import sys
import unittest
import json
from copy import deepcopy

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from enet_lands import compare,unique


class NetlistLandTest(unittest.TestCase):
    def setUp(self):
        self.e=dict(version="2.0.0",projectId="G",components={"U":dict(props={"Designator":"U1"},
                         pinInfoMap={"1":dict(number="1",net="GND"),"2":dict(number="2",net="")})})
        self.pads=[dict(padNumber=k,primitiveId=i,net=n,layer=1)for k,i,n in
                   (("1","p","GND"),("1","r","GND"),("2","e",""))]
        self.pads.append(dict(padNumber="H",primitiveId="h",layer=12,metallization=False,hole=["ROUND",10],net=""))
        self.b=dict(capture=dict(projectUuid="G",documentUuid="B",documentType="pcb",identityVerified=True),
                    componentsAvailability="available",components=[dict(uniqueId="U",designator="U1",pads=self.pads)])
    def check(self):
        return compare(self.e,self.b,"G","B")
    def test_duplicate_physical_number(self):
        self.assertEqual([r["kind"] for r in self.check()],["assigned","assigned","blank","mechanical"])
        self.pads[1]["net"]="3V3"
        with self.assertRaises(ValueError):
            self.check()
    def test_reject_duplicate_id(self):
        self.pads[1]["primitiveId"]="p"
        with self.assertRaises(ValueError):
            self.check()
    def test_hole_is_not_blank_pad(self):
        for patch in (dict(layer=1),dict(net="GND"),dict(metallization=True),dict(hole=None)):
            d=deepcopy(self.b)
            d["components"][0]["pads"][-1].update(patch)
            with self.assertRaises(ValueError):
                compare(self.e,d,"G","B")
    def test_identity(self):
        for key,val in (("identityVerified",False),("documentUuid","X"),("projectUuid","X")):
            d=deepcopy(self.b)
            d["capture"][key]=val
            with self.assertRaises(ValueError):
                compare(self.e,d,"G","B")
    def test_missing_pin(self):
        self.pads.pop(2)
        with self.assertRaises(ValueError):
            self.check()
    def test_wrong_component(self):
        self.b["components"][0]["designator"]="J1"
        with self.assertRaises(ValueError):
            self.check()
    def test_duplicate_json_keys(self):
        with self.assertRaises(ValueError):
            json.loads('{"1":"V","1":"GND"}',object_pairs_hook=unique)
