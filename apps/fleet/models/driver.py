from datetime import date

from django.db import models
from apps.core.models import StatusModel


class Driver(StatusModel):
    """A driver employed by the tenant company."""
    DRIVER_STATUS = [("available", "Available"), ("assigned", "Assigned"), ("on_trip", "On Trip")]

    full_name = models.CharField(max_length=150)
    license_number = models.CharField(max_length=50, blank=True)
    # Phase C: confirmed live on Thosmamis's User (drivers are User rows
    # there) as driver_license_issued_date/driver_license_expiry_date +
    # is_driver_license_valid()/days_until_license_expiry() -- a real,
    # working feature, not the "Thosmamis has no license tracking at all"
    # conclusion an earlier, wrong-repo pass at this phase reached. See
    # rules.md.
    license_issued_date = models.DateField(null=True, blank=True)
    license_expiry_date = models.DateField(null=True, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    assigned_vehicle = models.ForeignKey(
        "fleet.Vehicle", null=True, blank=True, on_delete=models.SET_NULL, related_name="drivers")
    driver_status = models.CharField(max_length=20, choices=DRIVER_STATUS, default="available")

    def __str__(self):
        return self.full_name

    def is_available_for_trip(self):
        """Deliberately does NOT check license validity -- matches
        Thosmamis's own live `User.is_available_for_trip()` exactly, which
        has the same check explicitly commented out ("License validation
        disabled for now"). Not a gap Freightbase introduced; a real,
        current Thosmamis product decision, ported as-is. See rules.md."""
        return self.driver_status == "available" and self.is_active

    def is_driver_license_valid(self) -> bool:
        if not self.license_expiry_date:
            return False
        return date.today() <= self.license_expiry_date

    def days_until_license_expiry(self):
        if not self.license_expiry_date:
            return None
        return (self.license_expiry_date - date.today()).days

    def get_driver_license_status(self) -> dict:
        if not self.license_number:
            return {"has_license": False, "message": "No license number provided"}

        days = self.days_until_license_expiry()
        if days is None:
            return {"has_license": False, "message": "No expiry date provided"}

        if days < 0:
            message = f"License expired {abs(days)} days ago"
        elif days <= 30:
            message = f"License expires in {days} days (WARNING)"
        else:
            message = f"License expires in {days} days"

        return {
            "has_license": True,
            "is_valid": self.is_driver_license_valid(),
            "license_number": self.license_number,
            "expiry_date": self.license_expiry_date,
            "days_until_expiry": days,
            "message": message,
        }
