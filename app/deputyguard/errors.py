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
