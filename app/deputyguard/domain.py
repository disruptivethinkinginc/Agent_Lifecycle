"""Typed domain model for the evidence spine.

Three groups live here:

* vocabularies (resource kinds, predicates, assertion classes, capabilities);
* the strict input contract for tenant configuration and source observations,
  where every field is allowlisted and unknown fields are rejected;
* helpers for opaque identifiers, UTC timestamps and untrusted text.

Nothing in this module reads a clock, a database or a network.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from datetime import datetime, timezone
from enum import StrEnum
from typing import Annotated, Any, Literal, Union

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, model_validator

# --- vocabularies -------------------------------------------------------------


class ResourceKind(StrEnum):
    AGENT_RUNTIME = "agent_runtime"
    ENDPOINT = "endpoint"
    FILE_ARTIFACT = "file_artifact"
    QUEUE = "queue"
    SCHEDULER = "scheduler"
    SERVICE_PRINCIPAL = "service_principal"
    GRANT = "grant"
    SECRET_REFERENCE = "secret_reference"
    TOOL = "tool"
    STORE = "store"
    COPY = "copy"
    DOWNSTREAM_AGENT = "downstream_agent"
    EXTERNAL_PARTY = "external_party"
    UNKNOWN = "unknown"


class Predicate(StrEnum):
    """Edge types. Direction follows the flow of capability: from the actor to what it can reach."""

    TRIGGERS = "TRIGGERS"                # scheduler or queue -> runtime it is configured to start
    INVOKES = "INVOKES"                  # caller -> runtime or tool it calls
    RUNS_AS = "RUNS_AS"                  # runtime -> identity it executes under
    CAN_ASSUME = "CAN_ASSUME"            # identity -> identity it can become
    USES_CREDENTIAL = "USES_CREDENTIAL"  # runtime -> secret reference (never the secret)
    AUTHENTICATES_TO = "AUTHENTICATES_TO"
    READS = "READS"
    WRITES = "WRITES"
    DELETES = "DELETES"
    QUERIES = "QUERIES"
    DELEGATES_TO = "DELEGATES_TO"        # runtime -> tool or child agent
    SENDS_TO = "SENDS_TO"                # tool -> external recipient
    DERIVED_FROM = "DERIVED_FROM"        # derived copy -> source
    REPLICATED_TO = "REPLICATED_TO"
    RESTORABLE_FROM = "RESTORABLE_FROM"
    MANAGED_BY = "MANAGED_BY"


class AssertionClass(StrEnum):
    """Why an edge is believed. Classes are listed side by side and never promoted into one another."""

    DECLARED = "declared"      # owner or manifest statement of intent
    AUTHORIZED = "authorized"  # configuration confirmed by the system that grants it
    OBSERVED = "observed"      # an attributed successful execution
    INFERRED = "inferred"      # a proposed link; cannot establish anything alone


class Capability(StrEnum):
    """What a source scope is allowed to assert. Set by the tenant administrator, never by a payload."""

    INVENTORY = "inventory"      # list objects; complete snapshots may bound absence
    RELATIONS = "relations"      # confirm configuration it is the authority for
    ACTIVITY = "activity"        # report execution and access events
    ATTRIBUTION = "attribution"  # its run-specific bridge to an initiating runtime is trusted
    REGISTRY = "registry"        # declare agents, deployment mappings, approvals and owner statements
    ROSTER = "roster"            # list people and whether they are still with the organization
    RECORDS = "records"          # list references to business decisions it is the system of record for


class Presence(StrEnum):
    OBSERVED = "observed"
    NOT_OBSERVED = "not_observed"  # absent from complete snapshots of the same scope. Never "deleted".
    UNKNOWN = "unknown"


class ScopeStatus(StrEnum):
    FRESH = "fresh"
    STALE = "stale"
    DEGRADED = "degraded"
    NEVER_COLLECTED = "never_collected"


PERMISSIONS = ("inventory.read", "inventory.import", "evidence.read", "evidence.source", "compliance.read",
               "matters.read", "incidents.read")
ESTABLISHING = (AssertionClass.DECLARED, AssertionClass.AUTHORIZED, AssertionClass.OBSERVED)

ACTION_PREDICATE = {
    "read": Predicate.READS,
    "write": Predicate.WRITES,
    "delete": Predicate.DELETES,
    "send": Predicate.SENDS_TO,
    "invoke": Predicate.INVOKES,
    "query": Predicate.QUERIES,
    "authenticate": Predicate.AUTHENTICATES_TO,
}

# --- text, time and identifiers ---------------------------------------------------

_SPACE_CONTROLS = "\t\n\r\x0b\x0c\x1c\x1d\x1e\x1f\x85\u2028\u2029"
_DROP_CATEGORIES = {"Cc", "Cf", "Cs", "Co", "Cn"}


def clean_text(value: str, limit: int = 200) -> str:
    """Make an imported string safe to carry as data: printable, single-spaced and bounded."""
    value = unicodedata.normalize("NFC", value)
    kept = []
    for ch in value:
        if ch in _SPACE_CONTROLS:
            kept.append(" ")
        elif unicodedata.category(ch) not in _DROP_CATEGORIES:
            kept.append(ch)
    return " ".join("".join(kept).split())[:limit].rstrip()


def parse_timestamp(value: str) -> datetime:
    """Parse an ISO 8601 timestamp that carries a timezone, and return it in UTC."""
    if not isinstance(value, str) or not 10 <= len(value) <= 40:
        raise ValueError("timestamp must be an ISO 8601 string")
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("timestamp must carry a timezone")
    return parsed.astimezone(timezone.utc)


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    value = value.astimezone(timezone.utc)
    return value.isoformat(timespec="microseconds" if value.microsecond else "seconds").replace("+00:00", "Z")


def canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


ID_PATTERN = re.compile(
    r"^(agt|dep|res|edg|ev|scp|rev|prd|per|fnd|imp|grp|req|qtn|rdg|ret|exm|dcn|mtr|hld|exc|smp|erq|ntc|inc|clk|apd|rpt|dst)_[0-9a-f]{20}$")


def make_id(prefix: str, *parts: str) -> str:
    """Opaque, deterministic, tenant-scoped identifier. Replaying the same evidence yields the same IDs."""
    return f"{prefix}_{sha256(chr(31).join(parts))[:20]}"


def _checked_timestamp(value: str) -> str:
    parse_timestamp(value)
    return value  # keep the source's own precision and offset; the UTC form is stored beside it


def _short(value: str) -> str:
    return clean_text(value, 200)


def _long(value: str) -> str:
    return clean_text(value, 500)


Token = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")]
SafeId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}$")]
TypeName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_.]{0,63}$")]
Code = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
Digest = Annotated[str, StringConstraints(pattern=r"^sha256:[0-9a-f]{64}$")]
DateStr = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]
Timestamp = Annotated[str, AfterValidator(_checked_timestamp)]
Text = Annotated[str, StringConstraints(max_length=4096), AfterValidator(_short)]
LongText = Annotated[str, StringConstraints(max_length=4096), AfterValidator(_long)]


class Strict(BaseModel):
    """Allowlist by construction: an unknown field is a validation error, not something to drop quietly."""

    model_config = ConfigDict(extra="forbid", frozen=True)


# --- native references ---------------------------------------------------------------


class NativeRef(Strict):
    """A source's pointer to one of its objects. A display name is never part of it."""

    type: TypeName
    id: SafeId
    generation: Token = "1"
    instance: Token | None = None      # defaults to the reporting scope's instance
    environment: Token | None = None   # defaults to the reporting scope's environment


