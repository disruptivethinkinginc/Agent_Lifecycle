"""What package ``legal`` adds to the surface older tests pin. See ``pins.py``."""

ROUTES: dict[str, tuple[str, ...]] = {
    "/v1/outbox": ("get", "post"),
    "/v1/matters/{matter_id}/custodian-steps": ("post",),
    "/v1/matters/{matter_id}/scoped-holds": ("post",),
    "/v1/matters/{matter_id}/reports": ("post",),
    "/v1/matters/{matter_id}/details": ("post",),
    "/v1/matters/{matter_id}/links": ("post",),
    "/v1/incidents/{incident_id}/matters": ("get",),
    "/v1/assets/{asset_id}/matters": ("get",),
    "/v1/legal-dates/next": ("get",),
    "/v1/incident-reports": ("post",),
    "/v1/incidents/{incident_id}/account": ("post",),
    "/v1/obligations/exemptions": ("post",),
    "/v1/obligations/validations": ("post",),
    "/v1/notifications/audience-routes": ("post",),
    "/v1/notifications/audience-routes/test": ("post",),
    "/v1/notifications/route-names": ("post",),
    "/v1/notifications/routes/all": ("get",),
}
# Buttons this package draws on screens a read-only sample can open. Each copies text and records nothing.
# ("Copy release notice" is drawn only on a released hold, and no sample holds one.)
BUTTONS: set[str] = {"Copy message", "Copy notice"}
