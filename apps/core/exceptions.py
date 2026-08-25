from rest_framework.exceptions import APIException


class WorkspaceNotReady(APIException):
    """Raised while a tenant schema is still being provisioned asynchronously."""

    status_code = 503
    default_detail = "Your workspace is still being set up. Try again in a few seconds."
    default_code = "workspace_not_ready"
