"""Give a person access to the Platform console, change their role, or take
access away -- from the server.

This is how the FIRST founder gets in (nobody can invite from the console
until someone can sign in to it). With --create the account is made if it
doesn't exist yet: the name and password are asked for in the terminal, so
the password never appears in the shell history.

  python manage.py grant_platform_role --email you@company.com --role founder --create
  python manage.py grant_platform_role --email them@company.com --role finance
  python manage.py grant_platform_role --email them@company.com --revoke
"""
from getpass import getpass

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.utils.text import slugify

from apps.console.permissions import ROLES


class Command(BaseCommand):
    help = "Give, change or remove Platform console access. --create makes the account if it doesn't exist."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--role", choices=ROLES)
        parser.add_argument("--revoke", action="store_true")
        parser.add_argument("--create", action="store_true",
                            help="Create the account if there is none (asks for name and password).")

    def handle(self, *args, email, role=None, revoke=False, create=False, **options):
        if not revoke and not role:
            raise CommandError("Give --role (founder, finance, sales, support) or --revoke.")
        User = get_user_model()
        email = email.strip().lower()
        user = User.objects.filter(email__iexact=email).first()

        if user is None:
            if not create or revoke:
                raise CommandError(f"No account with the email {email}. Add --create to make one.")
            user = self._create(User, email)

        user.platform_role = "" if revoke else role
        user.save(update_fields=["platform_role"])
        from apps.console.services import log
        log(None, "role_revoked" if revoke else "role_granted",
            f"{user.email}: console access {'removed' if revoke else f'as {role}'} (from the server)",
            target=user.email, role=user.platform_role)
        self.stdout.write(self.style.SUCCESS(
            f"{user.email}: {'no console access' if revoke else f'console access as {role}'}."))

    def _create(self, User, email):
        self.stdout.write(f"Creating an account for {email}.")
        first = input("First name: ").strip()
        last = input("Last name: ").strip()
        while True:
            password = getpass("Password: ")
            if password != getpass("Password again: "):
                self.stderr.write("The two passwords don't match. Try again.")
                continue
            try:
                validate_password(password)
            except ValidationError as exc:
                self.stderr.write(" ".join(exc.messages))
                continue
            break
        base = slugify(email.split("@")[0])[:120] or "user"
        username, n = base, 1
        while User.objects.filter(username=username).exists():
            n += 1
            username = f"{base}{n}"
        user = User.objects.create_user(username=username, email=email, password=password,
                                        first_name=first, last_name=last)
        self.stdout.write(self.style.SUCCESS(f"Account created for {email}."))
        return user
