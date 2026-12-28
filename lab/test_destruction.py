import unittest
from destruction import TIERS, TARGETS, STAGES, decide, fixture

class TestDestruction(unittest.TestCase):
    def test_edition_and_evidence(self):
        for tier in TIERS:
            for stage in STAGES:
                result=decide(tier,fixture(stage))
                self.assertEqual(bool(result["certificate"]),tier=="Premium" and stage=="clear")
    def test_lower_tier_warning(self):
        for tier in TIERS[:-1]:
            self.assertIn("recoverable",str(decide(tier,fixture("backup"))["warnings"]))
    def test_reopen(self):
        for tier in TIERS:
            self.assertEqual(decide(tier,fixture("restored"))["status"],"SUPERSEDED_REOPENED")
    def test_bad_evidence(self):
        for target in TARGETS:
            for key,value in (("authority","self"),("ref",""),("fresh",False)):
                case=fixture("clear")
                case["receipts"][target][key]=value
                self.assertIsNone(decide("Premium",case)["certificate"])
    def test_separation(self):
        case=fixture("clear")
        case["reviewer"]=case["requester"]
        self.assertIsNone(decide("Premium",case)["certificate"])
