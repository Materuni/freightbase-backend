from django.urls import path
from apps.notifications.views import NotificationListView, MarkNotificationReadView, MarkAllNotificationsReadView

app_name = "notifications"
urlpatterns = [
    path("", NotificationListView.as_view(), name="list"),
    path("read-all/", MarkAllNotificationsReadView.as_view(), name="read_all"),
    path("<uuid:pk>/read/", MarkNotificationReadView.as_view(), name="read"),
]
