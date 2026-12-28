"""Offline edition and destruction fixtures. No live calls, writes or real certificates."""
from engine import evaluate, snapshot

TIERS = ("Free", "Essentials", "Professional", "Premium")
STAGES = ("retired", "backup", "hold", "missing", "shared", "unsigned", "clear", "restored")
TARGETS = {"definition": "registry", "memory": "storage", "backup": "archive",
           "local-copy": "endpoint", "credential-material": "vault"}

def fixture(stage):
    if stage not in STAGES:
        raise ValueError("Unknown synthetic stage")
    receipts = {k: {"authority": v, "result": "disposed", "fresh": True,
                    "ref": "demo/" + v + "/007"} for k, v in TARGETS.items()}
    if stage == "retired":
        receipts = {}
    if stage == "backup":
        receipts["backup"]["result"] = "recoverable; recheck in 19 days"
    if stage == "missing":
        del receipts["local-copy"]
    return dict(receipts=receipts, retirement=snapshot("retained" if stage=="hold" else "clear"),
                survivor_ok=stage!="shared", hold=stage=="hold", returned=stage=="restored",
                reviewer=None if stage=="unsigned" else "reviewer-B", requester="operator-A")

def decide(edition, case):
    # Edition is a local test parameter only. A real service must derive it from membership.
    if edition not in TIERS:
        raise ValueError("Unknown test edition")
    problems=[]
    if evaluate(case["retirement"])["decision"]!="VERIFIED_IN_SCOPE":
        problems.append("retirement incomplete or retained data")
    if case.get("hold") is not False:
        problems.append("hold or missing clearance")
    if case.get("survivor_ok") is not True:
        problems.append("shared fraud service not verified")
    if not case.get("reviewer") or case["reviewer"]==case.get("requester"):
        problems.append("independent sign-off missing")
    receipts=case["receipts"]
    for name, authority in TARGETS.items():
        r=receipts.get(name,{})
        if (r.get("authority")!=authority or not r.get("ref") or r.get("fresh") is not True
                or r.get("result")!="disposed"):
            problems.append(name+": "+(r.get("result","missing") if r.get("result")!="disposed"
                                       else "unverified receipt"))
    if set(receipts)-set(TARGETS):
        problems.append("unexpected target: re-scope")
    if case.get("returned") is not False:
        status="SUPERSEDED_REOPENED"
    elif edition!="Premium":
        status="PREMIUM_REQUIRED"
    elif problems:
        status="BLOCKED"
    else:
        status="SIMULATED_SCOPED_CERTIFICATE"
    return {"status":status, "warnings":problems, "synthetic":True,
            "certificate": {"label":"SAMPLE ONLY: Claims Assistant v7",
            "scope":list(TARGETS), "preserved":["fraud service","shared index"],
            "receipts":receipts, "reviewer":case["reviewer"]}
            if status=="SIMULATED_SCOPED_CERTIFICATE" else None}

if __name__=="__main__":
    import json, sys
    if len(sys.argv)==3:
        print(json.dumps(decide(sys.argv[1],fixture(sys.argv[2])),indent=2))
    else:
        for edition in TIERS:
            for stage in STAGES if edition=="Premium" else ("clear",):
                print(edition, stage, decide(edition,fixture(stage))["status"])
