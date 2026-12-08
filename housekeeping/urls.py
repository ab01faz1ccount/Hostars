from django.urls import path

from . import views

app_name = "housekeeping"

urlpatterns = [
    path("", views.board, name="board"),
    path("rooms/<int:pk>/cleaned/", views.mark_cleaned, name="mark_cleaned"),
    path("rooms/<int:pk>/status/", views.change_status, name="change_status"),
]
