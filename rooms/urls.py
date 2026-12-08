from django.urls import path

from . import views

app_name = "rooms"

urlpatterns = [
    path("", views.room_overview, name="overview"),
    path("new/", views.room_create, name="create"),
    path("<int:pk>/", views.room_detail, name="detail"),
    path("<int:pk>/edit/", views.room_edit, name="edit"),
    path("<int:pk>/delete/", views.room_delete, name="delete"),
    path("<int:pk>/status/", views.room_set_status, name="set_status"),
    path("types/", views.roomtype_list, name="type_list"),
    path("types/new/", views.roomtype_create, name="type_create"),
    path("types/<int:pk>/edit/", views.roomtype_edit, name="type_edit"),
    path("types/<int:pk>/delete/", views.roomtype_delete, name="type_delete"),
]
