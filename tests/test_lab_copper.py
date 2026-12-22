import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from importlib.util import find_spec
box = None
if find_spec('shapely'):
    from shapely import box
    import lab_copper as lc


@unittest.skipIf(box is None, "Shapely 2 required")
class Copper(unittest.TestCase):
    def setUp(self):
        self.pins = {"J.1": ("A",12,1,1,.5), "J.2": ("B",12,3,1,.5), "U.1": ("A",1,1,3,None)}
        self.films = {1: box(0,0,1.8,4) | box(2,0,4,2), 2: box(0,0,1.8,2) | box(2,0,4,2)}
        self.holes = [[1,1,.5,.5,0,0],[3,1,.5,.5,0,0]]

    def check(self):
        return lc.analyze(self.pins, self.films, self.holes)

    def test_nc_needs_independent_matching_readbacks(self):
        pad = dict(padNumber="4", layer=1, net="", x=10, y=5)
        board = dict(capture=dict(projectUuid="p"), copper=dict(vias=[]),
                     components=[dict(designator="U1", availability=dict(pads="available"), pads=[pad])])
        pin = dict(pinNumber="4", noConnected=True, net="")
        part = dict(componentType="part", designator="U1", pinsAvailable=True, pins=[pin])
        ctx = dict(projectUuid="p", documentType="schematic", documentUuid="s")
        sch = dict(ok=True, context=ctx, result=dict(pinNetsAvailable=True, components=[part]))
        intent = {("U1","4"): ("nc", "", None)}
        def read():
            return lc.endpoints(board, intent=intent, schematic=sch)
        self.assertEqual(read()["U1.4"][0], "@isolated-nc/U1.4")
        with self.assertRaises(ValueError):
            lc.endpoints(board)
        with self.assertRaises(ValueError):
            lc.endpoints(board, intent=intent)
        for obj, key, value in [(pin, "noConnected", False), (ctx, "projectUuid", "old"),
                                (pad, "net", "GND"), (part, "pinsAvailable", False),
                                (intent, ("U1","4"), ("net", "GND", None))]:
            with self.subTest(key=key):
                old, obj[key] = obj[key], value
                with self.assertRaises(ValueError):
                    read()
                obj[key] = old
        pin["netAmbiguous"] = True
        with self.assertRaises(ValueError):
            read()

    def test_nc_bridge_to_net_or_another_nc_is_a_short(self):
        self.pins["nc1"] = ("@isolated-nc/U1.4",1,3,3,None)
        self.pins["nc2"] = ("@isolated-nc/U2.4",1,5,3,None)
        self.films[1] |= box(2.8,2.8,3.2,3.2) | box(4.8,2.8,5.2,3.2)
        self.assertFalse(self.check()["shorts"])
        self.films[1] |= box(3,2.95,5,3.05)
        self.assertEqual(self.check()["shorts"], [["@isolated-nc/U1.4","@isolated-nc/U2.4"]])
        self.films[1] |= box(3,1.4,3.1,3)
        self.assertIn("B", self.check()["shorts"][0])

    def test_clear(self):
        a=self.check()
        self.assertFalse(a['opens'] or a['shorts'] or a['unidentified'])
        self.assertEqual([r['gap_mm'] for r in a['gaps']],[.2,.2])

    def test_back_short(self):
        self.films[2] |= box(1, .8, 3, 1.2)
        self.assertEqual(self.check()['shorts'],[['A','B']])

    def test_plated_bridge(self):
        self.films[1] -= box(0,1.7,2,2)
        self.assertEqual(self.check()['opens'],['A'])
        self.pins["v"]=("A",12,1,3,.4)
        self.films[2] |= box(.5,1,1.5,3.5)
        self.holes.append([1,3,.4,.4,0,0])
        self.assertFalse(self.check()['opens'])

    def test_drill_wrong_or_ambiguous(self):
        for x in (.997-1e-4, 1):
            self.holes = [[x,1,.5,.5,0,0],[1,1,.5,.5,0,0],[3,1,.5,.5,0,0]]
            with self.assertRaises(ValueError):self.check()

    def test_hole_consumes_pad(self):
        self.holes[0][2:4]=[1.8,1.8]
        self.pins['J.1']=('A',12,1,1,1.8)
        with self.assertRaises(ValueError):self.check()

    def test_island(self):
        self.films[2] |= box(6,6,7,7)
        self.assertEqual(len(self.check()['unidentified']),1)

    def test_export_mismatch(self):
        c=dict(projectUuid="project",documentUuid="document",documentType='pcb',identityVerified=True)
        a=dict(capture=c,semanticSha256="a"*64,copperLayers=2,componentsAvailability='available',
               copper=dict(availability=dict(vias="available")))
        r=dict(ok=True,result=dict(exportContext=copy.copy(c),artifactSha256='b'*64,fileSha256='b'*64,semanticSha256="a"*64))
        lc.identity(a,r,'b'*64)
        for key in ('fileSha256','artifactSha256','semanticSha256','projectUuid','documentUuid'):
            u=copy.deepcopy(r)
            (u['result'] if key.endswith('Sha256') else u['result']['exportContext'])[key]='c'*64
            with self.assertRaises(ValueError):lc.identity(a,u,'b'*64)


if __name__ == '__main__':unittest.main()
