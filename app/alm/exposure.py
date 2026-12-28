"""Bounded, typed reach from one runtime.

Reach is design-time possibility, not evidence of use. It follows only edges that carry
capability forward:

* identity edges (the runtime acts as something) and delegation edges (the runtime can cause
  something else to act) are followed;
* action edges (read, write, delete, query, send, sign in) end a path. A store or index is
  never a route to its other consumers, so a shared service is not downstream access;
* an edge known only from a denied or failed attempt is not followed at all, and neither is
  an edge whose removal two complete snapshots have confirmed.

The walk is breadth first, keeps the shortest path to each capability, never returns to the
start, and stops at a fixed depth and size, saying so when it does.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from .domain import AssertionClass, Predicate, Presence
from .projection import Edge, Projection

IDENTITY = frozenset({Predicate.RUNS_AS, Predicate.CAN_ASSUME, Predicate.USES_CREDENTIAL})
DELEGATION = frozenset({Predicate.DELEGATES_TO, Predicate.INVOKES})
ACTION = frozenset({Predicate.READS, Predicate.WRITES, Predicate.DELETES, Predicate.QUERIES, Predicate.SENDS_TO,
                    Predicate.AUTHENTICATES_TO})
TRANSIT = IDENTITY | DELEGATION
STARTS = frozenset({Predicate.TRIGGERS, Predicate.INVOKES})

ACTION_NAME = {
    Predicate.READS: "read", Predicate.WRITES: "write", Predicate.DELETES: "delete", Predicate.QUERIES: "query",
    Predicate.SENDS_TO: "send", Predicate.AUTHENTICATES_TO: "sign_in", Predicate.DELEGATES_TO: "delegate",
    Predicate.INVOKES: "invoke", Predicate.RUNS_AS: "act_as", Predicate.CAN_ASSUME: "assume",
    Predicate.USES_CREDENTIAL: "use_credential",
}

MAX_DEPTH, MAX_PATHS = 5, 400
_RANK = {"unknown": 0, "declared": 1, "confirmed": 2}


def configured(edge: Edge) -> bool:
    """Someone stated this edge as configuration or intent. An observation alone is history, not reach."""
    return any(a.basis is not AssertionClass.OBSERVED for a in edge.assertions)


def removed(edge: Edge) -> bool:
    return edge.presence is Presence.NOT_OBSERVED and edge.disappearance_confirmed


def certainty(edge: Edge) -> str:
    """How firmly the configuration is known: source-confirmed, owner-declared, or only proposed."""
    classes = {a.basis for a in edge.assertions}
    if AssertionClass.AUTHORIZED in classes:
        return "confirmed"
    return "declared" if AssertionClass.DECLARED in classes else "unknown"


@dataclass(frozen=True)
class Hop:
    edge: Edge
    node_id: str


@dataclass(frozen=True)
class Path:
    hops: tuple[Hop, ...]

    @property
    def terminal(self) -> Hop:
        return self.hops[-1]

    @property
    def via(self) -> list[str]:
        return [hop.node_id for hop in self.hops[:-1]]

    @property
    def certainty(self) -> str:
        return min((certainty(hop.edge) for hop in self.hops), key=_RANK.__getitem__)


@dataclass
class Reach:
    start: str
    paths: list[Path] = field(default_factory=list)
    start_edges: list[Edge] = field(default_factory=list)   # what can start it, from outside its own reach
    truncated: bool = False

    @property
    def started_by(self) -> list[str]:
        return sorted({edge.from_id for edge in self.start_edges})

    @property
    def nodes(self) -> list[str]:
        seen: dict[str, None] = {}
        for path in self.paths:
            for hop in path.hops:
                seen.setdefault(hop.node_id)
        return list(seen)


def reach(projection: Projection, start: str, *, max_depth: int = MAX_DEPTH, max_paths: int = MAX_PATHS) -> Reach:
    result = Reach(start)
    expanded, recorded = {start}, set()
    queue: deque[tuple[str, tuple[Hop, ...]]] = deque([(start, ())])
    while queue:
        node, hops = queue.popleft()
        for edge_id in projection.out_edges.get(node, []):
            edge = projection.edges[edge_id]
            follows = edge.predicate in TRANSIT
            if not (follows or edge.predicate in ACTION) or not configured(edge) or removed(edge):
                continue
            key = (edge.predicate, edge.to_id)
            if edge.to_id == start or key in recorded or (follows and edge.to_id in expanded):
                continue                      # a cycle, or already reached by a shorter path
            if len(hops) >= max_depth or len(result.paths) >= max_paths:
                result.truncated = True
                continue
            path = hops + (Hop(edge, edge.to_id),)
            recorded.add(key)
            result.paths.append(Path(path))
            if follows:
                expanded.add(edge.to_id)
                queue.append((edge.to_id, path))
    for edge_id in projection.in_edges.get(start, []):
        edge = projection.edges[edge_id]
        # Something the runtime itself reaches calling back into it is not an independent start.
        if (edge.predicate in STARTS and edge.status != "attempt_only" and not removed(edge)
                and edge.from_id not in expanded):
            result.start_edges.append(edge)
    return result
