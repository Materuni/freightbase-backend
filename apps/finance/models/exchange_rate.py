from django.conf import settings
from django.db import models


class ExchangeRateSetting(models.Model):
    """The workspace's default TZS-per-USD rate -- a per-tenant singleton (the
    finance app is tenant-scoped, so one row per schema).

    It is only a default. Each clearance file copies it into its own
    `dollar_rate` when created, and each trip keeps its own `fx_rates`, so
    changing this setting never alters the rate already recorded on a file or
    trip. Finance edits a file's or trip's own rate when it differs."""

    tzs_per_usd = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True,
                                      help_text="Default rate: 1 USD = this many TZS.")
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"1 USD = {self.tzs_per_usd or '—'} TZS"

    @classmethod
    def get_or_create_default(cls):
        return cls.objects.first() or cls.objects.create()

    @classmethod
    def current_tzs_per_usd(cls):
        """The default rate, or None when it has not been set."""
        row = cls.objects.only("tzs_per_usd").first()
        return row.tzs_per_usd if row and row.tzs_per_usd and row.tzs_per_usd > 0 else None
