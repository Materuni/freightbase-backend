"""The console team: who has a platform role, inviting people, accepting.

An invite email carries a link (token) and a 6-digit code. Either one,
together with the invited email, accepts it. Only hashes are stored.
Accepting either creates the account (name + password) or, for someone who
already has a Shehena account, asks for that account's password -- the
invite alone never takes over an existing account.
"""
import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from apps.console.models import PlatformInvite
from apps.console.permissions import ROLES, role_of
from apps.console.services import log

User = get_user_model()
INVITE_DAYS = 7
ROLE_LABEL = dict(User.PLATFORM_ROLES)


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _founders():
    return User.objects.filter(platform_role="founder", is_active=True)


def invite_link(token: str) -> str:
    return f"{settings.CONSOLE_URL}/accept-invite?token={token}"


def _send_invite_email(invite, token, code, inviter):
    from apps.integrations.email.dispatcher import send_email

    link = invite_link(token)
    who = inviter.display_name if inviter else "The Shehena team"
    role = ROLE_LABEL.get(invite.role, invite.role)
    text = (f"{who} invited you to the Shehena Platform console as {role}.\n\n"
            f"Accept: {link}\nOr enter this code on the console's sign-in page: {code}\n\n"
            f"The invitation expires in {INVITE_DAYS} days.")
    html = (f"<p>{who} invited you to the <strong>Shehena Platform console</strong> as <strong>{role}</strong>.</p>"
            f'<p><a href="{link}">Accept the invitation</a></p>'
            f"<p>Or enter this code: <strong style=\"font-size:18px;letter-spacing:3px\">{code}</strong></p>"
            f"<p style=\"color:#666\">The invitation expires in {INVITE_DAYS} days.</p>")
    try:
        return send_email(invite.email, "Your invitation to the Shehena Platform console", html, text)
    except Exception:  # noqa: BLE001 -- the link and code are also shown to the inviter
        return "email-failed"


@transaction.atomic
def create_invite(actor, email: str, role: str, name: str = ""):
    """Returns (invite, token, code, delivery). token/code exist only here."""
    email = (email or "").strip().lower()
    if not email or "@" not in email:
        raise ValueError("Enter the person's email address.")
    if role not in ROLES:
        raise ValueError("Choose a role.")
    existing = User.objects.filter(email__iexact=email).first()
    if existing and role_of(existing):
        raise ValueError(f"{email} is already on the console team as {ROLE_LABEL.get(existing.platform_role)}.")
    # One live invite per email: a new one replaces the old.
    PlatformInvite.objects.filter(email__iexact=email, accepted_at__isnull=True, revoked_at__isnull=True) \
        .update(revoked_at=timezone.now())
    token = secrets.token_urlsafe(32)
    code = f"{secrets.randbelow(1_000_000):06d}"
    invite = PlatformInvite.objects.create(
        email=email, name=(name or "").strip()[:150], role=role, token_hash=_hash(token), code_hash=_hash(code),
        invited_by=actor, expires_at=timezone.now() + timedelta(days=INVITE_DAYS),
    )
    delivery = _send_invite_email(invite, token, code, actor)
    log(actor, "invite_sent", f"Invited {email} as {ROLE_LABEL.get(role, role)}", email=email, role=role)
    return invite, token, code, delivery


def revoke_invite(actor, invite_id):
    invite = PlatformInvite.objects.filter(pk=invite_id).first()
    if invite is None or not invite.is_open:
        raise ValueError("This invitation is no longer open.")
    invite.revoked_at = timezone.now()
    invite.save(update_fields=["revoked_at", "updated_at"])
    log(actor, "invite_revoked", f"Invitation for {invite.email} withdrawn", email=invite.email)


