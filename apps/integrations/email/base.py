"""Base adapter for email delivery vendors."""


class EmailAdapter:
    name = "base"

    def send(self, to: str, subject: str, html: str, text: str = "", attachments=None) -> str:
        raise NotImplementedError
