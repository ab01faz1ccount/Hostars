from django.urls import path

from . import views

app_name = "reservations"

urlpatterns = [
    path("", views.reservation_list, name="list"),
    path("new/", views.reservation_create, name="create"),
    path("quote/", views.reservation_quote, name="quote"),
    path("<int:pk>/", views.reservation_detail, name="detail"),
    path("<int:pk>/edit/", views.reservation_edit, name="edit"),
    path("<int:pk>/delete/", views.reservation_delete, name="delete"),
    path("<int:pk>/<str:action>/", views.reservation_action, name="action"),
]