def find_invite(token: str = "", email: str = "", code: str = ""):
    """The open invite for a link token, or for an email + code."""
    if token:
        invite = PlatformInvite.objects.filter(token_hash=_hash(token)).first()
    else:
        email = (email or "").strip().lower()
        invite = (PlatformInvite.objects.filter(email__iexact=email, accepted_at__isnull=True, revoked_at__isnull=True)
                  .order_by("-created_at").first())
        if invite is not None and invite.code_hash != _hash((code or "").strip()):
            _bump_attempts(invite)
            invite.attempts += 1
            raise ValueError("That code isn't right." if invite.attempts < 5
                             else "Too many wrong codes. Ask for a new invitation.")
    if invite is None or not invite.is_open:
        raise ValueError("This invitation is invalid, expired or already used. Ask for a new one.")
    return invite


def _bump_attempts(invite):
    PlatformInvite.objects.filter(pk=invite.pk).update(attempts=invite.attempts + 1)


def accept_invite(*, token="", email="", code="", first_name="", last_name="", password=""):
    # Wrong codes / passwords are counted outside the transaction below, so a
    # failed attempt still counts (a rollback would otherwise erase it).
    invite = find_invite(token=token, email=email, code=code)
    user = User.objects.filter(email__iexact=invite.email).first()
    if user is not None:
        # Existing Shehena account: prove it's theirs with its password.
        if authenticate(username=user.get_username(), password=password) is None:
            _bump_attempts(invite)
            raise ValueError("You already have a Shehena account with this email. Enter that account's password.")
    else:
        first_name, last_name = (first_name or "").strip(), (last_name or "").strip()
        if not first_name:
            raise ValueError("Enter your first name.")
        try:
            validate_password(password)
        except DjangoValidationError as exc:
            raise ValueError(" ".join(exc.messages))
    return _join(invite.pk, user, first_name, last_name, password)


@transaction.atomic
def _join(invite_pk, user, first_name, last_name, password):
    invite = PlatformInvite.objects.select_for_update().get(pk=invite_pk)
    if not invite.is_open:
        raise ValueError("This invitation was just used or withdrawn.")
    if user is None:
        base = slugify(invite.email.split("@")[0])[:120] or "user"
        username, n = base, 1
        while User.objects.filter(username=username).exists():
            n += 1
            username = f"{base}{n}"
        user = User.objects.create_user(username=username, email=invite.email, password=password,
                                        first_name=first_name, last_name=last_name)
    user.platform_role = invite.role
    user.save(update_fields=["platform_role"])
    invite.accepted_at, invite.accepted_by = timezone.now(), user
    invite.save(update_fields=["accepted_at", "accepted_by", "updated_at"])
    log(user, "invite_accepted", f"{user.email} joined the console team as {ROLE_LABEL.get(invite.role)}",
        email=user.email, role=invite.role)
    return user


@transaction.atomic
def change_role(actor, user_id, role: str):
    if role not in ROLES:
        raise ValueError("Choose a role.")
    member = User.objects.select_for_update().filter(pk=user_id).exclude(platform_role="").first()
    if member is None:
        raise ValueError("This person isn't on the console team.")
    if member.pk == actor.pk:
        raise ValueError("You can't change your own role. Ask another founder.")
    before = member.platform_role
    if before == role:
        raise ValueError(f"Already {ROLE_LABEL.get(role)}.")
    if before == "founder" and _founders().exclude(pk=member.pk).count() == 0:
        raise ValueError("The console needs at least one founder.")
    member.platform_role = role
    member.save(update_fields=["platform_role"])
    log(actor, "role_changed", f"{member.email}: {ROLE_LABEL.get(before)} → {ROLE_LABEL.get(role)}",
        email=member.email, before=before, after=role)
    return member


@transaction.atomic
def remove_member(actor, user_id):
    member = User.objects.select_for_update().filter(pk=user_id).exclude(platform_role="").first()
    if member is None:
        raise ValueError("This person isn't on the console team.")
    if member.pk == actor.pk:
        raise ValueError("You can't remove yourself. Ask another founder.")
    if member.platform_role == "founder" and _founders().exclude(pk=member.pk).count() == 0:
        raise ValueError("The console needs at least one founder.")
    before = member.platform_role
    member.platform_role = ""
    member.save(update_fields=["platform_role"])
    log(actor, "role_revoked", f"{member.email} removed from the console team", email=member.email, role=before)
