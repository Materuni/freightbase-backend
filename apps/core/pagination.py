from rest_framework.pagination import CursorPagination


class TimeStampedCursorPagination(CursorPagination):
    """Cursor pagination keyed on created_at (every model has it). DRF's default
    orders by '-created', which does not exist and 500s list views."""
    ordering = "-created_at"
    page_size = 20
