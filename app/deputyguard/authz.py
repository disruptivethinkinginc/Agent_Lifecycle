"""Authorization context.

The tenant always comes from the verified caller, never from a request field. In this
prototype the "verification" is a fixture token or a fixture principal chosen when a local
MCP server is launched. That is a stand-in so the rest of the service can be exercised; it
is not an authentication protocol.
"""
from __future__ import annotations

from dataclasses import dataclass

from .errors import NotFound, NoWorkspace, WorkspaceRequired
from .store import Store

# What a membership role may do. A plan is a separate matter and is checked separately.
# Proposing and deciding are held by different roles, and the service also refuses a decision by the
# person who asked, whatever role they hold by then.
ROLE_PERMISSIONS = {
    "technician": frozenset({"inventory.read", "inventory.import", "evidence.read", "ownership.assign",
                             "groups.manage", "requests.propose", "changes.route", "contracts.manage",
                             "quarantine.manage", "retirement.manage", "routes.manage",
                             "destruction.manage", "connectors.manage"}),
    "viewer": frozenset({"inventory.read", "evidence.read"}),
    "reviewer": frozenset({"inventory.read", "evidence.read", "requests.decide", "quarantine.review",
                           "retirement.review", "destruction.review"}),
    # The regulated extension. IT stays the operator. These four read the same evidence for their own purpose and
    # operate nothing: a compliance officer assembles the record, counsel alone sees a legal matter, an auditor
    # reads without editing, and the security lead works containment.
    # Who writes what: a compliance officer opens examinations, exception cases and document requests; counsel
    # alone opens a matter and places or releases a hold; an auditor freezes a sample and edits nothing that
    # operations own. Routes for notifications are the technician's, as the workspace's administrator.
    # Clocks: a compliance officer and the security lead record an incident's facts; counsel alone activates a
    # pack, reviews a calculation and decides whether to notify; an auditor reads, and may review somebody else's
    # applicability decision. IT is not on the incident team and reads none of it.
    "compliance": frozenset({"inventory.read", "evidence.read", "compliance.read", "compliance.manage",
                             "audit.sample", "incidents.read", "incidents.manage", "applicability.decide",
                             "applicability.review"}),
    "legal": frozenset({"inventory.read", "evidence.read", "compliance.read", "matters.read", "matters.manage",
                        "incidents.read", "clocks.review", "obligations.approve", "applicability.decide",
                        "applicability.review"}),
    "auditor": frozenset({"inventory.read", "evidence.read", "compliance.read", "audit.sample", "incidents.read",
                          "applicability.review"}),
    "security": frozenset({"inventory.read", "evidence.read", "quarantine.manage", "incidents.read",
                           "incidents.manage"}),
    # Roles added after the persona study. None of them operates the workspace or imports anything.
    # A business owner answers for the systems they are named on, and reads the inventory to do it. A board or
    # committee reader has the one-page brief and nothing else. A records manager and a data steward keep the
    # retention record and clear disposal of what somebody else asked for; a privacy officer also works incidents;
    # a risk owner reads the compliance record and may accept a risk put to them.
    "owner": frozenset({"inventory.read", "evidence.read", "ownership.answer"}),
    "board": frozenset({"brief.read"}),
    "records": frozenset({"inventory.read", "evidence.read", "records.manage", "retirement.review",
                          "destruction.review"}),
    "privacy": frozenset({"inventory.read", "evidence.read", "compliance.read", "records.manage", "incidents.read",
                          "incidents.manage"}),
    "risk": frozenset({"inventory.read", "evidence.read", "compliance.read", "risk.accept"}),
    "steward": frozenset({"inventory.read", "evidence.read", "records.manage"}),
}
# Every member can say they have seen what is waiting for their role. It does nothing else, and a sample sign-in,
# which is not a member of anything, cannot.
ROLE_PERMISSIONS = {role: held | {"attention.acknowledge"} for role, held in ROLE_PERMISSIONS.items()}
# What each role is called where a person reads it.
ROLE_TITLES = {"technician": "IT operator", "viewer": "Viewer", "reviewer": "Reviewer", "compliance": "Compliance officer",
               "legal": "Counsel", "auditor": "Internal audit", "security": "Security lead", "owner": "Business owner",
               "board": "Board or committee reader", "records": "Records manager", "privacy": "Privacy officer",
               "risk": "Risk owner", "steward": "Data steward"}


