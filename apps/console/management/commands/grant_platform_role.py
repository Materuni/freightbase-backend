from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from apps.console.permissions import ROLES


class Command(BaseCommand):
    help = ("Give a person access to the Platform console (console.<domain>), change their role, "
            "or take access away. The person must already have a Shehena account.\n"
            "  grant_platform_role --email you@company.com --role founder\n"
            "  grant_platform_role --email them@company.com --revoke")

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--role", choices=ROLES)
        parser.add_argument("--revoke", action="store_true")

    def handle(self, *args, email, role=None, revoke=False, **options):
        if not revoke and not role:
            raise CommandError("Give --role (founder, finance, sales, support) or --revoke.")
        user = get_user_model().objects.filter(email__iexact=email.strip()).first()
        if user is None:
            raise CommandError(f"No account with the email {email}.")
        user.platform_role = "" if revoke else role
        user.save(update_fields=["platform_role"])
        from apps.console.services import log
        log(None, "role_revoked" if revoke else "role_granted",
            f"{user.email}: console access {'removed' if revoke else f'as {role}'} (from the server)",
            target=user.email, role=user.platform_role)
        self.stdout.write(self.style.SUCCESS(
            f"{user.email}: {'no console access' if revoke else f'console access as {role}'}."))