class NativeKey(Strict):
    """Fully resolved native identity. Unique per tenant together with the generation marker."""

    instance: str
    environment: str
    type: str
    id: str
    generation: str

    def parts(self) -> tuple[str, str, str, str, str]:
        return (self.instance, self.environment, self.type, self.id, self.generation)


class OwnerRef(Strict):
    """Whatever the platform records as owner. It is not a business owner and not an approver."""

    type: Literal["team", "system_user", "role", "person", "unknown"]
    id: SafeId


class Bridge(Strict):
    """A run-specific identifier that ties an activity to the runtime that initiated it."""

    type: Literal["trace_id", "run_id", "signed_manifest"]
    runtime: NativeRef


# --- source observations ----------------------------------------------------------------

Right = Literal["read", "write", "delete", "send", "execute", "admin"]
Classification = Literal["public", "internal", "confidential", "restricted", "unknown"]


class _Observation(Strict):
    spec: Literal["deputyguard.observation/1"]
    event_id: SafeId
    event_version: int = Field(default=1, ge=1, le=1_000_000)
    occurred_at: Timestamp
    observed_at: Timestamp | None = None


class ObjectSeen(_Observation):
    """An inventory lists an object. Says it exists there, and nothing about use."""

    kind: Literal["object_seen"]
    subject: NativeRef
    resource_kind: ResourceKind
    display_name: Text | None = None
    state: Token | None = None
    owner_ref: OwnerRef | None = None
    classification: Classification | None = None
    custodian: Text | None = None
    partition: Token | None = None


