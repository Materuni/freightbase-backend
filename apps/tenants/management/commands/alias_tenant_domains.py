from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = (
        "Alias every Domain row from one base domain onto another, for a "
        "platform domain cutover (e.g. api.shehena.kezmak.co.tz -> "
        "api.shehena.co.tz). For each existing row '<label>.<old-base>' (or "
        "the bare apex '<old-base>'), ensures a matching row on the new base "
        "for the same tenant. Idempotent — safe to re-run. Old rows are kept "
        "so the old domain keeps resolving tenants during the transition; "
        "--make-primary flips is_primary to the new rows (used by URL "
        "generation), leaving the old rows as secondary aliases."
    )

    def add_arguments(self, parser):
        parser.add_argument("--old", required=True, help="Old base domain, e.g. api.shehena.kezmak.co.tz")
        parser.add_argument("--new", required=True, help="New base domain, e.g. api.shehena.co.tz")
        parser.add_argument("--make-primary", action="store_true",
                            help="Mark the new rows primary (and old ones non-primary).")
        parser.add_argument("--dry-run", action="store_true",
                            help="Report what would change without writing.")

    def handle(self, *args, **options):
        from apps.tenants.models import Domain

        old, new = options["old"], options["new"]
        if old == new:
            raise CommandError("--old and --new are the same domain.")

        rows = list(Domain.objects.filter(domain__endswith=old).select_related("tenant"))
        if not rows:
            raise CommandError(f"No Domain rows end with '{old}' — nothing to alias.")

        created = skipped = flipped = 0
        for row in rows:
            if row.domain == old:
                target = new  # apex (public tenant)
            elif row.domain.endswith(f".{old}"):
                target = f"{row.domain[: -(len(old) + 1)]}.{new}"
            else:
                # endswith matched mid-label (e.g. 'xapi.shehena...') — not ours.
                continue

            exists = Domain.objects.filter(domain=target).first()
            if exists:
                if exists.tenant_id != row.tenant_id:
                    raise CommandError(
                        f"'{target}' already exists but belongs to tenant "
                        f"{exists.tenant_id}, not {row.tenant_id} — resolve by hand."
                    )
                skipped += 1
            else:
                if not options["dry_run"]:
                    Domain.objects.create(
                        domain=target, tenant=row.tenant,
                        is_primary=False,  # primary handled uniformly below
                    )
                created += 1
                self.stdout.write(f"  {row.domain} -> {target}")

            if options["make_primary"] and not options["dry_run"]:
                Domain.objects.filter(tenant=row.tenant, domain=target).update(is_primary=True)
                updated = Domain.objects.filter(tenant=row.tenant, domain=row.domain,
                                                is_primary=True).update(is_primary=False)
                flipped += updated

        prefix = "[dry-run] " if options["dry_run"] else ""
        self.stdout.write(self.style.SUCCESS(
            f"{prefix}alias_tenant_domains: {created} created, {skipped} already present, "
            f"{flipped} primary flags moved to '{new}'."
        ))
