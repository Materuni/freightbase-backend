"""Base adapter for SMS delivery vendors."""


class SMSAdapter:
    name = "base"

    def send(self, phone: str, message: str) -> str:
        raise NotImplementedError
