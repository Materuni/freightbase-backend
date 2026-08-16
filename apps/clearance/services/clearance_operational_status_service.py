from apps.clearance.models import ClearanceOperationalStatusEvent, ClearanceStatusCatalog
from apps.clearance.permissions import is_declaration_hod, is_owner_or_admin
from apps.clearance.services.transfer_service import TransferService


class ClearanceOperationalStatusService:
    """Record operational clearance status (Thosmamis ``ClearanceStatusService``)."""

    @classmethod
    def record_status(cls, file, user, tenant, *, status_id, rejection_notes=None):
        if not status_id:
            raise ValueError("status_id is required")

        try:
            status = ClearanceStatusCatalog.internal.get(pk=status_id)
        except (ClearanceStatusCatalog.DoesNotExist, ValueError, TypeError):
            raise ValueError("Invalid status_id or status is not active")

        last_transfer = TransferService.get_last_transfer(file)
        holder = TransferService.get_current_holder(file)

        if last_transfer is None and holder is None:
            may_act = (
                getattr(user, "is_platform_admin", False)
                or is_owner_or_admin(user, tenant)
                or is_declaration_hod(user, tenant)
            )
            if not may_act:
                raise ValueError(
                    "Only Declaration HOD can update clearance status before first transfer"
                )
        elif holder != user:
            raise ValueError("Only the current file holder can update the clearance status")

        return ClearanceOperationalStatusEvent.objects.create(
            file=file,
            status=status,
            changed_by=user,
            rejection_notes=rejection_notes or "",
        )
