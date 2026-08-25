from rest_framework.exceptions import APIException


class WorkspaceNotReady(APIException):
    """Raised while a tenant schema is still being provisioned asynchronously."""

    status_code = 503
    default_detail = "Your workspace is still being set up. Try again in a few seconds."
    default_code = "workspace_not_ready"

    def __init__(self, schema_status="pending", detail=None, code=None):
        payload = {
            "detail": detail if detail is not None else self.default_detail,
            "code": code if code is not None else self.default_code,
            "schema_status": schema_status or "pending",
        }
        super().__init__(detail=payload, code=self.default_code)
