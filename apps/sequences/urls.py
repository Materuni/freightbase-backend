from django.urls import path

from apps.sequences.views import NumberSequenceDetailView, NumberSequenceListView

app_name = "sequences"
urlpatterns = [
    path("number-sequences/", NumberSequenceListView.as_view(), name="number_sequence_list"),
    path("number-sequences/<str:key>/", NumberSequenceDetailView.as_view(), name="number_sequence_detail"),
]
