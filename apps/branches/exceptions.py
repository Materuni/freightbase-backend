class InsufficientBalance(Exception):
    """Raised when a debit would push a Branch balance negative.

    Carries `available`/`required` from the read that failed the check —
    which, for a caller following `Branch.update_balance()`'s own contract,
    is a *locked* read — so a view building a structured error response
    (Module 8's `error_code`/`available_amount`/`max_payable_amount` shape)
    doesn't need a second, unlocked query that could already be stale by the
    time it runs.
    """

    def __init__(self, message, *, available=None, required=None):
        super().__init__(message)
        self.available = available
        self.required = required
