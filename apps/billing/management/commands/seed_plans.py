from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Seed the Starter/Growth/Enterprise plans, entitlements and defaults."

    ENTITLEMENTS = [
        ("advanced_reporting", "Advanced & blended reporting"),
        ("api_access", "API access"),
        ("multi_branch", "Multiple branches"),
        ("priority_support", "Priority support"),
        ("clearance_workflow", "Clearance stage workflow & SLAs"),
        ("custom_domain", "Custom domain"),
    ]

    # code -> (name, user_cap, monthly_price, is_featured, [entitlement codes enabled])
    PLANS = {
        "starter": ("Starter", 3, 60000, False, []),
        "growth": ("Growth", 15, 120000, True,
                   ["advanced_reporting", "clearance_workflow", "priority_support"]),
        "enterprise": ("Enterprise", None, 200000, False,
                       ["advanced_reporting", "clearance_workflow", "priority_support",
                        "api_access", "multi_branch", "custom_domain"]),
    }

    def handle(self, *args, **options):
        from apps.billing.models import Plan, Entitlement, PlanEntitlement, PlatformConfiguration

        entitlements = {}
        for code, name in self.ENTITLEMENTS:
            ent, _ = Entitlement.objects.get_or_create(code=code, defaults={"name": name})
            entitlements[code] = ent

        for i, (code, (name, user_cap, price, featured, enabled_codes)) in enumerate(self.PLANS.items()):
            plan, _ = Plan.objects.update_or_create(
                code=code,
                defaults={
                    "name": name, "user_cap": user_cap, "monthly_price": price,
                    "is_featured": featured, "sort_order": i,
                },
            )
            enabled = set(enabled_codes)
            for ent_code, ent in entitlements.items():
                PlanEntitlement.objects.update_or_create(
                    plan=plan, entitlement=ent,
                    defaults={"enabled_by_default": ent_code in enabled},
                )

        PlatformConfiguration.get_solo()
        self.stdout.write(self.style.SUCCESS("Seeded 3 plans, 6 entitlements, and platform config."))
