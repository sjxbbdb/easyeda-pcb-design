import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import study


class Study(unittest.TestCase):
    def test_complete(self):
        d=study.read()
        self.assertEqual(set(study.STAGES),{k for c in d["cards"] for k in c["stages"]})

    def test_links(self):
        s=study.read()["sources"]
        txt="""https://github.com/Aklofas/kicad-happy.git
        https://github.com/aklofas/Kicad-Happy/issues/2?trace=1
        https://gitee.com/other/new https://github.com/topics/kicad
        https://github.com.invalid/a/b https://github.com/orgs/sample"""
        hits=study.discover(txt,s)
        self.assertEqual(set(hits),{"github.com/aklofas/kicad-happy","gitee.com/other/new"})
        self.assertIn("review",hits["github.com/aklofas/kicad-happy"])
        self.assertEqual(hits["gitee.com/other/new"],[])

    def test_moving_target_or_directory_duplicate(self):
        d=study.read()
        r=d["sources"]["review"]
        d["sources"]["other"]=r.copy()
        with self.assertRaises(ValueError):
            study.validate(d)
        del d["sources"]["other"]
        r["url"]="https://github.com/a/b/blob/main/SKILL.md"
        with self.assertRaises(ValueError):
            study.validate(d)

    def test_no_promotion_on_posts(self):
        for diff in [dict(sources=["mipi","review"]),dict(counterexample="  "),
                     dict(test="test_film_delta.py::test_does_not_exist"),dict(stages=["unknown"])]:
            d=study.read()
            d["cards"][0].update(diff)
            with self.assertRaises(ValueError):
                study.validate(d)

    def test_duplicate_key(self):
        with self.assertRaises(ValueError):
            study.unique([("one",1),("one",2)])
