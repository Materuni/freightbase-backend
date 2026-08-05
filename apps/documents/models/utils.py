import os
from datetime import datetime


def sanitize_filename(filename: str) -> str:
    filename = os.path.basename(filename).replace(" ", "_")
    safe_chars = "-_.()"
    filename = "".join(c for c in filename if c.isalnum() or c in safe_chars)
    if len(filename) > 200:
        name, ext = os.path.splitext(filename)
        filename = name[:200] + ext
    return filename or "file"


def document_upload_path(instance, filename: str) -> str:
    """{app_label}/{document_type}/{year}/{month}/{name}_{timestamp}{ext}"""
    now = datetime.now()
    name, ext = os.path.splitext(sanitize_filename(filename))
    unique = f"{name}_{now.strftime('%Y%m%d_%H%M%S')}{ext}"
    return os.path.join(
        instance.content_type.app_label, instance.document_type.lower(),
        now.strftime("%Y"), now.strftime("%m"), unique,
    )
