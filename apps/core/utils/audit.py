"""Who is making the current request, for audit fields (created_by / updated_by).

Set by TenantScopedMixin.initial() once DRF has authenticated the request (JWT
auth happens in the view, so plain Django middleware would only ever see an
anonymous user), and cleared in finalize_response(). Model saves anywhere in the
request -- views, serializers, services -- can then stamp the user without each
call site passing it. Outside a request (shell, Celery, migrations) it is None
and the fields are left as they are."""
from contextvars import ContextVar

_current_user: ContextVar = ContextVar("audit_current_user", default=None)


def set_current_user(user):
    return _current_user.set(user if getattr(user, "is_authenticated", False) else None)


def reset_current_user(token):
    if token is not None:
        _current_user.reset(token)


def get_current_user():
    return _current_user.get()
