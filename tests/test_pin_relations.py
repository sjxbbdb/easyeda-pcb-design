import sys
import tempfile
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
from pin_relations import check, audit, FIELDS

class PinRelations(unittest.TestCase):
    def setUp(self):
        self.rules = [
            ("U1","1","same","C1","1","TPS5450 pin functions"),
            ("U1","8","same","C1","2","TPS5450 pin functions"),
            ("U1","6","same","U1","9","TPS5450 PowerPAD"),
            ("U1","1","different","U1","8","Bootstrap"),
            ("U1","8","different","U1","6","Switch node"),
        ]
        self.data = {(r,p):("net",n,None) for r,p,n in
            [("U1","1","B"),("C1","1","B"),("U1","8","SW"),("C1","2","SW"),
             ("U1","6","GND"),("U1","9","GND")]}

    def test_alias(self):
        self.assertEqual(check(self.rules,self.data),dict(checked=5,issues=[]))

    def test_wrong_return(self):
        self.data["C1","2"]=self.data["U1","6"]
        self.assertEqual(check(self.rules,self.data)["issues"][0]["b"],("C1","2"))

    def test_collapsed(self):
        for key in [("U1","8"),("C1","2")]:
            self.data[key]=self.data["U1","1"]
        self.assertEqual(check(self.rules,self.data)["issues"][0]["expected"],"different")

    def test_unresolved(self):
        for state in ("open","unknown","nc",None):
            if state:
                self.data["U1","9"]=(state,"",None)
            else:
                del self.data["U1","9"]
            self.assertEqual(check(self.rules,self.data)["issues"][0]["reason"],"unresolved")

    def test_invalid(self):
        for extra in [("C1","1","different","U1","1","x"),
                      ("U1","9","same","U1","9","x"),("A","1","same","B","1",""),
                      ("A","1","apart","B","1","x"),("A","1")]:
            with self.assertRaises(ValueError):
                check(self.rules+[extra],self.data)
        for rules, data in [([],self.data),(self.rules,{})]:
            with self.assertRaises(ValueError):
                check(rules,data)

    def test_tsv(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = Path(tmp)/"r.tsv"
            d = Path(tmp)/"d.tsv"
            r.write_text("".join("\t".join(f)+"\n" for f in [FIELDS]+self.rules))
            d.write_text("ref\tpin\tstate\tnet\n"+"".join(
                f"{ref}\t{pin}\t{s}\t{n}\n" for (ref,pin),(s,n,_) in self.data.items()))
            self.assertFalse(audit(r,d)["issues"])
            d.write_text(d.read_text()+"U1\t8\tnet\tSW\n")
            with self.assertRaises(ValueError):
                audit(r,d)
