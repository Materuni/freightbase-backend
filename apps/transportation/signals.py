from django.db.models.signals import post_save
from django.dispatch import receiver


@receiver(post_save, sender="cash.CashRequest", dispatch_uid="sync_transportation_expense")
def sync_transportation_expense(sender, instance, **kwargs):
    from apps.transportation.services.expense_sync import sync_transportation_expense_from_cash_request

    sync_transportation_expense_from_cash_request(instance)
