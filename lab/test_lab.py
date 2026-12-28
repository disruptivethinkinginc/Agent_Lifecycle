import unittest
from engine import *

class TestDecision(unittest.TestCase):
    def test_stages(self):
        self.assertEqual([evaluate(snapshot(s))["decision"] for s in SCENARIOS],
            ["BLOCKED","BLOCKED","OBSERVING","CONTAINED_WITH_RETENTION",
             "VERIFIED_IN_SCOPE","BLOCKED","REOPENED"])
    def test_every_receipt_required(self):
        for i in range(len(ASSETS)):
            for key,val in [("authority","self"),("fresh",False),("receipt",None),("state","unknown")]:
                d=snapshot("clear")
                d["rows"][i][key]=val
                self.assertEqual(evaluate(d)["decision"],"BLOCKED")
    def test_duplicates_missing_unknown(self):
        for mode in range(3):
            d=snapshot("clear")
            if mode==0: d["rows"].pop()
            if mode==1: d["rows"].append(d["rows"][0])
            if mode==2: d["rows"].append({"ref":"new-job"})
            self.assertEqual(evaluate(d)["decision"],"BLOCKED")
    def test_hold(self):
        for key in ("basis","access_sealed","custodian","review_day"):
            d=snapshot("retained")
            del d["retention"][key]
            self.assertEqual(evaluate(d)["decision"],"BLOCKED")
    def test_shared(self):
        paths=exposure()["baseline_possible_paths"]
        self.assertNotIn("fraud",str(paths))
        self.assertTrue(any(p[-1]=="external-recipient" for p in paths))
        self.assertIn("preserve fraud",str(evaluate(snapshot("deleted"))["pending"]))
    def test_triage(self):
        self.assertEqual(classify(["sdk","mcp_config"]),"capability only")
        self.assertIn("unknown",classify(["attributed_inference"]))
        self.assertIn("candidate",classify(["attributed_inference","tool_loop"]))
    def test_bad_fixture(self):
        with self.assertRaises(ValueError): snapshot("live")