def permissions_for(role: str) -> frozenset[str]:
    """What a membership role may do: the table above, and what the gap packages add to it for their own records."""
    from .ext import grants          # imported late: the packages build on this module

    return ROLE_PERMISSIONS[role] | grants().get(role, frozenset())


@dataclass(frozen=True)
class AuthContext:
    tenant_id: str
    principal: str            # the accountable caller
    client: str               # the surface acting for them: rest, mcp, console
    permissions: frozenset[str]
    environments: frozenset[str]
    all_environments: bool
    role: str | None = None   # the membership role, for a local operator; None for a sample sign-in

    def allows(self, permission: str) -> bool:
        return permission in self.permissions

    def can_see(self, environment: str) -> bool:
        """Tenant-wide sources are visible to every caller in the tenant; the rest need the environment."""
        return environment == "global" or self.all_environments or environment in self.environments


@dataclass(frozen=True)
class Identity:
    """Who is calling, before any workspace is resolved."""

    key: str
    label: str | None
    kind: str                 # "sample" | "operator"
    name: str | None = None   # what the person typed about themselves, or a sample's invented person


def sample_reads(role: str | None) -> frozenset[str]:
    """Reads a gap package adds for a role are also held by a sample's invented person of that role. A named list
    of reads and nothing else: no sample sign-in ever holds a permission that writes."""
    from .ext import people          # imported late: the packages build on this module

    return permissions_for(role) & people.SAMPLE_READS if role in ROLE_PERMISSIONS else frozenset()


def _sample(found, client: str, workspace: str | None) -> AuthContext:
    tenant, principal = found
    if workspace is not None and workspace != tenant.id:
        raise NotFound()      # a sample sign-in has one workspace and cannot name another
    return AuthContext(
        tenant_id=tenant.id, principal=principal.key, client=client,
        permissions=frozenset(principal.permissions) | sample_reads(principal.role),
        environments=frozenset(e for e in principal.environments if e != "*"),
        all_environments="*" in principal.environments)      # role stays None: a sample sign-in is no member


def _member(store: Store, account, client: str, workspace: str | None) -> AuthContext:
    """The workspace comes from a current membership. Naming one you are not in finds nothing."""
    memberships = store.memberships(account.key)
    if workspace is not None:
        if workspace not in memberships:
            raise NotFound()
        tenant_id = workspace
    elif not memberships:
        raise NoWorkspace()
    elif len(memberships) > 1:
        raise WorkspaceRequired()
    else:
        tenant_id = next(iter(memberships))
    role = memberships[tenant_id]
    return AuthContext(tenant_id=tenant_id, principal=account.key, client=client,
                       permissions=permissions_for(role), environments=frozenset(), all_environments=True, role=role)


def identify_token(store: Store, token: str) -> Identity | None:
    if not token:
        return None
    found = store.principal_by_token(token)
    if found is not None:
        return Identity(found[1].key, found[1].label, "sample", found[1].person)
    account = store.account_by_token(token)
    return Identity(account.key, account.label, "operator", account.name) if account else None


def authenticate_token(store: Store, token: str, client: str = "rest", workspace: str | None = None) -> AuthContext | None:
    """None if the token is unknown. Raises if the caller is known and has no usable workspace."""
    if not token:
        return None
    found = store.principal_by_token(token)
    if found is not None:
        return _sample(found, client, workspace)
    account = store.account_by_token(token)
    return _member(store, account, client, workspace) if account else None


def context_for_principal(store: Store, key: str, client: str = "local", workspace: str | None = None) -> AuthContext | None:
    found = store.principal_by_key(key)
    if found is not None:
        return _sample(found, client, workspace)
    account = store.account_by_key(key)
    return _member(store, account, client, workspace) if account else None
