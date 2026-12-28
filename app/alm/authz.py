"""Authorization context.

The tenant always comes from the verified caller, never from a request field. In this
prototype the "verification" is a fixture token or a fixture principal chosen when a local
MCP server is launched. That is a stand-in so the rest of the service can be exercised; it
is not an authentication protocol.
"""
from __future__ import annotations

from dataclasses import dataclass

from .store import Store


@dataclass(frozen=True)
class AuthContext:
    tenant_id: str
    principal: str            # the accountable caller
    client: str               # the surface acting for them: rest, mcp, console
    permissions: frozenset[str]
    environments: frozenset[str]
    all_environments: bool

    def allows(self, permission: str) -> bool:
        return permission in self.permissions

    def can_see(self, environment: str) -> bool:
        """Tenant-wide sources are visible to every caller in the tenant; the rest need the environment."""
        return environment == "global" or self.all_environments or environment in self.environments


def _context(found, client: str) -> AuthContext | None:
    if found is None:
        return None
    tenant, principal = found
    return AuthContext(
        tenant_id=tenant.id, principal=principal.key, client=client,
        permissions=frozenset(principal.permissions),
        environments=frozenset(e for e in principal.environments if e != "*"),
        all_environments="*" in principal.environments)


def authenticate_token(store: Store, token: str, client: str = "rest") -> AuthContext | None:
    return _context(store.principal_by_token(token), client) if token else None


def context_for_principal(store: Store, key: str, client: str = "local") -> AuthContext | None:
    return _context(store.principal_by_key(key), client)
