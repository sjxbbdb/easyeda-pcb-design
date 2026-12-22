import sys
from pathlib import Path
import unittest
from shapely import box
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from face_paths import check, order_test


class FacePathTests(unittest.TestCase):
    def test_separate(self):
        pads=[box(x,0,x+.6,1) for x in (0,1,2,3)]
        self.assertEqual(order_test(box(0,0,3.6,1),pads,.015),["separated","separated"])

    def test_bypass_and_sensitivity(self):
        pads=[box(x,0,x+.6,1) for x in (0,1,2)]
        self.assertEqual(order_test(box(0,0,2.6,1.01),pads,0),["bypass"])
        self.assertEqual(order_test(box(0,0,2.6,1.01),pads,.015),["separated"])

    def test_unsupported_contacts(self):
        for pads in ([box(0,0,1,1),box(.9,0,2,1),box(3,0,4,1)],
                     [box(0,0,1,1),box(1.3,0,2,1),box(3,0,5,1)]):
            with self.assertRaises(ValueError):
                order_test(box(0,0,4,1),pads,.01)

    def test_three_terminal_lands(self):
        pads=[dict(padNumber=str(min(i+1,3)),primitiveId=str(i),net="V",layer=1,shape=["RECT",10,10,0],
                   rotation=0,x=x,y=0,width=10,height=10) for i,x in enumerate((0,20,40,60,80))]
        board=dict(capture=dict(identityVerified=True,documentType="pcb"),copperLayers=4,componentsAvailability="available",
                   components=[dict(designator="J",pads=pads)])
        job=dict(net="V",layer=1,pads=["J.1","J.2","J.3"],counts=[1,1,3])
        copper={1:[box(-.127,-.127,2.159,.127)]}
        flashes={1:[((x,0),box(x-.127,-.127,x+.127,.127)) for x in (0,.508,1.016,1.524,2.032)]}
        self.assertEqual(len(check(board,copper,[job],flashes)),3)
        job["counts"][-1]=1
        with self.assertRaises(ValueError):
            check(board,copper,[job],flashes)
        job["counts"][-1]=3
        flashes[1].append(flashes[1][0])
        with self.assertRaises(ValueError):
            check(board,copper,[job],flashes)
