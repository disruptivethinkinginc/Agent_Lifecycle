"""Service errors shared by every interface.

Messages are fixed strings chosen by the service. They never echo caller input.
"""
from __future__ import annotations


class ServiceError(Exception):
    status = 500
    code = "internal_error"
    default_message = "Internal error."

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)

    def body(self) -> dict:
        return {"error": {"code": self.code, "message": self.message}}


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
