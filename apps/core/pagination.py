from rest_framework.pagination import CursorPagination, PageNumberPagination


class StandardPageNumberPagination(PageNumberPagination):
    """Default list pagination: ``?page=`` and ``?page_size=`` (max 100).
    25 a page unless asked otherwise — the list pages offer 25, 50, 75, 100."""
    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 100


class TimeStampedCursorPagination(CursorPagination):
    """Cursor pagination keyed on created_at (every model has it). DRF's default
    orders by '-created', which does not exist and 500s list views."""
    ordering = "-created_at"
    page_size = 20
