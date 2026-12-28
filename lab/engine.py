"""Deterministic synthetic decision model. No customer connections or actions."""
import json
from copy import deepcopy

SCENARIOS = ("deleted", "partial", "waiting", "retained", "clear", "blind", "returned")
ASSETS = [
    # ref, authority, expected result, proposed next step, current result
    ("bot:claims-v7", "platform", "absent", "confirm runtime removed", "absent"),
    ("job:daily", "scheduler", "disabled", "pause schedule; drain retries", "enabled"),
    ("grant:claims", "directory", "removed", "remove only this delegation", "active"),
    ("keyref:dedicated", "vault", "revoked", "route revocation to custodian", "valid"),
    ("binding:shared-index", "index", "detached", "detach claims binding; preserve fraud service", "bound"),
    ("memory:claims", "storage", "purged", "request scoped purge or controlled retention", "present"),
    ("run:local-copy", "endpoint", "stopped", "request endpoint task retirement", "unknown"),
]
EDGES = [
    ("daily","wakes","claims"), ("local-copy","invokes","claims"),
    ("claims","assumes","role"), ("role","reads","claim-files"),
    ("role","writes","case-notes"), ("claims","writes","memory"),
    ("claims","queries","shared-index"), ("fraud","queries","shared-index"),
    ("claims","delegates","mailer"), ("mailer","sends","external-recipient"),
    ("mailer","calls","claims"),
]

def exposure():
    """Model design-time reachability, not evidence of actual use."""
    paths = {"claims": ["claims"]}
    queue = ["claims"]
    while queue:
        current = queue.pop(0)
        for src, verb, dst in EDGES:
            if current == src and dst not in paths:
                paths[dst] = paths[src] + [verb, dst]
                queue.append(dst)
    return {"baseline_possible_paths": list(paths.values())[1:],
            "other_consumer_not_reachable": "fraud", "observed_access": "not supplied",
            "inbound_triggers": [s for s,v,d in EDGES if d=="claims" and v in ("wakes","invokes")]}

def classify(signals):
    s = set(signals)
    if {"tool_loop","attributed_inference"} <= s:
        return "agent candidate: review authorization"
    if "attributed_inference" in s:
        return "AI use observed, autonomy unknown"
    if s & {"sdk","mcp_config"}:
        return "capability only"
    return "insufficient evidence"

def snapshot(stage):
    if stage not in SCENARIOS:
        raise ValueError("Unknown fixture")
    rows = []
    for i,(ref,source,target,action,initial) in enumerate(ASSETS):
        state = initial if stage=="deleted" or (stage=="partial" and i>=4) else target
        if stage=="retained" and ref=="memory:claims":
            state = "held"
        rows.append(dict(ref=ref, authority=source, state=state, fresh=True,
                         receipt=f"{source}/{stage}/{i}"))
    return dict(rows=rows, hours=2 if stage=="waiting" else 96,
                complete=stage!="blind", recurrence=stage=="returned",
                retention={"custodian":"Records Lead", "basis":"HOLD-7",
                           "access_sealed":True, "review_day":30} if stage=="retained" else None)

def evaluate(data):
    pending, retained, evidence = [], [], []
    for ref,src,target,action,_ in ASSETS:
        matches = [r for r in data["rows"] if r["ref"]==ref]
        row = matches[0] if len(matches)==1 else {}
        valid = row.get("authority")==src and row.get("fresh") is True and bool(row.get("receipt"))
        hold = data.get("retention") or {}
        if valid:
            evidence.append(deepcopy(row))
        if valid and row.get("state")==target:
            continue
        if (valid and ref=="memory:claims" and row.get("state")=="held"
                and hold.get("access_sealed") is True and hold.get("basis")
                and hold.get("custodian") and 0 < hold.get("review_day",0) <= 90):
            retained.append(dict(ref=ref, **hold))
            continue
        pending.append(dict(ref=ref, observed=row.get("state") if valid else "unverified",
                            next=action if valid else "refresh independent evidence"))
    unexpected = sorted({r["ref"] for r in data["rows"]} - {a[0] for a in ASSETS})
    if unexpected:
        pending.append(dict(unmapped=unexpected, next="rebuild scope; require new approval"))
    if data.get("complete") is not True:
        pending.append(dict(next="restore telemetry and restart observation"))
    if data.get("recurrence") is True:
        status = "REOPENED"
        pending.append(dict(next="investigate new attributed activity; preserve original decision"))
    elif pending or data.get("recurrence") is not False:
        status = "BLOCKED"
    elif data.get("hours",0)<72:
        status = "OBSERVING"
    elif retained:
        status = "CONTAINED_WITH_RETENTION"
    else:
        status = "VERIFIED_IN_SCOPE"
    return dict(agent="Claims Assistant v7", synthetic=True, decision=status,
                scope="7 declared obligations only; excludes unknown copies and backups",
                pending=pending, retained=retained, evidence=evidence,
                complete_telemetry=data.get("complete"), quiet_hours=0 if data.get("recurrence") else data.get("hours"),
                policy="demo-v1; 72h minimum after last control, synthetic time")

if __name__ == "__main__":
    import sys
    if len(sys.argv)>1:
        print(json.dumps(evaluate(snapshot(sys.argv[1])), indent=2))
    else:
        for stage in SCENARIOS:
            result=evaluate(snapshot(stage))
            print(f"{stage:10} {result['decision']:28} {len(result['pending'])} pending")