class RelationAsserted(_Observation):
    """A source states that one object is configured to reach another."""

    kind: Literal["relation_asserted"]
    subject: NativeRef
    object: NativeRef
    predicate: Predicate
    attribution: Literal["declared", "authorized", "inferred"]
    grant_ref: SafeId | None = None
    rights: tuple[Right, ...] = ()
    conditions: dict[Code, Text] = Field(default_factory=dict, max_length=8)
    valid_from: Timestamp | None = None
    valid_to: Timestamp | None = None

    @model_validator(mode="after")
    def _sorted_rights(self) -> "RelationAsserted":
        object.__setattr__(self, "rights", tuple(sorted(set(self.rights))))
        return self


class ActivityObserved(_Observation):
    """Something was attempted. Only a success is access; a denial is an attempt."""

    kind: Literal["activity_observed"]
    subject: NativeRef
    object: NativeRef
    action: Literal["read", "write", "delete", "send", "invoke", "query", "authenticate"]
    result: Literal["success", "denied", "error", "unknown"]
    bridge: Bridge | None = None


class AgentDeclared(_Observation):
    """Enrollment record for the logical business asset. It survives any platform record."""

    kind: Literal["agent_declared"]
    agent_key: Token
    display_name: Text
    purpose: LongText | None = None
    asset_type: Literal["tool", "automation", "agent"] = "agent"
    approval: Literal["approved", "restricted", "prohibited", "unreviewed"] = "unreviewed"
    risk_class: Literal["low", "medium", "high", "unclassified"] = "unclassified"
    business_owner: Text | None = None
    technical_owner: Text | None = None
    deputy: Text | None = None
    # Stable roster references. A name alone can suggest a person but cannot identify one.
    business_owner_ref: SafeId | None = None
    technical_owner_ref: SafeId | None = None
    deputy_ref: SafeId | None = None
    review_due: DateStr | None = None
    # "removed": the register entry was withdrawn. That is a record, not evidence that anything stopped.
    lifecycle: Literal["proposed", "active", "retiring", "retired", "removed"] = "active"


class DeploymentMapped(_Observation):
    """An explicit mapping from one runtime object to one agent. The only thing that can join them."""

    kind: Literal["deployment_mapped"]
    subject: NativeRef
    agent_key: Token
    revision_label: Token | None = None
    config_fingerprint: Digest | None = None
    bridge_type: Literal["explicit_mapping", "signed_manifest"] = "explicit_mapping"
    manifest_digest: Digest | None = None


