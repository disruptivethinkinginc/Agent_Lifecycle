"""What every package shares: who a sign-in is, when an entry was stored, and the workspace's own settings.

Gap package ``base``. A person's name is what they typed about themselves. It makes a record readable; it is not
a verified identity, and a sign-in is still a stand-in, not authentication. A sample sign-in carries an invented
person so that a sample record reads the way a real one would.
"""
from __future__ import annotations

from typing import Any
from zoneinfo import available_timezones

from pydantic import BaseModel

from ..authz import ROLE_TITLES, AuthContext
from ..domain import iso
from ..errors import InvalidRequest
from ..opkit import Operation, Param, Setting

NAME = "base"
GRANTS: dict[str, frozenset[str]] = {"technician": frozenset({"settings.manage"})}

# Actors that are not people. A record made by one of these says so in words.
NOT_A_PERSON = {"system": "DeputyGuard itself", "fixture": "the sample's own set-up",
                "collector": "a scripted collector"}
NO_LONGER = "a sign-in that is no longer a member"


def _zone(value) -> str:
    if not isinstance(value, str) or value not in available_timezones():
        raise InvalidRequest("time_zone must be a time zone name such as Europe/London or America/New_York.")
    return value


SETTINGS: tuple[Setting, ...] = (
    Setting("time_zone", "The time zone this workspace's times are shown in, as an IANA name. Times are stored "
                         "in UTC whatever this says.", _zone),
)


class PersonSays(BaseModel):
    key: str
    name: str | None            # what the person typed about themselves, or a sample's invented person
    role: str | None
    title: str | None
    you: bool
    says: str                   # how a sentence names them: "Dana Whitfield, IT operator"


class WorkspaceName(BaseModel):
    id: str
    label: str
    synthetic: bool


class MembersPage(BaseModel):
    workspace: WorkspaceName
    people: list[PersonSays]
    note: str


class Recorded(BaseModel):
    """Who stored an entry and when. Two times: the clock the evidence was read against, and this computer's."""

    by: str
    by_says: str
    at: str
    recorded_at: str | None     # None for an entry stored before this was kept


class SettingsPage(BaseModel):
    workspace: WorkspaceName
    settings: dict[str, Any]
    recorded: dict[str, Recorded]
    shown_in: str | None        # the zone screens show times in when none is chosen: a sample's own, else None
    can_change: bool


def _lower(title: str) -> str:
    return title if title.startswith("IT ") else title[0].lower() + title[1:]


