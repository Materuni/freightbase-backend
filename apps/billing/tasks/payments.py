from celery import shared_task


@shared_task
def reconcile_pending_checkouts() -> int:
    from apps.billing.services.payments import reconcile_pending_checkouts as run
    return run()


@shared_task
def sweep_subscriptions() -> dict:
    from apps.billing.services.payments import sweep_subscriptions as run
    return run()