class SoftwareReported(_Observation):
    """Aggregate grain: a product and how many devices report it. It names no device and no user."""

    kind: Literal["software_reported"]
    product_name: Text
    publisher: Text | None = None
    version: Text | None = None
    device_count: int = Field(ge=0, le=10_000_000)


class InstallationSeen(_Observation):
    """Device grain: one product on one device. Installed is not launched, and launched is not used."""

    kind: Literal["installation_seen"]
    subject: NativeRef                 # the device, by its pseudonymous management reference
    product_name: Text
    publisher: Text | None = None
    version: Text | None = None
    team: Text | None = None


class PersonListed(_Observation):
    """One row of a dated owner roster."""

    kind: Literal["person_listed"]
    person_id: SafeId
    display_name: Text
    status: Literal["active", "departed", "on_leave"]
    team: Text | None = None
    end_date: DateStr | None = None
    worker_type: Literal["employee", "contractor"] | None = None


class ProductReviewed(_Observation):
    """A recorded decision about a catalog product. Absence of one means unreviewed, not prohibited."""

    kind: Literal["product_reviewed"]
    product_key: Token
    status: Literal["approved", "restricted", "prohibited"]
    teams: tuple[Text, ...] = Field(default=(), max_length=32)   # empty means the whole organization
    decided_by: Text | None = None


class UsageSignal(_Observation):
    """A producer-declared signal about a workload. The label set matches the lab's triage tool."""

    kind: Literal["usage_signal"]
    subject: NativeRef
    signal: Literal["sdk", "mcp_config", "ci_callsite", "attributed_inference", "tool_loop"]


class DecisionRecorded(_Observation):
    """A business system's reference to one decision. References only: never the reason's words, a score or a name.

    It says which deployment issued the decision and where each supporting record is kept. A reference that is
    absent is a gap in the record; nothing here fills one in.
    """
    kind: Literal["decision_recorded"]
    decision_ref: SafeId
    subject: NativeRef                       # the deployment that issued it
    outcome: Literal["approved", "declined", "referred", "priced", "other"]
    business_activity: Code | None = None
    model_revision: Token | None = None
    score_source: Token | None = None        # an outside score, by the provider's reference
    score_revision: Token | None = None
    human_review_ref: SafeId | None = None
    reason_ref: SafeId | None = None         # where the actual reason is recorded
    notice_ref: SafeId | None = None
    notice_required: bool = False
    complaint_ref: SafeId | None = None


Observation = Annotated[
    Union[ObjectSeen, RelationAsserted, ActivityObserved, AgentDeclared, DeploymentMapped,
          SoftwareReported, InstallationSeen, PersonListed, ProductReviewed, UsageSignal, DecisionRecorded],
    Field(discriminator="kind"),
]
OBSERVATION: TypeAdapter[Observation] = TypeAdapter(Observation)


class RunManifest(Strict):
    """What a collector says about one run. Completeness is recomputed on import, not taken on trust."""

    spec: Literal["deputyguard.run/1"]
    run_id: SafeId
    scope: Token
    collector_version: Token
    started_at: Timestamp
    ended_at: Timestamp
    watermark: Timestamp | None = None
    observed_partitions: tuple[Token, ...] = ()
    pages: int = Field(ge=0, le=1_000_000)
    rows: int = Field(ge=0, le=1_000_000)
    complete: bool
    reason_codes: tuple[Code, ...] = Field(default=(), max_length=16)


# --- tenant configuration ---------------------------------------------------------------


class SourceScopeConfig(Strict):
    key: Token
    label: Text | None = None
    connector: TypeName
    instance: Token
    environment: Token                   # "global" for tenant-wide sources such as a directory
    region: Token | None = None
    capabilities: tuple[Capability, ...]
    mode: Literal["snapshot", "incremental"] = "snapshot"
    freshness_seconds: int = Field(gt=0)
    expected_partitions: tuple[Token, ...] = ()
    sentinels: tuple[NativeRef, ...] = ()
    owner: Text

    def has(self, capability: Capability) -> bool:
        return capability in self.capabilities