class Service:
    def __init__(self, workspace) -> None:
        self.ws = workspace
        self.inv = workspace.inv

    # -- people --

    def _known(self, tenant_id: str) -> dict[str, tuple[str | None, str | None]]:
        """Every actor key this workspace can put a role to: its members, or a sample's sign-ins and fixture actors."""
        store = self.inv.store
        known: dict[str, tuple[str | None, str | None]] = {}
        tenant = store.tenant(tenant_id)
        if tenant is not None:
            for person in tenant.people:
                known[person.key] = (person.name, person.role)
            for principal in tenant.principals:
                known[principal.key] = (principal.person, principal.role)
        for key, role in store.members(tenant_id).items():
            account = store.account_by_key(key)
            known[key] = (account.name if account else None, role)
        return known

    def person(self, tenant_id: str, key: str, *, name: str | None = None, viewer: str | None = None,
               known: dict | None = None) -> PersonSays:
        """Who an actor key is, here. ``name`` is the name kept with an entry when it was stored, if any."""
        if key in NOT_A_PERSON:
            return PersonSays(key=key, name=None, role=None, title=None, you=False, says=NOT_A_PERSON[key])
        current, role = (known if known is not None else self._known(tenant_id)).get(key, (None, None))
        shown = name or current
        title = ROLE_TITLES.get(role) if role else None
        if shown and title:
            says = f"{shown}, {title}"
        elif shown:
            says = f"{shown} ({NO_LONGER.removeprefix('a sign-in that is ')})"
        elif title:
            says = f"the {_lower(title)} role, no person recorded"
        else:
            says = NO_LONGER
        return PersonSays(key=key, name=shown, role=role, title=title, you=key == viewer, says=says)

    def who(self, tenant_id: str, key: str, name: str | None = None) -> str:
        """The words for an actor in a sentence the service writes."""
        return self.person(tenant_id, key, name=name).says

    def recorded(self, tenant_id: str, event) -> Recorded:
        """Who stored a workspace event and when, for any package that shows one."""
        return Recorded(by=event.actor, by_says=self.who(tenant_id, event.actor, event.actor_name), at=iso(event.at),
                        recorded_at=iso(event.recorded_at) if event.recorded_at else None)

    def members_list(self, ctx: AuthContext) -> MembersPage:
        view = self.inv.view(ctx)
        tenant = view.tenant
        known = self._known(tenant.id)
        people = [self.person(tenant.id, key, viewer=ctx.principal, known=known) for key in known]
        people.sort(key=lambda p: (not p.you, (p.title or "~"), (p.name or "~").casefold(), p.key))
        return MembersPage(
            workspace=WorkspaceName(id=tenant.id, label=tenant.label, synthetic=tenant.synthetic), people=people,
            note=("Invented people of a sample workspace. Nothing here is a real sign-in." if tenant.synthetic else
                  "Invented people of a practice copy. Whoever made the copy plays each of them, and none of them is "
                  "a real sign-in." if tenant.practice_of else
                  "Names are what each person typed about themselves. A sign-in in this build is a stand-in, "
                  "not authentication."))

    # -- settings --

    def setting(self, tenant_id: str, key: str):
        """The current value of one setting, or its default."""
        from . import settings

        declared = settings()[key]
        events = [e for e in self.inv.store.events(tenant_id, "setting_set") if e.subject == key]
        return events[-1].payload["value"] if events else declared.default

    def _sample_zone(self, tenant) -> str | None:
        """Where a sample's organisation is. A workspace of one's own chooses its zone, so nothing is guessed there."""
        zones = [e.payload.get("zone") for e in self.inv.store.events(tenant.id, "profile_saved")] if tenant.synthetic else []
        return next((zone for zone in reversed(zones) if zone), None)

    def settings_get(self, ctx: AuthContext) -> SettingsPage:
        from . import settings

        view = self.inv.view(ctx)
        tenant = view.tenant
        values = {key: declared.default for key, declared in settings().items()}
        recorded: dict[str, Recorded] = {}
        for event in self.inv.store.events(tenant.id, "setting_set"):
            if event.subject in values:
                values[event.subject] = event.payload["value"]
                recorded[event.subject] = self.recorded(tenant.id, event)
        return SettingsPage(workspace=WorkspaceName(id=tenant.id, label=tenant.label, synthetic=tenant.synthetic),
                            settings=values, recorded=recorded, can_change=ctx.allows("settings.manage"),
                            shown_in=self._sample_zone(tenant) if values["time_zone"] is None else None)

    def settings_save(self, ctx: AuthContext, **values) -> SettingsPage:
        from . import settings

        self.inv.require(ctx, "settings.manage")
        declared = settings()
        if not values:
            raise InvalidRequest("Name at least one setting.")
        cleaned = {key: declared[key].clean(value) for key, value in values.items()}     # all checked before any is kept
        now = self.inv.clock()
        for key, value in cleaned.items():
            self.inv.store.append_event(ctx.tenant_id, "setting_set", actor=ctx.principal, at=now, subject=key,
                                        payload={"value": value})
        return self.settings_get(ctx)


OPERATIONS: tuple[Operation, ...] = (
    Operation(
        name="members_list", path="/v1/members", permission=None,
        title="List the people of this workspace",
        description="Who works in this workspace, with the name each gave for themselves, their role and how a "
                    "record names them. For a sample workspace: its invented people.",
        call=lambda service, ctx, **a: service.workspace.ext("base").members_list(ctx, **a)),
)


def settings_operations(declared: dict) -> tuple[Operation, ...]:
    """Reading and saving the workspace's settings. One parameter per setting any package declares."""
    return (
        Operation(
            name="settings_get", path="/v1/settings", permission=None, title="Show the workspace's settings",
            description="The settings this workspace keeps, with who stored each and when.",
            call=lambda service, ctx, **a: service.workspace.ext("base").settings_get(ctx, **a)),
        Operation(
            name="settings_save", path="/v1/settings", permission="settings.manage", method="POST",
            title="Save workspace settings",
            description="Store one or more settings of this workspace. Each value is checked first; nothing is "
                        "stored if any is refused. Changes nothing outside this workspace's own records.",
            call=lambda service, ctx, **a: service.workspace.ext("base").settings_save(ctx, **a),
            params=tuple(Param(s.key, s.description, type=s.type) for s in declared.values())),
    )
