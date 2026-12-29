"""Service errors shared by every interface.

Messages are fixed strings chosen by the service. They never echo caller input.
"""
from __future__ import annotations


class ServiceError(Exception):
    status = 500
    code = "internal_error"
    default_message = "Internal error."

    def __init__(self, message: str | None = None, *, fields: dict | None = None,
                 details: dict | None = None) -> None:
        self.message = message or self.default_message
        self.fields = dict(fields or {})       # service-chosen facts about the refusal, never caller input
        self.details = dict(details or {})
        super().__init__(self.message)

    def body(self) -> dict:
        return {"error": {"code": self.code, "message": self.message, **self.fields}, **self.details}


class Unauthenticated(ServiceError):
    status, code, default_message = 401, "unauthenticated", "Authentication required."


class Forbidden(ServiceError):
    """The caller may not perform this operation at all."""

    status, code, default_message = 403, "forbidden", "Operation not permitted."


class NotFound(ServiceError):
    """The object does not exist for this caller. Missing, foreign and restricted look the same."""

    status, code, default_message = 404, "not_found", "Not found."


class InvalidRequest(ServiceError):
    status, code, default_message = 400, "invalid_request", "Invalid request."


class InvalidCursor(ServiceError):
    status, code = 400, "invalid_cursor"
    default_message = "Cursor is invalid or expired. Restart the listing."


class NoWorkspace(ServiceError):
    """A local operator sign-in that has not created a workspace has nowhere to read from or write to."""

    status, code = 409, "no_workspace"
    default_message = "This sign-in has no workspace yet. Create one to save anything."


class WorkspaceRequired(ServiceError):
    status, code = 400, "workspace_required"
    default_message = "This sign-in belongs to more than one workspace. Say which one."


class PlanRequired(ServiceError):
    """The workspace's plan does not include this. The plan is read from the workspace record, never the request."""

    status, code, default_message = 403, "plan_required", "This is not part of the workspace's plan."


class LimitExceeded(ServiceError):
    """The request would take the workspace past a limit of its plan. Nothing was stored."""

    status, code, default_message = 409, "limit_exceeded", "This is above a limit of the workspace's plan."


class SubsetMustKeep(LimitExceeded):
    code = "subset_must_keep"
    default_message = ("The chosen subset leaves out a device this workspace already manages and that is still in "
                       "the file. Leaving it out would make it look gone.")


class SelfApproval(ServiceError):
    """The person deciding is the person who asked. Holding a different role by now changes nothing."""

    status, code = 403, "self_approval"
    default_message = "The person who asked for this cannot decide it. Someone else has to."


class Conflict(ServiceError):
    """The request is well formed and the record it addresses is not in a state that allows it."""

    status, code, default_message = 409, "conflict", "The record is not in a state that allows this."


class StaleRevision(Conflict):
    code = "stale_revision"
    default_message = "This record has changed since it was read. Read it again before deciding."


class KeyConflict(Conflict):
    code = "key_conflict"
    default_message = "This operation key was already used for a different request."


class NotPending(Conflict):
    code = "not_pending"
    default_message = "This request is not waiting for that step."


class ApprovalInvalidated(Conflict):
    code = "approval_invalidated"
    default_message = ("What this system can do changed after the request was sent for review, so the request no "
                       "longer describes it. Propose it again.")


class NotConfirmed(Conflict):
    code = "not_confirmed"
    default_message = "This case is a draft. A person confirms its plan before anything is handed off."


class CaseRefused(Conflict):
    """A step the case rules will not take as things stand. The code names the rule that stopped it."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class OwnerRequired(Conflict):
    code = "owner_required"
    default_message = "This system has no accountable owner on the current roster. Record an accepted owner first."


class NothingProposed(Conflict):
    code = "nothing_proposed"
    default_message = "Nobody is proposed for that role and waiting to answer."