class PrincipalConfig(Strict):
    """Fixture stand-in for a verified authorization context. Not an authentication protocol."""

    key: Token
    label: Text | None = None
    token: Annotated[str, StringConstraints(min_length=16, max_length=200)]
    permissions: tuple[Literal["inventory.read", "inventory.import", "evidence.read", "evidence.source",
                               "compliance.read", "matters.read", "incidents.read", "brief.read"], ...]
    environments: tuple[Token | Literal["*"], ...] = ("*",)
    # An invented person for a sample sign-in, so that a sample record can show a name where a real one would
    # be. The role is the membership role the sample stands for; it arranges screens and grants nothing.
    person: Text | None = None
    role: Token | None = None
    # Which entry of the sample's staff list this invented person is, as the fixture says. Never worked out from a name.
    staff: Token | None = None


class FixturePerson(Strict):
    """Who stands behind an actor key that a sample's seeded records use. Invented, like the rest of a sample."""

    key: Token
    name: Text
    role: Token


class BoundaryConfig(Strict):
    """A boundary the tenant expects to be covered but has not connected."""

    key: Token
    label: Text
    owner: Text


class PolicyConfig(Strict):
    id: Token = "pilot-1"
    disappearance_confirmations: int = Field(default=2, ge=1, le=30)


EDITIONS = ("Free", "Essentials", "Professional", "Premium")


class TenantConfig(Strict):
    id: Token
    label: Text
    synthetic: bool = True
    # The sample this workspace is a practice copy of. Set when the copy is built, by the server and by nothing else.
    practice_of: Token | None = None
    # The plan is a fact about the workspace record. No request, header or tool argument can supply it.
    edition: Literal["Free", "Essentials", "Professional", "Premium"] = "Free"
    environments: tuple[Token, ...]
    scopes: tuple[SourceScopeConfig, ...]
    principals: tuple[PrincipalConfig, ...] = ()
    people: tuple[FixturePerson, ...] = ()
    boundaries: tuple[BoundaryConfig, ...] = ()
    policy: PolicyConfig = PolicyConfig()

    @model_validator(mode="after")
    def _consistent(self) -> "TenantConfig":
        if "global" in self.environments or "*" in self.environments:
            raise ValueError("'global' and '*' are reserved environment names")
        keys = [s.key for s in self.scopes]
        if len(keys) != len(set(keys)):
            raise ValueError("scope keys must be unique within a tenant")
        allowed = set(self.environments) | {"global"}
        for scope in self.scopes:
            if scope.environment not in allowed:
                raise ValueError("scope environment is not declared for this tenant")
        for principal in self.principals:
            if not set(principal.environments) <= set(self.environments) | {"*"}:
                raise ValueError("principal environment is not declared for this tenant")
        return self

    def scope(self, key: str) -> SourceScopeConfig | None:
        return next((s for s in self.scopes if s.key == key), None)

    def scope_id(self, key: str) -> str:
        return make_id("scp", self.id, key)


def normalize_name(value: str) -> str:
    """Comparison form of a product or person name. Used to group, never to join identities."""
    return " ".join(clean_text(value, 200).casefold().split())


def resolve(ref: NativeRef, scope: SourceScopeConfig) -> NativeKey:
    return NativeKey(
        instance=ref.instance or scope.instance,
        environment=ref.environment or scope.environment,
        type=ref.type, id=ref.id, generation=ref.generation,
    )


def node_id(tenant_id: str, key: NativeKey) -> str:
    return make_id("res", tenant_id, *key.parts())


def edge_id(tenant_id: str, from_id: str, predicate: str, to_id: str) -> str:
    return make_id("edg", tenant_id, from_id, predicate, to_id)


def evidence_id(tenant_id: str, scope_key: str, event_id: str, event_version: int) -> str:
    return make_id("ev", tenant_id, scope_key, event_id, str(event_version))
